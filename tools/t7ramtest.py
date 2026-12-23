#!/usr/bin/env python3
"""Test the SRAM of a Trionic 7 with the 256 KB mod (two 628128) over an ArduBDM.

    tools/t7ramtest.py [-p PORT]                 wiring and data, 30 s
    tools/t7ramtest.py [-p PORT] --stress [N]    the same, then N stress loops

Resets the ECU into BDM, opens the SRAM chip selects to 256 KB at F00000,
checks every data and address line on each chip, then fills and reads back all
256 KB twice (random data, then the same data inverted). A stock 64 KB T7 fails
the address check on A16 and A17. Pin numbers are the 628128's, for CPU A1 on
the chip's A0 and D0/D8 on its I/O 0.

--stress lets the ECU's own CPU work the RAM at full bus speed from its on-chip
RAM (driver/t7ram.s): a march test with five patterns, random longs, byte
writes and a retention pause. It plants errors first and must find them.

RAM contents are lost. The flash write strobe (CS1) stays off, so the flash
can't change. The ECU is left halted: switch it off and on afterwards.
"""
import argparse, os, random, struct, sys, time
import bdmcmd

BASE, SIZE = 0xF00000, 0x40000
FLAG_OK, FLAG_ERR = b"\x0d", b"\x07"
ADDR_PINS = (12, 11, 10, 9, 8, 7, 6, 5, 27, 26, 23, 25, 4, 28, 3, 31, 2)  # A0-A16
DATA_PINS = (13, 14, 15, 17, 18, 19, 20, 21)
LANES = ("D8-D15 chip (even addresses)", "D0-D7 chip (odd addresses)")

SETUP = [
    "mW00FFFA0040CF",  # SIMCR: bus monitor stays on in BDM
    "mB00FFFA2104",    # SYPCR: watchdog off, bus monitor on
    "mW00FFFA047F00",  # SYNCR: 16.78 MHz, the stock bus speed
    "mW00FFF7000000",  # ADCMCR: ADC module on, PORTADA is dead without it
    "mW00FFF7061000",  # PORTADA bit 12: SRAM enable
]
# As the T7 firmware sets them, but with block size 5 (256 KB) instead of 3 (64 KB)
CHIP_SELECTS = [
    (0xFFFA44, 0x2FFF),                        # CSPAR0
    (0xFFFA52, 0x0000),                        # CSOR1: flash write strobe off
    (0xFFFA4C, 0xF005), (0xFFFA4E, 0x6830),  # CS0: RAM read
    (0xFFFA58, 0xF005), (0xFFFA5A, 0x5030),  # CS3: RAM write D8-D15
    (0xFFFA5C, 0xF005), (0xFFFA5E, 0x3030),  # CS4: RAM write D0-D7
]


def cmd(p, line, blob=b"", reply=0):
    """Send a command and optional block data, return `reply` raw bytes."""
    p.write(line.encode() + b"\r" + blob)
    data = p.read(reply + 1)
    if len(data) == reply + 1 and data[-1:] == FLAG_OK:
        return data[:-1]
    if not reply and data and data != FLAG_ERR:
        data += p.read_until(FLAG_ERR)
        sys.exit("%s: %s" % (line, data.rstrip(FLAG_ERR).decode(errors="replace").strip()))
    sys.exit("%s: %s" % (line, "BDM error" if data[-1:] == FLAG_ERR else "no answer"))


def read_word(p, addr):
    return cmd(p, "mD%08X0002" % addr, reply=2)


def setup(p):
    cmd(p, "cs")
    cmd(p, "rW0E00000005")  # SFC, DFC: supervisor data
    cmd(p, "rW0F00000005")
    for line in SETUP:
        cmd(p, line)
    for addr, val in CHIP_SELECTS:
        cmd(p, "mW%08X%04X" % (addr, val))
    for addr, val in CHIP_SELECTS:
        got = int.from_bytes(read_word(p, addr), "big")
        if got != val:
            sys.exit("chip select register %06X reads %04X, wrote %04X: is this a T7?" % (addr & 0xFFFFFF, got, val))


def data_test(p):
    """Bits that don't follow what was written, as a 16-bit mask."""
    bad = 0
    for v in (0x0000, 0xFFFF, 0x5555, 0xAAAA):
        cmd(p, "mW%08X%04X" % (BASE, v))
        for flash in (0, 4):  # two flash words: an undriven bit follows the last one read
            read_word(p, flash)
            bad |= v ^ int.from_bytes(read_word(p, BASE), "big")
    return bad


def dead_lines(p, base, mask):
    """Address lines that reach the same cell high or low from `base`, one set per chip."""
    dead = (set(), set())
    for n in range(1, 18):
        a = BASE + base
        cmd(p, "mW%08X5555" % a)
        cmd(p, "mW%08XAAAA" % (a ^ 1 << n))
        read_word(p, 4)
        got = read_word(p, a)
        for lane, m in enumerate(mask):
            if m and got[lane] & m == 0xAA & m:
                dead[lane].add(n)
    return dead


def wiring_test(p):
    bad = data_test(p).to_bytes(2, "big")
    good = [b ^ 0xFF for b in bad]
    low, high = dead_lines(p, 0, good), dead_lines(p, SIZE - 2, good)
    faults = []
    for lane, name in enumerate(LANES):
        if not good[lane]:
            faults.append(name + ": no answer, check VCC (32), GND (16), CS1 (22), CS2 (30), OE (24), WE (29)")
            continue
        for b in range(8):
            if bad[lane] >> b & 1:
                faults.append("%s: D%d bad, pin %d" % (name, b if lane else b + 8, DATA_PINS[b]))
        for n in sorted(low[lane] | high[lane]):
            why = "has no effect" if n in low[lane] & high[lane] else "looks tied to another line"
            faults.append("%s: A%d %s, pin %d" % (name, n, why, ADDR_PINS[n - 1]))
    return faults


def fill_test(p, data):
    for off in range(0, SIZE, 0x400):
        cmd(p, "mS%08X0400" % (BASE + off), data[off:off + 0x400])
    got = b"".join(cmd(p, "mD%08X8000" % (BASE + off), reply=0x8000) for off in range(0, SIZE, 0x8000))
    faults = []
    for lane in (0, 1):
        bad = [(BASE + i, got[i] ^ data[i]) for i in range(lane, SIZE, 2) if got[i] != data[i]]
        if bad:
            bits = 0
            for _, x in bad:
                bits |= x
            faults.append("%s: %d bad bytes, %06X to %06X, wrong bits %02X"
                          % (LANES[lane], len(bad), bad[0][0], bad[-1][0], bits))
    return faults


CODE = 0x100000  # on-chip TPU RAM
MARCH, FILL, RWRITE, RCHECK, BYTES = (CODE + 4 * i for i in range(5))
WORDS, LAST = SIZE // 2, BASE + SIZE - 2
PAUSE = 5  # s


def call(p, entry, count, start=BASE, step=2, expect=0, write=0, flash=0):
    """Run one entry of t7ram.s, return (bad reads, wrong bits, first and last bad address)."""
    regs = {1: count, 2: expect, 3: write, 4: 0, 5: 0, 8: start, 9: step & 0xFFFFFFFF, 10: 0, 11: 0, 12: flash}
    for n, v in regs.items():
        cmd(p, "rA%02X%08X" % (n, v))
    cmd(p, "cw%08X7530" % entry, reply=10)
    return struct.unpack(">4I", cmd(p, "mD%08X0010" % (CODE + call.result), reply=16))


def lcg(seed, n):
    for _ in range(n):
        seed = (seed * 69069 + 1) & 0xFFFFFFFF
    return seed


def stress(p, loops):
    code = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../driver/t7ram.bin"), "rb").read()
    call.result = len(code) - 16
    p.timeout = 35
    cmd(p, "mW00FFFB041000")  # RAMBAR: TPU RAM at CODE
    cmd(p, "mW00FFFB000000")
    cmd(p, "rW0B00002700")    # interrupts off
    cmd(p, "mS%08X%04X" % (CODE, len(code)), code)
    if cmd(p, "mD%08X%04X" % (CODE, len(code)), reply=len(code)) != code:
        sys.exit("the test program did not load into the on-chip RAM")

    call(p, FILL, WORDS, write=0x5555)
    cmd(p, "mW00F2A5A45755")
    got = call(p, MARCH, WORDS, expect=0x5555, write=0xAAAA)
    if got != (1, 0x0200, 0xF2A5A4, 0xF2A5A4):
        sys.exit("march test missed the planted error: %X %X %X %X" % got)
    call(p, RWRITE, SIZE // 4, expect=1)
    if int.from_bytes(cmd(p, "mD%08X0004" % (LAST - 2), reply=4), "big") != lcg(1, SIZE // 4):
        sys.exit("random fill did not reach the last long")
    old = cmd(p, "mD00F3C3C30001", reply=1)[0]
    cmd(p, "mB00F3C3C3%02X" % (old ^ 0x10))
    got = call(p, RCHECK, SIZE // 4, expect=1)
    if got[0] != 1 or got[1] & 0xFFFF != 0x0010 or got[2:] != (0xF3C3C0, 0xF3C3C0):
        sys.exit("random test missed the planted error: %X %X %X %X" % got)
    print("planted errors: found")

    ok = True

    def check(name, got):
        nonlocal ok
        if got[0]:
            ok = False
            print("  FAIL %s: %d bad reads, %06X to %06X, wrong bits %04X (D15-D0)"
                  % (name, got[0], got[2], got[3], got[1] & 0xFFFF))

    for loop in range(1, loops + 1):
        t0 = time.time()
        for v in (0x0000, 0x5555, 0x3333, 0x0F0F, 0x00FF):
            inv = v ^ 0xFFFF
            call(p, FILL, WORDS, write=v)
            for start, step, flash in ((BASE, 2, 0), (LAST, -2, 4)):
                for a, b in ((v, inv), (inv, v)):
                    check("march %04X to %04X %s" % (a, b, "up" if step > 0 else "down"),
                          call(p, MARCH, WORDS, start, step, a, b, flash))
        for i in range(8):
            seed = loop * 1000003 + i * 7919
            call(p, RWRITE, SIZE // 4, expect=seed)
            check("random %d" % seed, call(p, RCHECK, SIZE // 4, expect=seed))
        for odd in (0, 1):
            call(p, FILL, WORDS, write=0x5A5A)
            call(p, BYTES, WORDS, BASE + odd, write=0xA5)
            v = 0x5AA5 if odd else 0xA55A
            check("byte writes, %s addresses" % ("odd" if odd else "even"), call(p, MARCH, WORDS, expect=v, write=v))
        for v in (0x5555, 0xAAAA):
            call(p, FILL, WORDS, write=v)
            time.sleep(PAUSE)
            check("%04X held for %d s" % (v, PAUSE), call(p, MARCH, WORDS, expect=v, write=v, flash=4))
        print("stress loop %d of %d: %s, %.0f s" % (loop, loops, "no errors so far" if ok else "FAIL", time.time() - t0), flush=True)
    return ok


def run(p):
    setup(p)
    print("ECU halted, SRAM chip selects open to 256 KB")
    data = random.Random(7).randbytes(SIZE)
    ok = True
    for name, test in (
        ("data and address lines", lambda: wiring_test(p)),
        ("256 KB random data", lambda: fill_test(p, data)),
        ("256 KB inverted", lambda: fill_test(p, bytes(b ^ 0xFF for b in data))),
    ):
        print("%s: " % name, end="", flush=True)
        faults = test()
        print("FAIL" if faults else "OK")
        for f in faults:
            print("  " + f)
        ok = ok and not faults
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", help="serial port (default: the first v3 ArduBDM)")
    ap.add_argument("--stress", metavar="N", type=int, nargs="?", const=1, default=0, help="stress loops (default 1)")
    a = ap.parse_args()
    p = bdmcmd.open_port(a.port)
    ok = run(p)
    if ok and a.stress:
        ok = stress(p, a.stress)
    print("PASS, all 256 KB works" if ok else "FAIL")
    print("Switch the ECU off and on before using it, its RAM is full of test data")
    sys.exit(not ok)


if __name__ == "__main__":
    main()
