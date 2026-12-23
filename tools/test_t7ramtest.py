#!/usr/bin/env python3
"""Runs t7ramtest against a simulated ArduBDM and T7 with wiring faults."""
import contextlib, io
import t7ramtest as t


class FakeT7:
    """One bytearray per RAM chip; wire(lane, offset) is the address the chip sees."""

    def __init__(self, wire=lambda lane, off: off, fault=lambda lane, off, b: b, float_lane=None, float_bits=(0, 0)):
        self.wire, self.fault, self.float_lane, self.float_bits = wire, fault, float_lane, float_bits
        self.ram = [bytearray(0x40000), bytearray(0x40000)]
        self.regs, self.bus, self.out = {}, [0, 0], b""

    def store(self, addr, data):
        for i, b in enumerate(data, addr):
            lane = i & 1
            self.bus[lane] = b
            if i >= 0xFF0000:
                self.regs[i] = b
            else:
                assert t.BASE <= i < t.BASE + t.SIZE, "write outside the RAM: %X" % i
                self.ram[lane][self.wire(lane, i - t.BASE & ~1)] = b

    def ram_on(self):
        return not self.regs.get(0xFFF700, 0x80) & 0x80 and self.regs.get(0xFFF706, 0) & 0x10

    def load(self, addr, n):
        for i in range(addr, addr + n):
            lane = i & 1
            if i >= 0xFF0000:
                self.bus[lane] = self.regs[i]
            elif i < 0x80000:
                self.bus[lane] = {4: 0, 5: 1}.get(i, 0xFF)
            elif lane != self.float_lane and self.ram_on():
                off = i - t.BASE & ~1
                b, z = self.fault(lane, off, self.ram[lane][self.wire(lane, off)]), self.float_bits[lane]
                self.bus[lane] = b & ~z | self.bus[lane] & z
            yield self.bus[lane]

    def write(self, msg):
        line, _, blob = msg.partition(b"\r")
        line = line.decode()
        op, addr = line[:2], int(line[2:10] or "0", 16)
        if op == "mD":
            self.out += bytes(self.load(addr, int(line[10:], 16)))
        elif op == "mS":
            assert len(blob) == int(line[10:], 16) <= 1024
            self.store(addr, blob)
        elif op in ("mW", "mB"):
            assert len(line) == (14 if op == "mW" else 12)
            self.store(addr, bytes.fromhex(line[10:]))
        else:
            assert op in ("cs", "rW")
        self.out += t.FLAG_OK

    def read(self, n):
        r, self.out = self.out[:n], self.out[n:]
        return r


def short(lane, off):  # A16 and A17 bridged, either one pulls both low
    return off if off & 0x30000 == 0x30000 else off & 0xFFFF


EVEN, ODD = t.LANES
CASES = [
    ("good mod", FakeT7(), ["PASS"]),
    ("address wires swapped on one chip", FakeT7(
        lambda l, o: o if l else o & 0xFFFF | (o & 0x10000) << 1 | (o & 0x20000) >> 1), ["PASS"]),
    ("stock 64 KB", FakeT7(lambda l, o: o & 0xFFFF),
     [EVEN + ": A16 has no effect, pin 31", ODD + ": A17 has no effect, pin 2", "!: A15"]),
    ("A17 open on the odd chip", FakeT7(lambda l, o: o & 0x1FFFF if l else o),
     [ODD + ": A17 has no effect, pin 2", "!A16", "!" + EVEN]),
    ("A16 and A17 bridged", FakeT7(short), ["A16 looks tied", "A17 looks tied", "!no effect"]),
    ("odd chip not answering", FakeT7(float_lane=1), [ODD + ": no answer", "!" + EVEN]),
    ("data bit 3 stuck high", FakeT7(fault=lambda l, o, b: b if l else b | 8), [EVEN + ": D11 bad, pin 17", "!" + ODD]),
    ("pins 4-10, 12 and 13 open on the even chip", FakeT7(
        lambda l, o: o if l else o & ~0x21FA, float_bits=(1, 0)),
     [EVEN + ": D8 bad, pin 13", EVEN + ": A1 has no effect, pin 12", "A13 has no effect, pin 4", "!: A2 ", "!" + ODD]),
    ("one bad cell in the top bank", FakeT7(
        fault=lambda l, o, b: b & 0xFE if l and o == 0x31234 else b), ["1 bad bytes, F31235 to F31235, wrong bits 01"]),
]

for name, ecu, expect in CASES:
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        ok = t.run(ecu)
    text = log.getvalue() + ("PASS" if ok else "")
    for e in expect:
        assert (e[1:] not in text) if e[0] == "!" else (e in text), "%s: %r\n%s" % (name, e, text)
    assert ok == (expect == ["PASS"]), name + "\n" + text
    print("ok  " + name)
