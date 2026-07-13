"""Stream live readings from a XeThru X4M200 radar and print them.

Usage:
    python example_stream.py                    # start the sensor, then stream
    python example_stream.py --no-init          # attach to an already-running sensor
    python example_stream.py /dev/ttyACM1       # specify the port
"""

import sys
import time
import serial
from serial.tools import list_ports

import x4m200

BAUD = 115200


def find_port() -> str | None:
    """Return the first plausible serial port, or None if nothing is found."""
    for port in list_ports.comports():
        device = port.device
        if "ACM" in device or "usbmodem" in device or device.startswith("COM"):
            return device
    return None


def format_reading(r: dict) -> str:
    """Render a reading as a human-readable line."""
    state = r["state"]

    if state in (4, 5):
        return r["state_name"]

    if state == 3:
        return (f"{r['state_name']:<20} "
                f"motion: slow={r['movement_slow']:6.2f} "
                f"fast={r['movement_fast']:6.2f}")

    line = (f"{r['state_name']:<20} "
            f"dist={r['distance']:5.2f} m   "
            f"quality={r['signal_quality']:2d}   "
            f"motion: slow={r['movement_slow']:6.2f} "
            f"fast={r['movement_fast']:6.2f}")

    if state == 0:
        line += f"   rpm={r['rpm']:.1f}"

    return line


def start_sensor(ser: serial.Serial) -> None:
    """Stop, load the Adult Respiration profile, and run.

    This forces the sensor through a fresh initialization (up to ~2 minutes)
    because a newly loaded profile has no noise map yet. Skip with --no-init
    if the sensor is already running.
    """
    ser.write(x4m200.CMD_STOP)
    time.sleep(0.5)
    ser.write(x4m200.CMD_LOAD_RESPIRATION_2)
    time.sleep(2.0)          # profile load needs time to settle
    ser.write(x4m200.CMD_RUN)
    time.sleep(0.5)


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--no-init"]
    skip_init = "--no-init" in sys.argv

    port = args[0] if args else find_port()
    if port is None:
        print("No serial device found. Is the sensor plugged in?")
        print("List ports with:  python -m serial.tools.list_ports")
        return

    try:
        ser = serial.Serial(port, BAUD, timeout=1)
    except serial.SerialException as e:
        print(f"Could not open {port}: {e}")
        print("The device may have re-enumerated. Try replugging it, or pass")
        print("the port explicitly:  python example_stream.py /dev/ttyACM1")
        return

    buffer = bytearray()

    try:
        if skip_init:
            print(f"Attaching to running sensor on {port}. Ctrl+C to stop.\n")
        else:
            print(f"Starting sensor on {port}...")
            start_sensor(ser)
            print("Running. Initialization takes up to 2 minutes.")
            print("Ctrl+C to stop.\n")

        while True:
            readings, buffer = x4m200.parse(ser.read(200), buffer)
            for r in readings:
                print(format_reading(r))

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        ser.close()


if __name__ == "__main__":
    main()