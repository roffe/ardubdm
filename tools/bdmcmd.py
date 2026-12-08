#!/usr/bin/env python3
"""Send ardubdm commands from the command line or an interactive prompt.

    tools/bdmcmd.py [-p PORT] cmd [cmd ...]     run commands, print replies
    tools/bdmcmd.py [-p PORT]                   interactive, one command per line

Replies are printed as the adapter sends them; the flag byte shows as OK or
ERR. A block dump (mD, hD) is shown as a hex dump, or saved with a file name
after it; a block write (mS, hL) takes its data from a file:
"mS00100000 driver/am29prog.bin" (length filled in).

When the port won't open because a BDM Tool started with --server holds it,
that BDM Tool is asked to lend it (release) and to take it back when this
exits (reclaim), over 127.0.0.1:47201.
"""
import argparse, atexit, glob, socket, sys, time
import serial

SHARE = ("127.0.0.1", 47201)  # bdmtool's --server (bdm/share.go)


def bdmtool(cmd):
    """One command to a BDM Tool started with --server: its answer, "ok" or "err <reason>"."""
    try:
        with socket.create_connection(SHARE, timeout=10) as s:
            s.sendall(cmd.encode() + b"\n")
            return s.makefile().readline().strip() or "err no answer"
    except OSError as e:
        return "err %s" % e


def open_serial(port):
    try:
        return serial.Serial(port, 1000000, timeout=3, dsrdtr=False, rtscts=False)
    except serial.SerialException:
        if bdmtool("release") != "ok":
            raise
    for _ in range(20):  # the port closes a moment after bdmtool answers
        try:
            p = serial.Serial(port, 1000000, timeout=3, dsrdtr=False, rtscts=False)
            break
        except serial.SerialException:
            time.sleep(0.1)
    else:
        bdmtool("reclaim")
        sys.exit("BDM Tool released %s but it still won't open" % port)
    print("borrowed %s from BDM Tool" % port, file=sys.stderr)

    def give_back():
        p.close()
        bdmtool("reclaim")
    atexit.register(give_back)
    return p

FLAG_OK, FLAG_ERR = 0x0d, 0x07


def open_port(port):
    if not port:
        ports = glob.glob("/dev/serial/by-id/usb-roffe.nu_ArduBDM_*")
        if not ports:
            sys.exit("no ArduBDM found by name, give -p PORT")
        port = ports[0]
    p = open_serial(port)
    # A Nano resets on the DTR edge at open. Keep DTR asserted and stop the
    # close from dropping it (HUPCL), so only the first open after plugging in
    # resets the board; then probe instead of waiting for the bootloader.
    p.dtr = True
    try:
        import termios
        attr = termios.tcgetattr(p.fd)
        attr[2] &= ~termios.HUPCL
        termios.tcsetattr(p.fd, termios.TCSANOW, attr)
    except Exception:
        pass
    t0 = time.time()
    while True:
        p.timeout = 0.3
        p.reset_input_buffer()
        p.write(b"av\r")
        _, text, ok = read_reply(p)
        if ok and text.strip():
            break
        if time.time() - t0 > 4:
            sys.exit("no answer from the adapter on " + port)
        time.sleep(1.2)  # > the bootloader's 1 s timeout, so probes never keep it alive
    p.timeout = 3
    return p


def read_reply(p, binary=0):
    """Read a reply: optional binary bytes, then text lines, then the flag."""
    data = p.read(binary) if binary else b""
    if binary and len(data) < binary:
        return data, "short read: %d of %d bytes" % (len(data), binary), False
    text = b""
    while True:
        b = p.read(1)
        if not b:
            return data, text.decode(errors="replace") + " (timeout)", False
        if b[0] == FLAG_ERR:
            return data, text.decode(errors="replace"), False
        if b[0] == FLAG_OK:
            # CR LF ends a text line; a CR with nothing after it is the OK flag
            p.timeout, t = 0.05, p.timeout
            nxt = p.read(1)
            p.timeout = t
            if nxt != b"\n":
                return data, text.decode(errors="replace"), True
            text += b"\n"
            continue
        text += b


def hexdump(data, base):
    for i in range(0, len(data), 16):
        row = data[i:i + 16]
        print("%08X  %-48s %s" % (base + i, " ".join("%02X" % b for b in row),
                                   "".join(chr(b) if 32 <= b < 127 else "." for b in row)))


def run(p, line):
    line = line.strip()
    if not line:
        return
    cmd, _, arg = line.partition(" ")
    binary = 0
    a = 6 if cmd[0] == "h" else 10  # end of the address: hD/hL take 4 digits, mD/mS 8
    if cmd[:2] in ("mS", "hL") and arg:  # block write from a file
        blob = open(arg, "rb").read()
        cmd = "%s%04X" % (cmd[:a], len(blob))
        p.write(cmd.encode() + b"\r" + blob)
    else:
        if cmd[:2] in ("mD", "hD"):
            binary = int(cmd[a:a + 4], 16)
        p.write(cmd.encode() + b"\r")
    data, text, ok = read_reply(p, binary)
    if data and arg:
        open(arg, "wb").write(data)
    elif data:
        hexdump(data, int(cmd[2:a], 16))
    text = text.strip()
    print("%s -> %s%s" % (cmd, text + " " if text else "", "OK" if ok else "ERR"))
    return ok


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-p", "--port", help="serial port (default: first ttyACM/ttyUSB)")
    ap.add_argument("cmd", nargs="*", help="commands; none = interactive")
    a = ap.parse_args()
    p = open_port(a.port)
    if a.cmd:
        for c in a.cmd:
            run(p, c)
        return
    print("ardubdm on %s, one command per line, Ctrl-D to quit" % p.port)
    try:
        while True:
            run(p, input("> "))
    except (EOFError, KeyboardInterrupt):
        print()


if __name__ == "__main__":
    main()
