# RingCV

RingCV brings motion and touch from a smart ring running [LibRing](https://github.com/mitmedialab/LibRing) firmware into a VCV Rack 2 patch. A Python bridge handles Bluetooth and passes sensor readings to Rack over localhost. The project uses the LibRing service and packet format and follows the separate BLE process used by 9D3Modules.

## Build and install

Start with VCV Rack 2, its matching [Rack SDK](https://vcvrack.com/downloads/), a C++ toolchain, `jq`, and `zstd`. The plugin receiver uses POSIX sockets for macOS and Linux. On Apple Silicon, use the ARM64 app and SDK together. [VCV Plugin Development Tutorial](https://vcvrack.com/manual/PluginDevelopmentTutorial)

From the repository root, with Rack closed:

```sh
make RACK_DIR=/absolute/path/to/Rack-SDK install
```

For a custom Rack user directory, pass `RACK_USER_DIR=/absolute/path/to/user-dir` to the same command.

## Connect and patch

1. Wake a ring with LibRing firmware. Close other apps or browser tabs connected to it.
2. From the repository root, start the bridge in a terminal with Python 3.10 or later.

   ```sh
   python3 -m venv .venv
   .venv/bin/python -m pip install -r bridge/requirements.txt
   .venv/bin/python bridge/ring_bridge.py
   ```

   On macOS, grant Bluetooth access to the terminal if prompted. Use `--ring LibRing_SR08_157` with your ring's exact advertised name to select it when several are nearby. The bridge remembers the first ring that streams during the current session and reconnects to it after a drop.
3. Open Rack and add **RingCV → Ring**. The green LED indicates that Rack is receiving data.

| Output | Voltage | Example patch |
| --- | --- | --- |
| X, Y, Z | 2.5 V/g, limited to ±5 V, with 30 ms smoothing | Tilt to filter cutoff or panning through an attenuator |
| Touch | 10 V while touched, 0 V on release | Gate an envelope or advance a sequencer on touch |

The axes report acceleration including gravity. Hold the ring still and rotate it to use tilt as a continuous control. Touch requires a ring with touch notifications. One bridge serves all Ring modules in a patch. The LED goes dark and outputs return to 0 V when data stops.

The bridge listens on `127.0.0.1:49174`. Each Rack module polls from its own socket outside the audio thread. The bridge answers `RCV1` requests with `RCV1`, three signed big-endian 16-bit milligravity readings, and one touch byte. The audio thread reads the latest frame from a lock-free atomic value.
