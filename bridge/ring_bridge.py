"""Stream LibRing accelerometer and touch to local Rack modules."""

import argparse
import asyncio
import os
import shutil
import struct
import subprocess
import time

SERVICE = "00112233-4455-6677-8899-aabbccddeeff"
ACCEL = "f2909165-4ce5-8da2-4c10-8b38c19f65cc"
TOUCH = "368d553d-154a-1aa8-3f46-2e87b5e5cd54"
ENDPOINT = ("127.0.0.1", 49174)
POLL = b"RCV1"
FRAME = struct.Struct("!4s3hB")
MAX_SAMPLE_AGE = 1.0
RACK_CANDIDATES = (
    "/Applications/VCV Rack 2 Free.app/Contents/MacOS/Rack",
    "/Applications/VCV Rack 2 Pro.app/Contents/MacOS/Rack",
)


def decode_accel(data):
    if len(data) < 6:
        return None
    range_code = data[6] if len(data) >= 7 else 0
    if range_code > 3:
        return None
    return tuple((axis >> 4) * (1 << range_code)
                 for axis in struct.unpack_from(">hhh", data))


class RingStream:
    def __init__(self):
        self.transport = None
        self.clear()

    def clear(self):
        self.accel = None
        self.touch = 0
        self.last_sample = 0.0

    def on_accel(self, _, data):
        accel = decode_accel(data)
        if accel is not None:
            self.accel = accel
            self.last_sample = time.monotonic()

    def on_touch(self, _, data):
        if data and data[0] in (0, 1):
            self.touch = data[0]


async def follow_ring(stream, name):
    from bleak import BleakClient, BleakScanner
    from bleak.exc import BleakError

    address = None
    last_notice = None
    while True:
        def matches(device, advertisement):
            if address is not None:
                return device.address == address
            advertised_name = advertisement.local_name or device.name or ""
            if name is not None:
                return advertised_name == name or device.address.lower() == name.lower()
            return advertised_name.startswith("LibRing") or advertised_name == "TEST"

        try:
            if last_notice != "scan":
                print(f"Looking for {name or 'a LibRing'}...", flush=True)
                last_notice = "scan"
            device = await BleakScanner.find_device_by_filter(matches, timeout=6.0)
            if device is not None:
                print(f"Connecting to {device.name or device.address}...", flush=True)
                last_notice = None
                dropped = asyncio.Event()

                def on_disconnect(_):
                    stream.clear()
                    dropped.set()

                async with BleakClient(device, disconnected_callback=on_disconnect, timeout=10.0) as client:
                    service = client.services.get_service(SERVICE)
                    accel = service.get_characteristic(ACCEL) if service else None
                    touch = service.get_characteristic(TOUCH) if service else None
                    if accel is None:
                        raise BleakError("The ring did not expose the LibRing accelerometer")
                    if touch is not None and ("notify" in touch.properties or "indicate" in touch.properties):
                        if "read" in touch.properties:
                            try:
                                stream.on_touch(touch, await client.read_gatt_char(touch))
                            except BleakError:
                                pass
                        await client.start_notify(touch, stream.on_touch)
                    else:
                        print("Touch notifications unavailable on this ring.", flush=True)
                    await client.start_notify(accel, stream.on_accel)
                    started = time.monotonic()
                    while not dropped.is_set():
                        await asyncio.sleep(0.25)
                        if dropped.is_set():
                            break
                        if time.monotonic() - (stream.last_sample or started) > 4.0:
                            raise BleakError("No recent accelerometer data")
                        if stream.accel is not None and last_notice != "stream":
                            address = device.address
                            last_notice = "stream"
                            print("Streaming motion to Rack.", flush=True)
                print("Ring disconnected. Reconnecting...", flush=True)
        except (BleakError, OSError, asyncio.TimeoutError) as error:
            print(f"Bluetooth: {error}. Retrying...", flush=True)
        finally:
            stream.clear()
        await asyncio.sleep(1.0)


class Bridge(asyncio.DatagramProtocol):
    def __init__(self, streams, default):
        self.streams = streams
        self.default = default

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        if data == POLL:
            stream = self.default
            prefix = POLL
        elif data.startswith(b"RCV2") and 4 < len(data) <= 104:
            try:
                name = data[4:].decode("utf-8")
            except UnicodeDecodeError:
                return
            stream = self.streams.get(name)
            prefix = data
        else:
            return
        if stream and stream.accel is not None and time.monotonic() - stream.last_sample <= MAX_SAMPLE_AGE:
            frame = FRAME.pack(POLL, *stream.accel, stream.touch)
            self.transport.sendto(prefix + frame[4:], address)


def find_rack(path):
    """Return the Rack executable: --rack-bin, $RACK_BIN, Rack on PATH, or the macOS app."""
    for candidate in (path, os.environ.get("RACK_BIN"), shutil.which("Rack"), *RACK_CANDIDATES):
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def start_rack(executable, patch):
    args = [executable] + ([os.path.abspath(patch)] if patch else [])
    print("Starting VCV Rack...", flush=True)
    # Rack loads its libraries from its own folder. Its own session keeps a
    # Ctrl+C in this terminal from killing it without saving. A plain Popen
    # (not an asyncio subprocess) is never killed when the bridge exits.
    return subprocess.Popen(
        args, cwd=os.path.dirname(os.path.realpath(executable)),
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)


async def wait_for_exit(process):
    while process.poll() is None:
        await asyncio.sleep(0.5)


async def run(names, rack=None, patch=None):
    names = names or [None]
    streams = {name: RingStream() for name in names}
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: Bridge(streams, streams[names[0]]), local_addr=ENDPOINT)
    rings = asyncio.gather(*(follow_ring(stream, name) for name, stream in streams.items()))
    process = None
    try:
        if rack is None:
            await rings
            return
        process = start_rack(rack, patch)
        rack_closed = asyncio.ensure_future(wait_for_exit(process))
        await asyncio.wait({rings, rack_closed}, return_when=asyncio.FIRST_COMPLETED)
        if rack_closed.done():
            print("Rack closed. Stopping the bridge.", flush=True)
        rings.cancel()
        await asyncio.gather(rings, return_exceptions=True)
    finally:
        transport.close()
        if process is not None and process.poll() is None:
            print("Rack is still open: quit it with Ctrl+Q to save your patch.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ring", action="append", help="exact Bluetooth name or platform device address; repeat for multiple rings")
    parser.add_argument("--rack", nargs="?", const="", metavar="PATCH",
                        help="also start VCV Rack, optionally opening PATCH; the bridge stops when Rack closes")
    parser.add_argument("--rack-bin", metavar="PATH",
                        help="Rack executable (default: $RACK_BIN, Rack on PATH, or the macOS app)")
    try:
        args = parser.parse_args()
        if args.ring and len(set(args.ring)) != len(args.ring):
            parser.error("Each --ring value must be unique")
        rack = None
        if args.rack is not None:
            rack = find_rack(args.rack_bin)
            if rack is None:
                parser.error("VCV Rack not found: pass --rack-bin or set RACK_BIN")
            if args.rack and not os.path.isfile(args.rack):
                parser.error(f"Patch not found: {args.rack}")
        asyncio.run(run(args.ring, rack, args.rack))
    except KeyboardInterrupt:
        pass
    except OSError as error:
        parser.exit(1, f"Could not start the RingCV bridge on {ENDPOINT}: {error}\n")


if __name__ == "__main__":
    main()
