"""
Pure-Python driver for the Novelda XeThru X4M200 respiration/presence radar.

Implements the XeThru Module Communication Protocol (MCP) over serial.
No compiled dependencies — runs on any architecture and any modern Python.
"""

import struct

# --- Protocol framing bytes ---
START = 0x7D
STOP = 0x7E
ESCAPE = 0x7F

# --- Message type codes (first payload byte) ---
APP_DATA = 0x50   # sensor application data (respiration message)
ACK = 0x10        # command acknowledgement

# --- Startup command frames (send in order, ~0.5 s apart) ---
# The sensor boots idle and streams nothing until a profile is loaded and run.
CMD_STOP = bytes([0x7D, 0x20, 0x13, 0x4E, 0x7E])
CMD_LOAD_RESPIRATION_2 = bytes([0x7D, 0x21, 0xBA, 0xBE, 0xFA, 0x47, 0xE5, 0x7E])
CMD_RUN = bytes([0x7D, 0x20, 0x01, 0x5C, 0x7E])

STATE_NAMES = {
    0: "Breathing",
    1: "Movement",
    2: "Movement Tracking",
    3: "No Movement",
    4: "Initializing",
    5: "Error",
}


def extract_frames(buffer: bytearray) -> tuple[list[bytes], bytearray]:
    """Pull complete frames out of a byte buffer.

    Frames run from START to the first *unescaped* STOP. Bytes appearing
    before a START are discarded (stream re-sync). A partial frame at the
    tail is preserved in the returned leftover so it can be completed by
    the next read.

    Returns (frames, leftover). Each frame is the raw bytes between START
    and STOP — still escaped, CRC still attached.
    """
    frames = []
    i = 0
    consumed = 0

    while i < len(buffer):
        if buffer[i] != START:
            i += 1
            consumed = i
            continue

        frame_start = i
        j = i + 1
        escaped = False
        found_stop = False

        while j < len(buffer):
            b = buffer[j]
            if escaped:
                escaped = False
            elif b == ESCAPE:
                escaped = True
            elif b == STOP:
                found_stop = True
                break
            j += 1

        if not found_stop:
            break  # partial frame — keep it in the leftover

        frames.append(bytes(buffer[frame_start + 1:j]))
        i = j + 1
        consumed = i

    return frames, bytearray(buffer[consumed:])


def unescape(frame: bytes) -> bytes:
    """Remove escape bytes, taking the byte after each one literally."""
    result = bytearray()
    escaped = False
    for byte in frame:
        if escaped:
            result.append(byte)
            escaped = False
        elif byte == ESCAPE:
            escaped = True
        else:
            result.append(byte)
    return bytes(result)


def check_crc(payload_with_crc: bytes) -> bool:
    """Verify the trailing XOR checksum (seeded with START)."""
    if not payload_with_crc:
        return False

    received = payload_with_crc[-1]
    computed = START
    for byte in payload_with_crc[:-1]:
        computed ^= byte
    return computed == received


def decode_respiration(payload: bytes) -> dict | None:
    """Decode a respiration message. Returns None for other message types."""
    if len(payload) < 33 or payload[0] != APP_DATA:
        return None

    counter, state = struct.unpack("<II", payload[5:13])
    rpm, distance = struct.unpack("<ff", payload[13:21])
    signal_quality, = struct.unpack("<I", payload[21:25])
    movement_slow, movement_fast = struct.unpack("<ff", payload[25:33])

    return {
        "counter": counter,
        "state": state,
        "state_name": STATE_NAMES.get(state, f"Unknown ({state})"),
        "rpm": rpm,
        "distance": distance,
        "signal_quality": signal_quality,
        "movement_slow": movement_slow,
        "movement_fast": movement_fast,
    }


def parse(new_bytes: bytes, buffer: bytearray) -> tuple[list[dict], bytearray]:
    """Feed new bytes in, get decoded readings out.

    Handles buffering, framing, unescaping, CRC verification and decoding.
    Frames failing CRC are silently dropped. Returns (readings, buffer) —
    pass the returned buffer back on the next call.
    """
    buffer.extend(new_bytes)
    frames, buffer = extract_frames(buffer)

    readings = []
    for raw in frames:
        payload_with_crc = unescape(raw)
        if not check_crc(payload_with_crc):
            continue
        reading = decode_respiration(payload_with_crc[:-1])
        if reading:
            readings.append(reading)

    return readings, buffer