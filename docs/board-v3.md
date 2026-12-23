# v3 board, USB-C

![ArduBDM v3](../kicad_v3/ardubdm-usb.png)

`kicad_v3/` is v2's MCU and BDM front end with USB on the board instead of
the saabdiag jack: USB-C on the left edge, a CH343P USB-UART, a reset button
and LED's. 65.5 x 22.6 mm, two layers, every part from JLC except the ISP
header. Built and tested 2026-11-30: T7 read, write and verify, T5.5 read and
flash with verify. Rev C gives the through-hole pads thermal reliefs in the
GND pours: on rev A and B the USB-C shell legs sit in solid copper on both
layers, and the rev B batch came back with them badly soldered.

## USB

The CH343P is a class CDC device, so it needs no driver on Windows 10+, macOS
or Linux, and it has no latency timer, so short replies come back at once (an
FTDI holds them up to 16 ms). It runs its I/O on the same 5 V as the MCU.
PB1 floats, so the firmware runs at 1 Mbaud. DSR and CTS are tied low (always
ready): they carry ground from the chip's exposed pad out to the pour.

## LED's and button

| LED | Lit when |
|-----|----------|
| USB (green) | the host has configured the CH343P (its ACT# pin) |
| RX, TX | the UART line is low, so they flicker with traffic. Straight on the lines, no firmware involved |
| BDM (red, next to the translators; labelled from rev B) | FREEZE is high: the target is halted in background mode |

S1 resets the MCU, not the ECU (`cR`/`cs` do that).

## DTR reset and flashing over USB

DTR resets the MCU through C20 like a Nano. What differs is D5, a 1N4148WS from
RESET to +5V. Boards marked "rev B" or "rev C" on the back have it, boards from
the first order (just "ArduBDM v3") don't.

| | Without D5 | With D5 |
|---|---|---|
| DTR pulse | has to last past the AVR's 65 ms start-up delay: 60 ms fails, 80 ms works. Released earlier the board streams zeros instead of booting | 0.1 to 100 ms all boot |
| avrdude | `-c stk500v1 -F -b 115200`. Not `-c arduino`: since avrdude 7.1 it lets go of DTR 100 us after asserting it, which locks the board up | `-c arduino` syncs every time and reads the signature |
| bdmtool | 3.0.14 or later, 3.0.13 and older pulse 10 ms and can't connect | any |

The cause is C20 kicking RESET to about 10 V when DTR is released (the 328P has
no clamp diode on RESET). To fix a first order board, put a 1N4148 from J3 pin 5
(RESET) to pin 2 (+5V), band on pin 2. Bench-tested with a 1N5817 in the same place.

With optiboot on it the firmware updates over USB: bdmtool's Firmware menu,
`make flash`, or avrdude as above.

## Bootloader

Goes in once, through J3 with an ISP programmer. Fuses for the 16 MHz
crystal, 512 byte boot section, BOD at 2.7 V. The hex is MiniCore's, PlatformIO
already has it:

```
avrdude -c usbasp -p m328p -U lfuse:w:0xFF:m -U hfuse:w:0xDE:m -U efuse:w:0xFD:m -U flash:w:$HOME/.platformio/packages/framework-arduino-avr-minicore/bootloaders/optiboot_flash/bootloaders/atmega328p/16000000L/optiboot_flash_atmega328p_UART0_115200_16000000L_B5.hex:i
```

After that the firmware goes in over USB like on a Nano.

## Programming new boards

Boards fresh from JLC in one go: put ArduinoISP on an Uno (Arduino IDE,
File > Examples > ArduinoISP), wire it to J3 but leave the Uno's 5V off pin
2, plug in the board's USB-C and run `tools/factory.py` (`make firmware`
first). It burns the fuses above and optiboot through the Uno, puts the
firmware in over the board's USB-C at 115200 (needs D5, so rev B on), writes
the USB strings (below, needs the udev rule) and checks that the
firmware answers `av`. One board per run, `--isp PORT` if it doesn't find the
Uno. The board has to run on its own USB: fed from the Uno through a hand-held
probe, its 10 uF charging off the Uno's 5V knocks the Uno off USB every few
boards and ArduinoISP stops answering until the Uno is replugged.

## USB strings

Out of the box the CH343P says "USB Single Serial" and no
manufacturer. `tools/ch343cfg.py` writes product "ArduBDM" and manufacturer
"roffe.nu" into its EEPROM (and the chip's own serial number into the serial
string, so it stays). It saves the old EEPROM to `ch343-<serial>.bin` first,
`--read` only shows it, `--image FILE` writes a saved one back. Replug after.
It needs pyusb and write access to the USB device:

```
echo 'ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="1a86", ATTR{idProduct}=="55d3", GROUP="uucp", MODE="0660", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/71-ch343.rules
sudo udevadm control --reload
python3 tools/ch343cfg.py
```

## Regenerating

```
python3 tools/gen_v3.py --fab               # stored routing, DRC, gerbers, BOM, CPL in kicad_v3/fab/
env REROUTE=1 python3 tools/gen_v3.py --fab # autoroute again
python3 tools/render3d.py kicad_v3          # kicad_v3/ardubdm-*.png
python3 tools/jlcrot.py kicad_v3/ardubdm.kicad_pcb tools/jlc_corrections_v3.json   # rerun --fab after
```

The USB corner (D+/D- crossover, VBUS bar on the bottom, CC and V3) is laid by
hand in `gen_v3.py`, Freerouting does the rest. Extended JLC parts: the
ATmega328P, SN74LVC1T45, box header, USB-C socket and CH343P.
