"""Capture QMC6309 matrix data into a binary log."""

from array import array
from errno import EEXIST
import os
import micropython
from struct import pack, pack_into
from time import sleep_ms, sleep_us, ticks_diff, ticks_us

from testMagArrayPIO import (ADDRESS, CHIP_ID, I2C_FREQ, REFS, SCL_GPIOS,
                            SDA_GPIOS, DMA, Pin,
                            StateMachine, clock_phase, exchange, release_pins, waveform)

CAPTURE_SECONDS = 15
CAPTURE_US = CAPTURE_SECONDS * 1_000_000
FRAME_PERIOD_US = 5_000  # Do not poll faster than the configured 200 Hz sensor ODR.
BATCH_FRAMES = 32
MIN_FREE_BYTES = 64 * 1024
MAGIC = b"MAGXPIO1"
HEADER_FORMAT = "<8sI6H"
ROW_META_FORMAT = "<IHH"
ROW_META_BYTES = 8

XYZ_REG = 0x01
STATUS_REG = 0x09
CTRL1_REG = 0x0A
CTRL2_REG = 0x0B
NORMAL_MODE = 0x61  # OSR1=8, OSR2=8, normal mode.
ODR_200HZ = 0x40    # 200 Hz, +/-32 gauss, set/reset on.
DRDY = 0x01
XYZ_BYTES = 6
DATA_FIRST = 29
COL_MASKS = tuple(1 << gpio for gpio in SDA_GPIOS)
GPIO_MAP = bytes(SDA_GPIOS)
COLS = len(SDA_GPIOS)
ROWS = len(SCL_GPIOS)
SENSOR_COUNT = ROWS * COLS
ROW_BYTES = ROW_META_BYTES + COLS * (1 + XYZ_BYTES) + 1
FRAME_BYTES = ROWS * ROW_BYTES


@micropython.viper
def ack_mask(samples: ptr32, count: int, gpio: int, read: int) -> int:
    active_clk = 1 << gpio
    for index in range(count - 1):
        if (int(samples[index]) & 0x7e00) != active_clk:
            return 0
    if int(samples[count - 1]) & 0x7e00:
        return 0

    released = int(samples[0]) & int(samples[count - 2])
    nacks = int(samples[9]) | int(samples[18])
    if read:
        released &= int(samples[19]) & int(samples[count - 3])
        nacks |= int(samples[28])
    else:
        nacks |= int(samples[27])
    return 0x1ff & released & ~nacks


@micropython.viper
def unpack(samples: ptr32, length: int, values: ptr8, offset: int):
    # Each sample holds one bit of every column's byte.
    gpio_map = ptr8(GPIO_MAP)
    for b in range(length):
        i = 29 + 9 * b
        p7 = int(samples[i])
        p6 = int(samples[i + 1])
        p5 = int(samples[i + 2])
        p4 = int(samples[i + 3])
        p3 = int(samples[i + 4])
        p2 = int(samples[i + 5])
        p1 = int(samples[i + 6])
        p0 = int(samples[i + 7])
        for col in range(9):
            gpio = int(gpio_map[col])
            values[offset + col * length + b] = (
                (((p7 >> gpio) & 1) << 7) | (((p6 >> gpio) & 1) << 6) |
                (((p5 >> gpio) & 1) << 5) | (((p4 >> gpio) & 1) << 4) |
                (((p3 >> gpio) & 1) << 3) | (((p2 >> gpio) & 1) << 2) |
                (((p1 >> gpio) & 1) << 1) | ((p0 >> gpio) & 1)
            )


def configure(transfer, samples, recovery):
    enabled = []
    readback = bytearray(2 * COLS)
    for row, gpio in enumerate(SCL_GPIOS):
        transfer(recovery[row])
        packet = waveform(gpio)
        transfer(packet)
        mask = ack_mask(samples, packet[1], gpio, 1)
        unpack(samples, 1, readback, 0)
        for col, bit in enumerate(COL_MASKS):
            if readback[col] != CHIP_ID:
                mask &= ~bit

        for register, value in ((CTRL1_REG, 0), (CTRL2_REG, ODR_200HZ),
                                (CTRL1_REG, NORMAL_MODE)):
            if not mask:
                break
            packet = waveform(gpio, register=register, write_value=value, active_sda=mask)
            transfer(packet)
            mask &= ack_mask(samples, packet[1], gpio, 0)

        if mask:
            packet = waveform(gpio, register=CTRL1_REG, read_len=2, active_sda=mask)
            transfer(packet)
            mask &= ack_mask(samples, packet[1], gpio, 1)
            unpack(samples, 2, readback, 0)
            for col, bit in enumerate(COL_MASKS):
                if readback[2 * col] != NORMAL_MODE or readback[2 * col + 1] != ODR_200HZ:
                    mask &= ~bit
        enabled.append(mask)
    return enabled


def capture(log, transfer, samples, enabled, plans, recovery):
    raw = bytearray(BATCH_FRAMES * FRAME_BYTES)
    block = memoryview(raw)
    pending = completed = elapsed = 0
    error = None
    started = ticks_us()
    try:
        while True:
            frame_started = ticks_us()
            if ticks_diff(frame_started, started) >= CAPTURE_US:
                break
            for row, gpio in enumerate(SCL_GPIOS):
                offset = pending * FRAME_BYTES + row * ROW_BYTES
                row_us = ticks_diff(ticks_us(), started)
                status_ok = data_ok = 0
                mask = enabled[row]
                if mask:
                    status_packet, data_packet = plans[row]
                    transfer(status_packet)
                    status_ok = mask & ack_mask(samples, status_packet[1], gpio, 1)
                    unpack(samples, 1, raw, offset + ROW_META_BYTES)
                    ready = status_ok & samples[DATA_FIRST + 7]  # DRDY across nine columns.
                    if ready:
                        transfer(data_packet)
                        data_ok = ready & ack_mask(samples, data_packet[1], gpio, 1)
                        if data_ok:
                            unpack(samples, XYZ_BYTES, raw, offset + ROW_META_BYTES + COLS)
                    if status_ok != mask or data_ok != ready:
                        transfer(recovery[row])
                pack_into(ROW_META_FORMAT, raw, offset, row_us, status_ok, data_ok)
            finished = ticks_diff(ticks_us(), started)
            if finished > CAPTURE_US:
                break  # Do not keep a frame that crossed the capture deadline.
            pending += 1
            elapsed = finished
            if pending == BATCH_FRAMES:
                # Do not replay a block if a flash write is interrupted or incomplete.
                pending = 0
                if log.write(block) != len(block):
                    raise OSError("Incomplete flash write")
                completed += BATCH_FRAMES
            wait_us = FRAME_PERIOD_US - ticks_diff(ticks_us(), frame_started)
            if wait_us > 0:
                sleep_us(wait_us)
    except KeyboardInterrupt:
        pass  # Save every complete frame collected before Ctrl+C.
    except OSError as exc:
        error = exc
    if pending:
        tail = block[:pending * FRAME_BYTES]
        if log.write(tail) != len(tail):
            raise OSError("Incomplete flash write")
        completed += pending
    return completed, elapsed, error


def check_space():
    fs = os.statvfs("/")
    max_frames = (CAPTURE_US + FRAME_PERIOD_US - 1) // FRAME_PERIOD_US
    if (fs[1] or fs[0]) * fs[3] < MIN_FREE_BYTES + max_frames * FRAME_BYTES:
        raise OSError("Not enough free flash for the capture; download and remove old logs")


def open_log():
    number = 1
    while True:
        path = "/mag_%04d.bin" % number
        try:
            return path, open(path, "xb")
        except OSError as exc:
            if exc.args[0] != EEXIST:
                raise
        number += 1


def main():
    check_space()
    pins = [Pin(gpio, Pin.IN, pull=None) for gpio in range(15)]
    sm = tx = rx = None
    path = None
    try:
        recovery = [waveform(gpio, recover=True) for gpio in SCL_GPIOS]
        samples = array("I", [0] * (31 + 9 * XYZ_BYTES))
        tx = DMA()
        rx = DMA()
        tx_ctrl = tx.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0, bswap=False)
        rx_ctrl = rx.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4, bswap=False)
        sm = StateMachine(0)
        sm.init(clock_phase, freq=I2C_FREQ * 28, out_base=pins[0], in_base=pins[0])
        sm.active(1)

        def transfer(packet):
            exchange(sm, tx, rx, tx_ctrl, rx_ctrl, packet, samples)

        enabled = configure(transfer, samples, recovery)
        missing = [REFS[row][col] for row, mask in enumerate(enabled)
                   for col, bit in enumerate(COL_MASKS) if not mask & bit]
        print("QMC6309 0x%02X: %d/%d configured; PIO SCL=%d Hz" %
              (ADDRESS, SENSOR_COUNT - len(missing), SENSOR_COUNT, I2C_FREQ))
        if len(missing) == SENSOR_COUNT:
            raise OSError("No QMC6309 sensors configured")
        if missing:
            print("Not configured: " + ", ".join(missing))
        plans = [(waveform(gpio, register=STATUS_REG, active_sda=mask),
                  waveform(gpio, register=XYZ_REG, read_len=XYZ_BYTES, active_sda=mask))
                 if mask else None for gpio, mask in zip(SCL_GPIOS, enabled)]
        sleep_ms(100)
        path, log = open_log()
        with log:
            log.write(pack(HEADER_FORMAT, MAGIC, CAPTURE_US, *enabled))
            print("Keep the board still. Capturing for %d s to %s; Ctrl+C to stop early." %
                  (CAPTURE_SECONDS, path))
            completed, elapsed, error = capture(log, transfer, samples, enabled, plans, recovery)
    except KeyboardInterrupt:
        print("\nStopped." if path is None else "\nStopped. Log: %s" % path)
        return
    finally:
        if sm is not None:
            sm.active(0)
        if tx is not None:
            tx.close()
        if rx is not None:
            rx.close()
        release_pins(pins)

    print("Saved %d frames in %d us (%d frames/s): %s" %
          (completed, elapsed, completed * 1_000_000 // max(1, elapsed), path))
    if error is not None:
        raise error


if __name__ == "__main__":
    main()
