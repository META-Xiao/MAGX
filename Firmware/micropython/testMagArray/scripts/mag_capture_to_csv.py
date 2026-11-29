"""Convert a MAGXPIO1 board capture to CSV using standard Python."""

import argparse
from collections import Counter
import csv
from pathlib import Path
from struct import Struct
import sys

MAGIC = b"MAGXPIO1"
HEADER = Struct("<8sI6H")
ROW_META = Struct("<IHH")
AXES = Struct("<3h")
COL_GPIOS = (4, 5, 3, 2, 1, 0, 6, 7, 8)
ROW_REFS = (5, 14, 23, 32, 41, 51)
ROW_BYTES = 72
FRAME_BYTES = ROW_BYTES * len(ROW_REFS)
HEADER_FIELDS = ("frame", "elapsed_us", "row", "col", "ref", "x_raw", "y_raw", "z_raw",
                 "status", "state")


def convert(source, output):
    header = source.read(HEADER.size)
    if len(header) != HEADER.size:
        raise ValueError("Incomplete MAGX capture header")
    magic, duration_us, *enabled = HEADER.unpack(header)
    if magic != MAGIC:
        raise ValueError("Not a MAGXPIO1 capture")
    writer = csv.writer(output)
    writer.writerow(HEADER_FIELDS)
    frame = last_us = 0
    counts = Counter()
    while True:
        packet = source.read(FRAME_BYTES)
        if len(packet) != FRAME_BYTES:
            return duration_us, frame, last_us, counts, len(packet)
        frame += 1
        for row, first_ref in enumerate(ROW_REFS):
            offset = row * ROW_BYTES
            last_us, status_ok, data_ok = ROW_META.unpack_from(packet, offset)
            offset += ROW_META.size
            for col, gpio in enumerate(COL_GPIOS):
                mask = 1 << gpio
                status = packet[offset + col] if status_ok & mask else None
                axes = (None, None, None)
                if not enabled[row] & mask:
                    state = "config_error"
                elif status is None:
                    state = "i2c_error"
                elif data_ok & mask:
                    axes = AXES.unpack_from(packet, offset + len(COL_GPIOS) + col * AXES.size)
                    state = "overflow" if status & 0x02 else "ok"
                else:
                    state = "i2c_error" if status & 0x01 else "not_ready"
                counts[state] += 1
                writer.writerow((frame, last_us, row, col, f"U{first_ref + col}", *axes, status, state))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="Board capture (.bin)")
    parser.add_argument("--output", type=Path, help="CSV path (default: next to the capture)")
    args = parser.parse_args()
    path = args.output or args.capture.with_suffix(".csv")
    try:
        with args.capture.open("rb") as source, path.open("x", newline="", encoding="utf-8") as output:
            duration, frames, elapsed, counts, truncated = convert(source, output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{path}: {frames} frames, last row at {elapsed / 1e6:.3f} s (target {duration / 1e6:g} s)")
    print(", ".join(f"{state}={count}" for state, count in counts.items()) or "No samples")
    if truncated:
        print(f"Skipped {truncated} bytes from an incomplete final frame", file=sys.stderr)


if __name__ == "__main__":
    main()
