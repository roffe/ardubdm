#!/usr/bin/env python3
"""Program a v3 board fresh from JLC, one board per run.

    tools/factory.py [--isp PORT] [--hex FILE]

The board runs on its own USB-C, J3 goes to an Uno running ArduinoISP with
the Uno's 5V left off pin 2. Fuses and optiboot go in over ISP, the
firmware through optiboot on the board's USB-C at 115200 (needs D5, rev B
on), avrdude verifies each. Then the CH343P gets its USB strings
(ch343cfg.py) and the firmware has to answer `av` through it.

The firmware defaults to the PlatformIO build (make firmware).
"""
import argparse, os, subprocess, sys
from serial.tools import list_ports

import bdmcmd

TOOLS = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.expanduser("~/.platformio/packages")
AVRDUDE = os.path.join(PKG, "tool-avrdude")
BOOT = os.path.join(PKG, "framework-arduino-avr-minicore/bootloaders/optiboot_flash/bootloaders/atmega328p/"
                    "16000000L/optiboot_flash_atmega328p_UART0_115200_16000000L_B5.hex")
FIRMWARE = os.path.normpath(os.path.join(TOOLS, "../.pio/build/ATmega328PB/firmware.hex"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--isp", help="the Uno's serial port (default: the attached Arduino Uno)")
    ap.add_argument("--hex", default=FIRMWARE, help="firmware (default: %(default)s)")
    a = ap.parse_args()

    if not os.path.exists(a.hex):
        sys.exit(f"{a.hex} missing, run make firmware")
    ports = list_ports.comports()
    isp = a.isp or next((p.device for p in ports if p.vid == 0x2341), None)
    if not isp:
        sys.exit("no Arduino Uno found, give its port with --isp")
    boards = [p for p in ports if (p.vid, p.pid) == (0x1A86, 0x55D3)]
    if len(boards) != 1:
        sys.exit(f"{len(boards)} CH343P attached, plug in the USB-C of the board on the probe and no other ArduBDM")
    sn, port = boards[0].serial_number, boards[0].device
    print(f"board {sn} on {port}, ISP through {isp}")

    avrdude = [os.path.join(AVRDUDE, "avrdude"), "-C", os.path.join(AVRDUDE, "avrdude.conf"), "-p", "m328p"]
    if subprocess.run(avrdude + ["-c", "stk500v1", "-b", "19200", "-P", isp,
                                 "-U", "lfuse:w:0xFF:m", "-U", "hfuse:w:0xDE:m", "-U", "efuse:w:0xFD:m",
                                 "-U", f"flash:w:{BOOT}:i"]).returncode:
        sys.exit("ISP failed")
    if subprocess.run(avrdude + ["-c", "arduino", "-b", "115200", "-P", port,
                                 "-U", f"flash:w:{a.hex}:i"]).returncode:
        sys.exit("firmware upload over USB failed")

    if subprocess.run([sys.executable, os.path.join(TOOLS, "ch343cfg.py"), "--serial", sn]).returncode:
        sys.exit("CH343P config failed")
    bdmcmd.run(bdmcmd.open_port(port), "av")
    print(f"{sn} done")


if __name__ == "__main__":
    main()
