# RingCV

![VCV Rack 2](https://img.shields.io/badge/VCV_Rack-2-3c4555)
![C++](https://img.shields.io/badge/C%2B%2B-11-00599c)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab)
![Bluetooth Low Energy](https://img.shields.io/badge/Bluetooth-Low_Energy-0082fc)
![License: MIT](https://img.shields.io/badge/License-MIT-green)

RingCV brings motion and touch from a smart ring running [LibRing firmware](https://github.com/mitmedialab/LibRing) into VCV Rack 2. Wear the ring to control parameters in a modular patch, or use its touch sensor to play an envelope or advance a sequencer.

The RingCV plugin produces control voltages in Rack. A separate Python bridge connects to the ring over Bluetooth Low Energy (BLE) and streams its readings to the plugin over your computer's loopback interface.

## What you need

- VCV Rack 2 and a compatible [Rack SDK](https://vcvrack.com/downloads/), a C++ build toolchain, `make`, `jq`, and `zstd`
- Python 3.10 or later and Bluetooth support
- A supported ring running LibRing firmware. See the [LibRing project](https://github.com/mitmedialab/LibRing) for supported models and firmware installation.
- macOS or Linux for the plugin's POSIX socket receiver. The current build has been compiled for Apple Silicon macOS. Live multi-ring operation still needs hardware verification.

Use the ARM64 Rack app and ARM64 SDK together on Apple Silicon. VCV's [plugin development guide](https://vcvrack.com/manual/PluginDevelopmentTutorial) covers the SDK and build tools.

## Build and install the plugin

Clone this repository and install the plugin with Rack closed.

```sh
git clone git@github.com:d0nd3r3k/LibRingVCV.git
cd LibRingVCV
make RACK_DIR=/absolute/path/to/Rack-SDK install
```

Replace the SDK path with the location on your computer. If the SDK is in a sibling folder named `Rack-SDK`, `make install` uses it by default. To use a custom Rack user folder, add `RACK_USER_DIR=/absolute/path/to/user-dir` to the command.

## Set up the bridge

From the repository folder, create a Python environment and install the bridge's dependency.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r bridge/requirements.txt
```

Wake the ring and close other apps or browser tabs connected to it. Start the bridge with its exact advertised Bluetooth name.

```sh
.venv/bin/python bridge/ring_bridge.py --ring LibRing_SR08_0D0
```

Replace `LibRing_SR08_0D0` with your ring's name. Ring names follow the pattern `LibRing_TTNN_HHH`: `TT` is the ring type, `NN` its number, and `HHH` a hexadecimal ID unique to each ring, for example `LibRing_SR08_0D0` or `LibRing_SR16_7A2`. A platform device address can also be used. On macOS, allow Bluetooth access for your terminal if prompted. Keep the bridge running while you patch. Press **Ctrl+C** in its terminal to stop it.

To start Rack at the same time, add `--rack`, optionally followed by a patch file:

```sh
.venv/bin/python bridge/ring_bridge.py --ring LibRing_SR08_0D0 --rack examples/RingCV-simple-test.vcv
```

The bridge stops when you quit Rack. Pressing **Ctrl+C** stops only the bridge and leaves Rack open, so unsaved changes are not lost. The bridge looks for Rack in `--rack-bin`, then the `RACK_BIN` environment variable, then `Rack` on your `PATH`, then the standard macOS app locations.

Without `--ring`, the bridge selects the first available LibRing device. It remembers the device during that session and attempts to reconnect if it disconnects.

## Patch a ring

1. Open Rack and add **RingCV → Ring**.
2. Right-click the module and enter the same ring name or address used with `--ring`. Leave the field empty to use the bridge's default ring.
3. Connect an axis to a modulation input, or connect **Touch** to a gate input. The green LED lights when the module receives sensor data.

The right-click menu also shows the current X, Y, Z, and touch readings. Ring selections are saved with the patch.

| Output | Signal | Patch idea |
| --- | --- | --- |
| X, Y, Z | 2.5 V per g, limited to ±5 V, with 30 ms smoothing | Tilt to modulate a filter or panning through an attenuator |
| Touch | 10 V while touched, 0 V on release | Trigger an envelope or advance a sequencer |

The axes include gravity, so rotating a stationary hand changes their readings. When data stops, the LED turns off and all outputs return to 0 V. Touch output requires a ring that exposes touch notifications.

## Try the example patch

[`examples/RingCV-simple-test.vcv`](examples/RingCV-simple-test.vcv) is a small synth voice played by the ring. It needs only Rack's built-in modules.

1. Start the bridge and Rack with the patch, as shown above, or open the patch with **File → Open**.
2. Right-click the Ring module and enter your ring's name. The patch is set to `LibRing_SR08_0D0`.
3. Click the AUDIO module's display and choose your audio driver and output device. On Linux, **PulseAudio** works with both PulseAudio and PipeWire.
4. Touch the ring to play a note. Tilt your hand to change the sound.

| Ring output | Goes to | Effect |
| --- | --- | --- |
| Touch | ADSR gate, then VCA | Plays a note while touched |
| X | VCF cutoff | Tilt left or right for a brighter or darker tone |
| Y | VCF resonance | Tilt forward or back for more or less resonance |
| X, Y | Scope | Shows the tilt |

The signal path is VCO (saw) → VCF → VCA → AUDIO. Save the patch after choosing your audio device so Rack remembers it.

## Use multiple rings

Pass `--ring` once for each device and use a separate Ring module for each one.

```sh
.venv/bin/python bridge/ring_bridge.py --ring LibRing_SR08_0D0 --ring LibRing_SR16_7A2
```

Right-click the first module and enter `LibRing_SR08_0D0`. Enter `LibRing_SR16_7A2` in the second. Each name must match the corresponding argument exactly. A module with an empty name receives the first ring listed on the command line.

## Troubleshooting

- **The bridge keeps looking for the ring** — Check that the ring is awake, charged, running LibRing firmware, and nearby. Confirm its advertised name and close other apps connected to it.
- **Bluetooth permission is denied** — Enable Bluetooth access for the terminal in macOS Privacy & Security settings and restart the bridge.
- **The LED stays dark** — Check that the bridge is running and streaming. For a named module, ensure its ring name exactly matches a `--ring` argument. The bridge and Rack must run on the same computer.
- **The LED is on but the patch seems unresponsive** — Right-click the module to inspect the incoming values. Connect an axis and Touch to a Scope, tilt the ring, and hold the touch sensor to check the signals independently.
- **The bridge cannot bind its local port** — Stop another running instance of the bridge and retry.

## How it works

The bridge subscribes to LibRing's accelerometer and touch characteristics and listens on `127.0.0.1:49174` over UDP. Rack modules poll the bridge from worker threads and pass the latest values to the audio thread through a lock-free atomic value.

A default request uses `RCV1`. A named request uses `RCV2` followed by the UTF-8 ring name or address. The response echoes the request and appends three signed big-endian 16-bit readings in milligravity and one touch byte.

## Acknowledgments and license

RingCV uses the BLE service and packet format documented by [LibRing](https://github.com/mitmedialab/LibRing). The separate BLE bridge approach was informed by [9D3Modules](https://github.com/d0nd3r3k/9D3Modules).

RingCV is available under the [MIT License](LICENSE).
