"""Read nine QMC6309 IDs per SCL row using RP2350 PIO and DMA."""

from array import array
from machine import Pin
from rp2 import DMA, PIO, StateMachine, asm_pio
from time import sleep_ms, ticks_diff, ticks_us

SCL_GPIOS = (14, 13, 12, 11, 10, 9)
SDA_GPIOS = (4, 5, 3, 2, 1, 0, 6, 7, 8)
ROW_FIRST_REFS = (5, 14, 23, 32, 41, 51)
ADDRESS = 0x7C
CHIP_ID_REG = 0x00
CHIP_ID = 0x90
I2C_FREQ = 200_000
DMA_TIMEOUT_US = 5000
LINE_CHECK_SECONDS = 5

SDA_MASK = 0x01FF  # GP0..8
SCL_MASK = 0x7E00  # GP9..14
SAMPLE = 1 << 15
ID_SDA_LEVELS = tuple(SDA_MASK if CHIP_ID & (1 << bit) else 0
                      for bit in range(7, -1, -1))
ROW_OK = ((CHIP_ID, None),) * len(SDA_GPIOS)
REFS = tuple(tuple("U%d" % (first + col) for col in range(len(SDA_GPIOS)))
             for first in ROW_FIRST_REFS)
ONLINE_ROWS = tuple("  ".join("%-4s" % ref for ref in row) for row in REFS)


@asm_pio(out_init=(PIO.IN_LOW,) * 9 + (PIO.OUT_LOW,) * 6,
         out_shiftdir=PIO.SHIFT_RIGHT, in_shiftdir=PIO.SHIFT_LEFT)
def clock_phase():
    # Bits 0..14: output enable (pull low); bit 15: capture this phase.
    # Both paths take seven cycles. Output latches always stay at zero.
    wrap_target()
    label("phase")
    pull(block)
    out(pindirs, 15)
    out(x, 1)
    jmp(not_x, "no_sample")
    in_(pins, 15)
    push(block)
    jmp("phase")
    label("no_sample")
    nop()[2]
    wrap()


def waveform(gpio, recover=False, register=CHIP_ID_REG, read_len=1,
             write_value=None, active_sda=SDA_MASK):
    # Four phases per bit: SCL falls, SDA changes, SCL rises, sample.
    # The other five SCL lines stay driven low, including during START/STOP.
    high = SCL_MASK ^ (1 << gpio)
    words = array("I")
    count = 0
    prev_sda = 0

    def phase(dirs, capture=False):
        nonlocal count
        words.append(dirs | (SAMPLE if capture else 0))
        count += capture

    def pulse(sda, capture=True):
        nonlocal prev_sda
        phase(SCL_MASK | prev_sda)
        phase(SCL_MASK | sda)
        phase(high | sda)
        phase(high | sda, capture)
        prev_sda = sda

    def start():
        nonlocal prev_sda
        phase(SCL_MASK | prev_sda)
        phase(SCL_MASK)
        phase(high)
        phase(high, True)  # SDA must be released before START.
        phase(high | active_sda)
        phase(high | active_sda)
        prev_sda = active_sda

    def send_byte(value):
        for bit in range(7, -1, -1):
            pulse(0 if value & (1 << bit) else active_sda)
        pulse(0)  # Slave ACK; sample the nine lines independently.

    if recover:
        for _ in range(9):
            pulse(0, False)
    else:
        start()
        send_byte(ADDRESS << 1)
        send_byte(register)
        if write_value is not None:
            send_byte(write_value)
        else:
            start()  # Repeated START.
            send_byte((ADDRESS << 1) | 1)
            for byte in range(read_len):
                for _ in range(8):
                    pulse(0)
                pulse(active_sda if byte + 1 < read_len else 0)

    phase(SCL_MASK | prev_sda)
    phase(SCL_MASK | active_sda)
    phase(high | active_sda)
    phase(high | active_sda)
    phase(high)  # STOP: release SDA with SCL still high.
    phase(high)
    phase(high, True)
    phase(SCL_MASK)
    phase(SCL_MASK, True)  # Park every SCL low before selecting the next row.
    return words, count


def decode(samples, gpio):
    # Captures: idle, write(9), register(9), restart, read(9), ID(8),
    # master NACK, STOP, parked clocks.
    active_clock = 1 << gpio
    for index in range(len(samples) - 1):
        if (samples[index] & SCL_MASK) != active_clock:
            return [(None, "SCL level mismatch")] * 9
    if samples[-1] & SCL_MASK:
        return [(None, "SCL not parked LOW")] * 9

    # Each sample already contains the levels of all nine SDA pins.
    # Only unpack individual bytes when a column fails the common checks.
    released = samples[0] & samples[19] & samples[37] & samples[38]
    nacks = samples[9] | samples[18] | samples[28]
    if (released & SDA_MASK) == SDA_MASK and not (nacks & SDA_MASK):
        for index, levels in enumerate(ID_SDA_LEVELS, 29):
            if (samples[index] & SDA_MASK) != levels:
                break
        else:
            return ROW_OK

    results = []
    for sda in SDA_GPIOS:
        mask = 1 << sda
        chip_id = None
        if not (samples[0] & mask and samples[19] & mask):
            error = "SDA held LOW before START"
        elif samples[9] & mask:
            error = "write address NACK"
        elif samples[18] & mask:
            error = "register NACK"
        elif samples[28] & mask:
            error = "read address NACK"
        elif not (samples[37] & mask and samples[38] & mask):
            error = "SDA not released at NACK or STOP"
        else:
            chip_id = 0
            for index in range(29, 37):
                chip_id = (chip_id << 1) | bool(samples[index] & mask)
            error = None if chip_id == CHIP_ID else "unexpected ID 0x%02X" % chip_id
        results.append((chip_id, error))
    return results


def exchange(sm, tx, rx, tx_ctrl, rx_ctrl, packet, samples):
    words, count = packet
    # Arm the receiver first. Both channels are paced by SM0's FIFOs.
    rx.config(read=sm, write=samples, count=count, ctrl=rx_ctrl, trigger=True)
    tx.config(read=words, write=sm, count=len(words), ctrl=tx_ctrl, trigger=True)
    started = ticks_us()
    while rx.active() or tx.active():
        if ticks_diff(ticks_us(), started) >= DMA_TIMEOUT_US:
            raise OSError("PIO DMA timeout; scanner stopped")
    if rx.count or tx.count:
        raise OSError("PIO DMA transfer incomplete; scanner stopped")


def release_pins(pins):
    # Return the mux to SIO with SDA released before releasing the clocks.
    for gpio in SCL_GPIOS:
        pins[gpio].init(Pin.OPEN_DRAIN, pull=None, value=0)
    for gpio in SDA_GPIOS + SCL_GPIOS:
        pins[gpio].init(Pin.IN, pull=None)


def scan(capture_row, recover_row, samples, round_number):
    online = 0
    retries = 0
    problems = []
    rows = []
    dma_us = decode_us = 0
    started = ticks_us()
    for row, gpio in enumerate(SCL_GPIOS):
        for attempt in range(2):
            row_started = ticks_us()
            capture_row(row)
            captured = ticks_us()
            results = decode(samples, gpio)
            decoded = ticks_us()
            dma_us += ticks_diff(captured, row_started)
            decode_us += ticks_diff(decoded, captured)
            if results is ROW_OK or attempt:
                break
            retries += 1
            recovery_started = ticks_us()
            recover_row(row)
            dma_us += ticks_diff(ticks_us(), recovery_started)
        if results is ROW_OK:
            online += len(SDA_GPIOS)
            rows.append(ONLINE_ROWS[row])
            continue
        cells = []
        for col, (chip_id, error) in enumerate(results):
            ref = REFS[row][col]
            if error is None:
                online += 1
                cells.append("%-4s" % ref)
            else:
                cells.append(" -- " if chip_id is None else " ?%02X" % chip_id)
                problems.append((ref, row, col, error))
        rows.append("  ".join(cells))
    elapsed_us = ticks_diff(ticks_us(), started)

    print("\nScan %d       %s" % (round_number, "  ".join("SDA%d" % i for i in range(9))))
    for row, cells in enumerate(rows):
        print("SCL%d/GP%-2d   %s" % (row, SCL_GPIOS[row], cells))
    print("Online: %d/54; address=0x7C, ID[0x00]=0x90" % online)
    print("Scan time: %d.%03d ms" % divmod(elapsed_us, 1000))
    print("Timing: PIO/DMA %d us; decode %d us; other %d us" %
          (dma_us, decode_us, elapsed_us - dma_us - decode_us))
    print("Retries: %d (rows)" % retries)
    for ref, row, col, error in problems:
        print("  %s SCL%d/GP%d SDA%d/GP%d: %s" %
              (ref, row, SCL_GPIOS[row], col, SDA_GPIOS[col], error))


def main():
    pins = [Pin(gpio, Pin.IN, pull=None) for gpio in range(15)]
    sm = tx = rx = None
    try:
        print("MAGX QMC6309 matrix scanner; PIO x9; SCL=%d Hz; Ctrl+C to stop." % I2C_FREQ)
        print("LINE CHECK: all pins released, 1=HIGH, 0=LOW. HOLD %ds." % LINE_CHECK_SECONDS)
        for _ in range(LINE_CHECK_SECONDS):
            print("  SCL %s; SDA %s" % (
                "".join(str(pins[gpio].value()) for gpio in SCL_GPIOS),
                "".join(str(pins[gpio].value()) for gpio in SDA_GPIOS)))
            sleep_ms(1000)

        packets = [waveform(gpio) for gpio in SCL_GPIOS]
        recovery = [waveform(gpio, recover=True) for gpio in SCL_GPIOS]
        samples = array("I", [0] * packets[0][1])
        tx = DMA()
        rx = DMA()
        tx_ctrl = tx.pack_ctrl(size=2, inc_read=True, inc_write=False, treq_sel=0, bswap=False)
        rx_ctrl = rx.pack_ctrl(size=2, inc_read=False, inc_write=True, treq_sel=4, bswap=False)
        sm = StateMachine(0)
        sm.init(clock_phase, freq=I2C_FREQ * 28, out_base=pins[0], in_base=pins[0])
        sm.active(1)

        def recover_row(row):
            exchange(sm, tx, rx, tx_ctrl, rx_ctrl, recovery[row], samples)

        def capture_row(row):
            exchange(sm, tx, rx, tx_ctrl, rx_ctrl, packets[row], samples)

        for row in range(len(SCL_GPIOS)):
            recover_row(row)
        round_number = 1
        while True:
            scan(capture_row, recover_row, samples, round_number)
            round_number += 1
            sleep_ms(1000)
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if sm is not None:
            sm.active(0)
        if tx is not None:
            tx.close()
        if rx is not None:
            rx.close()
        release_pins(pins)


if __name__ == "__main__":
    main()
