#!/usr/bin/env python3
"""Program a v3 board fresh from JLC, one board per run.

    tools/factory.py [--isp PORT] [--hex FILE]

1. USB-C unplugged, J3 on an Uno running ArduinoISP: fuses, optiboot and the
   firmware go in over ISP, avrdude verifies each.
2. Lift the ISP probe and plug in the USB-C: the new CH343P gets its USB
   strings (ch343cfg.py) and the firmware has to answer `av` through it.

The firmware defaults to the PlatformIO build (make firmware).
"""
import argparse, os, subprocess, sys, time
from serial.tools import list_ports

import bdmcmd

TOOLS = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.expanduser("~/.platformio/packages")
AVRDUDE = os.path.join(PKG, "tool-avrdude")
BOOT = os.path.join(PKG, "framework-arduino-avr-minicore/bootloaders/optiboot_flash/bootloaders/atmega328p/"
                    "16000000L/optiboot_flash_atmega328p_UART0_115200_16000000L_B5.hex")
FIRMWARE = os.path.normpath(os.path.join(TOOLS, "../.pio/build/ATmega328PB/firmware.hex"))


def ch343s():
    return {p.serial_number: p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x1A86, 0x55D3)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--isp", help="the Uno's serial port (default: the attached Arduino Uno)")
    ap.add_argument("--hex", default=FIRMWARE, help="firmware (default: %(default)s)")
    a = ap.parse_args()

    if not os.path.exists(a.hex):
        sys.exit(f"{a.hex} missing, run make firmware")
    isp = a.isp or next((p.device for p in list_ports.comports() if p.vid == 0x2341), None)
    if not isp:
        sys.exit("no Arduino Uno found, give its port with --isp")

    before = ch343s()
    if subprocess.run([os.path.join(AVRDUDE, "avrdude"), "-C", os.path.join(AVRDUDE, "avrdude.conf"),
                       "-c", "stk500v1", "-b", "19200", "-P", isp, "-p", "m328p",
                       "-U", "lfuse:w:0xFF:m", "-U", "hfuse:w:0xDE:m", "-U", "efuse:w:0xFD:m",
                       "-U", f"flash:w:{BOOT}:i", "-U", f"flash:w:{a.hex}:i"]).returncode:
        sys.exit("ISP failed")

    print("\nISP done. Lift the ISP probe and plug in the USB-C")
    t0 = time.time()
    while not (new := ch343s().keys() - before.keys()):
        if time.time() - t0 > 60:
            sys.exit("no new CH343P within 60 s (USB-C has to be unplugged while the ISP runs)")
        time.sleep(0.5)
    sn = new.pop()
    port = ch343s()[sn]
    print(f"CH343P {sn} on {port}")
    time.sleep(1)  # udev sets the device permissions just after the node shows up

    if subprocess.run([sys.executable, os.path.join(TOOLS, "ch343cfg.py"), "--serial", sn]).returncode:
        sys.exit("CH343P config failed")
    bdmcmd.run(bdmcmd.open_port(port), "av")
    print(f"{sn} done")


if __name__ == "__main__":
    main()
