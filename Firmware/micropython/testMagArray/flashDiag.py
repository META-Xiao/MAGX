"""Report RP2350 flash settings and benchmark writes through the mounted VFS."""

from errno import EEXIST
import gc
import machine
import os
import rp2
import sys
from time import ticks_diff, ticks_us

BATCH_BYTES = 32 * 432  # 32 complete MAGXPIO1 frames, as in the recorder.
BATCHES = 16
HEADER_BYTES = 24
RESERVE_BYTES = 64 * 1024


def report_flash():
    print(os.uname())
    print("Firmware target:", getattr(sys.implementation, "_build", "unknown"))
    flash = rp2.Flash()
    count, size = flash.ioctl(4, 0), flash.ioctl(5, 0)
    print("rp2.Flash block device: %d x %d = %d bytes" % (count, size, count * size))
    fs = os.statvfs("/")
    unit = fs[1] or fs[0]
    print("Root filesystem: %d bytes total, %d bytes available" % (fs[2] * unit, fs[4] * unit))
    if "RP2350" in os.uname().machine:
        # Read-only: RP2350 QMI M0_TIMING and M0_RFMT for the CS0 XIP window.
        timing = machine.mem32[0x400D000C]
        fmt = machine.mem32[0x400D0010]
        divisor = timing & 0xff or 256
        dtr = bool(fmt & (1 << 28))
        width = (1, 2, 4, None)[(fmt >> 8) & 3]
        sys_hz = machine.freq()
        print("XIP clock: clk_sys=%d Hz, CLKDIV=%d, SCK=%d Hz, data lines=%s, DTR=%s" %
              (sys_hz, divisor, sys_hz // (divisor * (2 if dtr else 1)), width, dtr))
    return fs[4] * unit


def open_test_file():
    for n in range(1, 100):
        path = "/flash_bench_%02d.tmp" % n
        try:
            return path, open(path, "xb")
        except OSError as exc:
            if exc.args[0] != EEXIST:
                raise
    raise OSError("No unused flash benchmark filename")


def benchmark(free_bytes):
    total = BATCH_BYTES * BATCHES
    if free_bytes < total + HEADER_BYTES + RESERVE_BYTES:
        raise OSError("Not enough free space for the temporary flash benchmark")
    block = bytes(range(256)) * (BATCH_BYTES // 256)
    buf = bytearray(BATCH_BYTES)
    latencies = [0] * BATCHES
    gc.collect()
    path, log = open_test_file()
    try:
        with log:
            if log.write(bytes(HEADER_BYTES)) != HEADER_BYTES:
                raise OSError("Short header write")
            for i in range(BATCHES):
                start = ticks_us()
                written = log.write(block)
                latencies[i] = ticks_diff(ticks_us(), start)
                if written != BATCH_BYTES:
                    raise OSError("Short payload write")
            start = ticks_us()
            log.flush()
            flush_us = ticks_diff(ticks_us(), start)
            start = ticks_us()
        close_us = ticks_diff(ticks_us(), start)

        read_us = 0
        with open(path, "rb") as source:
            source.seek(HEADER_BYTES)
            for _ in range(BATCHES):
                start = ticks_us()
                read = source.readinto(buf)
                read_us += ticks_diff(ticks_us(), start)
                if read != BATCH_BYTES or buf != block:
                    raise OSError("Flash benchmark readback mismatch")

        ordered = sorted(latencies)
        median = (ordered[(BATCHES - 1) // 2] + ordered[BATCHES // 2]) / 2
        print("Write batches: %d x %d bytes" % (BATCHES, BATCH_BYTES))
        print("log.write ms: min=%.2f, median=%.2f, max=%.2f" %
              (ordered[0] / 1000, median / 1000, ordered[-1] / 1000))
        print("Per-batch write ms:", [round(us / 1000, 2) for us in latencies])
        print("flush=%.2f ms, close=%.2f ms" % (flush_us / 1000, close_us / 1000))
        print("VFS write including final flush/close: %.2f KiB/s; read: %.2f KiB/s (verified)" %
              (total * 1e6 / (1024 * max(1, sum(latencies) + flush_us + close_us)),
               total * 1e6 / (1024 * max(1, read_us))))
    finally:
        os.remove(path)
        print("Removed benchmark file:", path)


if __name__ == "__main__":
    benchmark(report_flash())
