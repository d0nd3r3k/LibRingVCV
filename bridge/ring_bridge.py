"""Stream LibRing accelerometer and touch to local Rack modules."""

import argparse
import asyncio
import struct
import time

SERVICE = "00112233-4455-6677-8899-aabbccddeeff"
ACCEL = "f2909165-4ce5-8da2-4c10-8b38c19f65cc"
TOUCH = "368d553d-154a-1aa8-3f46-2e87b5e5cd54"
ENDPOINT = ("127.0.0.1", 49174)
POLL = b"RCV1"
FRAME = struct.Struct("!4s3hB")
MAX_SAMPLE_AGE = 1.0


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


async def run(names):
    names = names or [None]
    streams = {name: RingStream() for name in names}
    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(
        lambda: Bridge(streams, streams[names[0]]), local_addr=ENDPOINT)
    try:
        await asyncio.gather(*(follow_ring(stream, name) for name, stream in streams.items()))
    finally:
        transport.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ring", action="append", help="exact Bluetooth name or platform device address; repeat for multiple rings")
    try:
        args = parser.parse_args()
        if args.ring and len(set(args.ring)) != len(args.ring):
            parser.error("Each --ring value must be unique")
        asyncio.run(run(args.ring))
    except KeyboardInterrupt:
        pass
    except OSError as error:
        parser.exit(1, f"Could not start the RingCV bridge on {ENDPOINT}: {error}\n")


if __name__ == "__main__":
    main()
