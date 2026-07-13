# XeThru X4M200 — Pure Python Driver

A dependency-free Python implementation of the XeThru Module Communication
Protocol (MCP) for the Novelda X4M200 respiration/presence radar.

## Why this exists

Novelda's official `ModuleConnector` library is distributed as a **compiled
binary**, and the only Linux/ARM build (from 2020) targets **32-bit ARM and
Python 3.5**. Both are long obsolete. On a Raspberry Pi 5 running 64-bit
Ubuntu with Python 3.12 — or on any modern Python — it cannot be installed.
The vendor's SDK is unmaintained and the original download site is gone.

This is a from-scratch implementation of the wire protocol in pure Python.
No compiled components, so it runs on any architecture and any modern Python.
Only dependency: `pyserial`.

## Install

```bash
pip install pyserial
```

Then drop `x4m200.py` next to your code and `import x4m200`.

## Usage

```bash
python example_stream.py                # start the sensor, then stream
python example_stream.py --no-init      # attach to an already-running sensor
python example_stream.py /dev/ttyACM1   # specify the port manually
```

The port is auto-detected by default (Linux `/dev/ttyACM*`, macOS
`/dev/cu.usbmodem*`, Windows `COM*`).

Example output:
Initializing
No Movement          motion: slow=  0.14 fast=  0.00
Movement             dist= 0.47 m   quality= 8   motion: slow=  1.77 fast= 22.37
Movement Tracking    dist= 0.46 m   quality= 7   motion: slow= 12.82 fast=  4.60
Breathing            dist= 1.73 m   quality= 3   motion: slow= 18.45 fast=  0.21   rpm=22.3

### Using the library directly

```python
import serial
import x4m200

ser = serial.Serial("/dev/ttyACM0", 115200, timeout=1)
buffer = bytearray()

# Bring the sensor up (it boots idle and streams nothing until told to run)
ser.write(x4m200.CMD_STOP);              time.sleep(0.5)
ser.write(x4m200.CMD_LOAD_RESPIRATION_2); time.sleep(2.0)
ser.write(x4m200.CMD_RUN);               time.sleep(0.5)

while True:
    readings, buffer = x4m200.parse(ser.read(200), buffer)
    for r in readings:
        print(r["state_name"], r["distance"], r["rpm"])
```

`parse()` handles buffering, framing, unescaping, CRC verification and
decoding. Frames failing CRC are dropped silently.

## Protocol notes

Collecting these here because they aren't documented anywhere public.

### Framing (HDLC-like)
[0x7D start][payload][crc][0x7E stop]
`0x7F` is an escape byte. Any payload or CRC byte equal to `0x7D`, `0x7E`,
or `0x7F` is preceded by an escape; the receiver discards the escape and
takes the next byte literally. The framing bytes themselves are never escaped.

The CRC is a simple **XOR checksum**, not a true polynomial CRC: seed with
`0x7D`, then XOR each payload byte. One byte.

Note that a serial read can split a frame, so a parser needs a buffer that
persists across reads.

### Startup sequence

The sensor **boots idle and streams nothing** until a profile is loaded and
set running. This is the single most common reason people see an empty port.

| Step | Frame | Meaning |
|---|---|---|
| 1 | `7D 20 13 4E 7E` | Stop |
| 2 | `7D 21 BA BE FA 47 E5 7E` | Load Adult Respiration (`Respiration_2`) |
| 3 | `7D 20 01 5C 7E` | Run |

The app ID is `0x47FABEBA`, sent **little-endian** (`BA BE FA 47`). Older
Arduino tutorials use `0x1423A2D6` — that's a different module's ID and will
not work on the X4M200.

Allow ~2 seconds after the load command before sending run.

### Respiration message layout

After unescaping and stripping the CRC:

| Offset | Field | Type |
|---|---|---|
| 0 | app-data marker (`0x50`) | uint8 |
| 1–4 | message ID | uint32 LE |
| 5–8 | counter | uint32 LE |
| 9–12 | state | uint32 LE |
| 13–16 | RPM | float32 LE |
| 17–20 | distance (meters) | float32 LE |
| 21–24 | signal quality (0–10) | **uint32 LE** |
| 25–28 | movement_slow | float32 LE |
| 29–32 | movement_fast | float32 LE |

Other message types exist — `0x10` is a command acknowledgement — so dispatch
on the first payload byte rather than assuming `0x50`.

**States:** 0 = Breathing, 1 = Movement, 2 = Movement Tracking,
3 = No Movement, 4 = Initializing, 5 = Error.

The counter increments by a fixed step each frame; gaps indicate dropped frames.

### Corrections to existing references

- **`signal_quality` is a `uint32` (0–10), not a float.** Decoding it as a
  float yields denormals like `1.4e-44`. Existing driver ports get this wrong.
- **`movement_slow` and `movement_fast` are not speeds.** Per the datasheet,
  the sensor runs two Range-Doppler matrices in parallel — the slow one over
  a 20-second window, the fast one over 6 seconds. These fields are motion
  *energy* over those two windows, not velocity, and they have no unit.

## Known behavior

- **Initialization takes up to 2 minutes.** The sensor builds a noise map on
  startup and must be still and undisturbed during it. The LED cycles
  red/orange/green throughout.
- **Loading a profile forces a fresh initialization.** Running
  `example_stream.py` without `--no-init` will restart the warm-up every time,
  because a newly loaded profile has no noise map. Use `--no-init` during
  development to attach to an already-running sensor.
- **The module can re-enumerate** to a different `/dev/ttyACM*` after a reset,
  which is why the example auto-detects the port.
- **Vibration causes false movement.** The datasheet notes that firmware
  algorithms are sensitive to vibration and may report movement in an empty
  detection zone. Mount the sensor rigidly.
- **The antenna face** is the side labelled `TX`/`RX` with the XeThru branding
  — the beam fires perpendicular to it. The USB connector is on the back.
- **Single target only.** The respiration profile reports the *closest* person.
  It does not provide a multi-target list; that's listed as a future feature in
  the datasheet and is not implemented in shipped firmware.

## Tested on

Raspberry Pi 5, Ubuntu Server 24.04 (aarch64), Python 3.12, pyserial 3.5.

## License

MIT