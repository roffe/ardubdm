# v2 board, saabdiag addon

![ArduBDM v2](../kicad_v2/ardubdm-bdm.png)

`kicad_v2/` is a saabdiag addon: the ATmega328P is on the board, no Nano and
no USB. It plugs into the saabdiag's 3.5 mm expansion jack with a straight
4 pole male-male cable and the saabdiag powers and drives it. JLC builds it
complete, the box header and the jack included. Not built or tested yet.

## Why every line has a translator

What v1 got wrong: the Nano's pins sit straight on the BDM lines. Plug it into
an ECU that is off and every pin the Nano drives tries to power the ECU through
the CPU's clamp diodes, which browns out the Nano. Power the ECU with the Nano
unplugged and DSO, FREEZE, RESET and VDD (straight into A0) power the Nano
back the same way, so it never gets a clean reset.

On v2 every BDM line goes through an SN74LVC1T45, A side on the adapter's 5 V,
B side on the target's VDD (header pin 9). With either supply off both its
sides are high impedance, so nothing flows either way:

| Signal | v2 |
|--------|----|
| BKPT/DSCLK | always driven by U1, 10k pull-up on the MCU side keeps it high while the MCU resets or is blank, 10k to VDD on the header side for when the adapter is off |
| DSI | U2 turned round by FREEZE: driven only while the target is in BDM, released for IFETCH when it runs. 1k from PD3 so a frame clocked while the target runs is harmless |
| FREEZE, DSO | U3, U4, target to MCU, 100k pull-downs so they read 0 with no target |
| RESET | 2N7002 with its gate on 5 V: PD7 low pulls RESET low, the ECU's own resets read back on PD7 through the body diode. 47k pull-up on PD7 |
| VDD | 1M into PC0 (100 nF on the pin), reads 1:1, a few µA into an unpowered adapter. 100k to ground so VCCB is 0 V with no ribbon in |
| DS, BERR | not connected, no CPU32 tool uses them (`a5`-`a7` do nothing on v2) |

The MCU pins are the Nano's (PD2-PD7, PC0), so it runs the same firmware.

## The jack

The jack J2 (PJ-320A, same as the saabdiag's), from the saabdiag's side:

| Contact | |
|---------|-|
| Sleeve | ground |
| Ring 2 | the saabdiag's switched 5 V, through a B5819W |
| Ring | the saabdiag's RS-232 driver (±5.4 V) into a 2N7002 inverter on PD0 (RX) |
| Tip | PD1 (TX) through 1k, 5 V TTL into the saabdiag's SP3221E receiver, which inverts it: USART1 on the saabdiag needs RXINV |

PB1 (D9) is tied to ground, which makes firmware 0104 and later run the UART at 250000
baud (`ADDON_BAUD`, the saabdiag's driver is specified to 250 kbps). On a Nano
D9 floats with the internal pull-up, so the USB build stays at 1 Mbaud. What
the saabdiag firmware has to do for it:

1. Switch the jack's 5 V on. There is no bootloader, the firmware answers about 0.1 s later.
2. Keep the 5 V on while a command is outstanding: `cw` and flash drivers can be silent for seconds.
3. Wait about 150 µs after the adapter's last byte before sending. Its TX low for more than 20 µs (a 0x00 at 250k) makes the saabdiag's SP3221E switch its driver off, and it takes 100 µs to come back.

A T7 dump takes about 21 s at 250k, against 7 s at 1 Mbaud over USB.

## Flashing

J3 is an AVR ISP footprint left empty. Push a 2x3 pin header or a
pogo adapter into it, the programmer powers the board through pin 2. Fuses
for the 16 MHz crystal, no bootloader, BOD at 2.7 V:

```
make
avrdude -c usbasp -p m328p -U lfuse:w:0xFF:m -U hfuse:w:0xD9:m -U efuse:w:0xFD:m -U flash:w:.pio/build/ATmega328PB/firmware.hex:i
```

## Regenerating

KiCad 10, and Freerouting 2.4.1 in `$FREEROUTING` only to route again:

```
python3 tools/gen.py --fab               # stored routing, DRC, gerbers, BOM, CPL in kicad_v2/fab/
env REROUTE=1 python3 tools/gen.py --fab # autoroute again
python3 tools/render3d.py                # kicad_v2/ardubdm-*.png
python3 tools/jlcrot.py kicad_v2/ardubdm.kicad_pcb   # JLC rotations into tools/jlc_corrections.json, rerun --fab after
```

`tools/kigen.py`, `finish.py` and `jlcrot.py` come from the saabdiag repo.
JLC basic parts except the ATmega328P, the four SN74LVC1T45, the box header
and the jack. The CPL is turned onto JLC's own footprints
(`tools/jlc_corrections.json`; the jack's entry is matched by hand, its pads
have names, not numbers). The box header's key faces the MCU, like v1.
