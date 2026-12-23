#!/usr/bin/env python3
"""Set the USB product and manufacturer strings in a CH343P's EEPROM.

    tools/ch343cfg.py                       every attached CH343P: ArduBDM / roffe.nu
    tools/ch343cfg.py --read                show the EEPROM, change nothing
    tools/ch343cfg.py --serial 5D34010039 --product X --manufacturer Y
    tools/ch343cfg.py --image FILE          write a saved EEPROM image back

The old EEPROM is saved to ch343-<serial>.bin before the first write. The
chip's own serial number is written into the serial string so it survives.
New strings show after the board is replugged. Needs write access to the USB
device node (udev rule in docs/board-v3.md).

Protocol and layout from WCH's libch343 (ch343ser_linux, ch34x_cfg_*).
"""
import argparse, os, sys, time
import usb.core

VID, PID = 0x1A86, 0x55D3
REQ, INDEX = 0x54, 0xA001
EEP_LEN = 0x78
MAGIC = b"S#"
CFG = 2
SERIAL, PRODUCT, MANUFACTURER = (0x10, 0x18, 10), (0x28, 0x28, 18), (0x50, 0x28, 18)  # offset, size, max chars
SERIAL_EN, PRODUCT_EN, MANUFACTURER_EN = 0x80, 0x40, 0x20


def eep_read(dev):
    return bytes(dev.ctrl_transfer(0xC0, REQ, off << 8, INDEX, 1)[0] for off in range(EEP_LEN))


def eep_write(dev, img, old):
    # magic last: a write cut short on a blank chip leaves it on ROM defaults
    for off in list(range(2, EEP_LEN)) + [0, 1]:
        if img[off] == old[off]:
            continue
        dev.ctrl_transfer(0x40, REQ, off << 8 | img[off], INDEX, None)
        dev.ctrl_transfer(0x40, 0x5E, 0x0A, 0, None)  # libch343 sends this after every byte
        time.sleep(0.001)


def put_string(img, field, s):
    off, size, maxlen = field
    if len(s) > maxlen or not s.isascii():
        sys.exit(f"{s!r}: at most {maxlen} ASCII characters")
    n = 2 * (len(s) + 1)
    img[off:off + size] = (bytes([n, n, 3]) + s.encode("utf-16-le")).ljust(size, b"\0")


def get_string(img, field):
    off, size, _ = field
    n = img[off + 1]
    if img[off + 2] != 3 or not 2 <= n <= size - 1:
        return None
    return img[off + 3:off + 1 + n].decode("utf-16-le", "replace")


def show(img):
    if img[:2] != MAGIC:
        print("  EEPROM not configured, chip runs on ROM defaults")
        return
    cfg = img[CFG]
    print(f"  VID:PID {img[5]:02x}{img[4]:02x}:{img[7]:02x}{img[6]:02x}  bcdDevice {img[9]:x}.{img[8]:02x}  "
          f"{img[10] * 2} mA  attributes {img[11]:02x}  cfg {cfg:02x}")
    for name, field, bit in (("serial", SERIAL, SERIAL_EN), ("product", PRODUCT, PRODUCT_EN),
                             ("manufacturer", MANUFACTURER, MANUFACTURER_EN)):
        print(f"  {name:12s} {'on ' if cfg & bit else 'off'} {get_string(img, field)!r}")


def base_image(dev, old):
    if old[:2] == MAGIC:
        return bytearray(old)
    img = bytearray(EEP_LEN)
    img[:2] = MAGIC
    img[4:6] = dev.idVendor.to_bytes(2, "little")
    img[6:8] = dev.idProduct.to_bytes(2, "little")
    img[8:10] = dev.bcdDevice.to_bytes(2, "little")
    c = dev.get_active_configuration()
    img[10], img[11] = c.bMaxPower, c.bmAttributes
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serial", help="only the chip with this USB serial number")
    ap.add_argument("--product", default="ArduBDM")
    ap.add_argument("--manufacturer", default="roffe.nu")
    ap.add_argument("--read", action="store_true", help="show the EEPROM and exit")
    ap.add_argument("--image", help="write this saved EEPROM image instead")
    a = ap.parse_args()

    try:
        devs = [d for d in usb.core.find(find_all=True, idVendor=VID, idProduct=PID)
                if not a.serial or d.serial_number == a.serial]
    except ValueError:
        sys.exit("can't open the CH343P's USB device, install the udev rule (docs/board-v3.md) and replug")
    if not devs:
        sys.exit("no CH343P (1a86:55d3) found")
    for dev in devs:
        sn = dev.serial_number
        old = eep_read(dev)
        print(f"{sn} ({dev.manufacturer} / {dev.product}):")
        show(old)
        if a.read:
            continue
        if a.image:
            img = bytearray(open(a.image, "rb").read())
            if len(img) != EEP_LEN:
                sys.exit(f"{a.image}: want {EEP_LEN} bytes, got {len(img)}")
        else:
            img = base_image(dev, old)
            if sn:
                put_string(img, SERIAL, sn)
                img[CFG] |= SERIAL_EN
            put_string(img, PRODUCT, a.product)
            put_string(img, MANUFACTURER, a.manufacturer)
            img[CFG] |= PRODUCT_EN | MANUFACTURER_EN
        if img == old:
            print("  already set")
            continue
        backup = f"ch343-{sn}.bin"
        if not os.path.exists(backup):
            open(backup, "wb").write(old)
            print(f"  old EEPROM saved to {backup}")
        eep_write(dev, img, old)
        new = eep_read(dev)
        if new != img:
            sys.exit(f"  verify failed:\n  want {img.hex()}\n  got  {new.hex()}")
        print("  written and verified, now:")
        show(new)
        print("  replug the board to see it")


if __name__ == "__main__":
    main()
