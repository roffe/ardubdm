# ArduBDM

![ArduBDM](ardubdm.jpg)

CPU32 (MC68331/MC68332/MC68376/MC68F375, Trionic 5/7/8 ECU) background debug mode adapter
on an ATmega328P/PB. Bit-banged BDM, driven over the serial port.

Build with `make` (`make clean` to start over; both wrap PlatformIO), flash
with `make flash` (finds a v3 board by its USB name, a Nano needs `PORT=/dev/ttyUSB0`), or take `ardubdm-*.hex`
from a GitHub release (tag `v*`) or the rolling `nightly` pre-release (rebuilt on every
push to master) and flash it with
avrdude: `avrdude -c arduino -p m328p -P /dev/ttyUSB0 -b 115200 -U flash:w:ardubdm-vX.hex`
(a v3 board without D5 takes `-c stk500v1 -F` instead, see below).

## Wiring

10-pin CPU32 BDM header to Arduino pin. All signals sit on PORTD so one
register write clocks a bit. Target is 5V CPU32, no level shifting needed.

| BDM pin | Signal      | Arduino | AVR | Direction                                  |
|---------|-------------|---------|-----|--------------------------------------------|
| 1       | DS          | D8      | PB0 | in, unused by CPU32 BDM, wired for other targets |
| 2       | BERR        | D6      | PD6 | input by default; `a5`/`a6`/`a7` drive low / high / release. Wired to the MCU on the T7 |
| 3       | GND         | GND     |     |                                            |
| 4       | BKPT/DSCLK  | D5      | PD5 | out, serial clock while in BDM             |
| 5       | GND         | GND     |     |                                            |
| 6       | FREEZE      | D4      | PD4 | in, high = target is in BDM                |
| 7       | RESET       | D7      | PD7 | out low or released, never driven high     |
| 8       | IFETCH/DSI  | D3      | PD3 | out, data to target (only driven while clocking) |
| 9       | VDD         | A0      | PC0 | analog in, target voltage shown by `as`, not tied to Nano 5V |
| 10      | IPIPE/DSO   | D2      | PD2 | in, data from target                       |

BDM header (top view, pin 1 marked on the ECU board):

```
 1 DS      2 BERR
 3 GND     4 BKPT/DSCLK
 5 GND     6 FREEZE
 7 RESET   8 DSI
 9 VDD    10 DSO
```

Connecting the cable to an ECU: neither ECU comes with the header fitted, so
solder one in. The T7 has holes for the full standard 2x5 header, so the plug
goes on 1:1 with the red stripe at pin 1. The T5 has holes for a 2x4 header
without pins 1 (DS) and 2 (BERR): plug holes 1 and 2, the column at the red
stripe, stay empty and holes 3-10 go on the pins. The two ECUs are rotated
relative to each other. bdmtool's README, "Connecting", has the details. On
the T7, BERR is wired to the MCU: the adapter leaves it as an input
(`bdm_init`), and `a5` really asserts a bus error on the target. The T5 has
no BERR on the header, so `a5`-`a7` do nothing there; a bus cycle stuck
waiting for DSACK is only ended by the CPU's internal bus monitor (bdmtool's
prep turns it on) or by `cs`.

Pin assignment lives in `src/bdm.h`. Keep the six BDM signals on the same port if you move them.
All ten header pins are wired so the board can serve other BDM flavours later.
The order was picked so the PCB routes to the header without crossings.

## Hardware

`kicad/` holds a KiCad 10 project hat with a shrouded 2x05 IDC box
header for the BDM cable. No other components: the target supplies the
pull-ups on RESET/BKPT/BERR and everything runs at V.

Board: 58 x 22.5 mm, two layers, 0.4 mm tracks. The header stands with its
pin rows vertical: with the USB connector on the left, pin 1 is the top-left
pin (marked with a triangle) and the shroud key faces the Nano. Signals run on
the back and wrap over the top of the header to its outer pin column, RESET and
VDD enter the inner column directly, DS and GND run on the front.
The Nano's USB end overhangs the left edge.

### v2 board

![ArduBDM v2](kicad_v2/ardubdm-bdm.png)

`kicad_v2/` is a saabdiag addon: the ATmega328P is on the board, no Nano and
no USB. It plugs into the saabdiag's 3.5 mm expansion jack with a straight
4 pole male-male cable and the saabdiag powers and drives it. JLC builds it
complete, the box header and the jack included. Not built or tested yet.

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

Flashing: J3 is an AVR ISP footprint left empty. Push a 2x3 pin header or a
pogo adapter into it, the programmer powers the board through pin 2. Fuses
for the 16 MHz crystal, no bootloader, BOD at 2.7 V:

```
make
avrdude -c usbasp -p m328p -U lfuse:w:0xFF:m -U hfuse:w:0xD9:m -U efuse:w:0xFD:m -U flash:w:.pio/build/ATmega328PB/firmware.hex:i
```

Regenerating (KiCad 10, Freerouting 2.4.1 in `$FREEROUTING` only to route again):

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

### v3 board

![ArduBDM v3](kicad_v3/ardubdm-usb.png)

`kicad_v3/` is v2's MCU and BDM front end with USB on the board instead of
the saabdiag jack: USB-C on the left edge, a CH343P USB-UART, a reset button
and LED's. 65.5 x 22.6 mm, two layers, every part from JLC except the ISP
header. Built and tested 2026-11-30: T7 read, write and verify, T5.5 read and
flash with verify. Rev C gives the through-hole pads thermal reliefs in the
GND pours: on rev A and B the USB-C shell legs sit in solid copper on both
layers, and the rev B batch came back with them badly soldered.

The CH343P is a class CDC device, so it needs no driver on Windows 10+, macOS
or Linux, and it has no latency timer, so short replies come back at once (an
FTDI holds them up to 16 ms). It runs its I/O on the same 5 V as the MCU.
DTR resets the MCU through C20 like a Nano. The DTR pulse has to last past the
AVR's 65 ms start-up delay: release it earlier and the board streams zeros
instead of booting (60 ms fails, 80 ms works). bdmtool 3.0.13 and older pulse
10 ms and can't connect to a v3. The cause is C20 kicking RESET to about
10 V when DTR is released (the 328P has no clamp diode on RESET): a diode
from RESET to +5V, cathode on +5V, fixes it for any pulse length. Bench-tested
with a 1N5817 standing in J3 pins 5 (RESET) and 2 (+5V). The board has it
as D5 (1N4148WS) since 2026-11-30 and says "rev B" or "rev C" on the back; boards from
the first order (just "ArduBDM v3") don't. On rev B boards DTR pulses of 0.1
to 100 ms all boot and `avrdude -c arduino` syncs every time. With
optiboot on it the firmware updates over USB (bdmtool's Firmware menu, `make flash`,
or avrdude `-c stk500v1 -F -b 115200`). Not `-c arduino` on a board without D5: since avrdude 7.1
it lets go of DTR 100 us after asserting it, which locks the board up. With D5 (or a 1N4148
from J3 pin 5 to pin 2, band on pin 2) `-c arduino` works and reads the signature. PB1 floats, so the
firmware runs at 1 Mbaud. DSR and CTS are tied low (always ready): they carry
ground from the chip's exposed pad out to the pour.

| LED | Lit when |
|-----|----------|
| USB (green) | the host has configured the CH343P (its ACT# pin) |
| RX, TX | the UART line is low, so they flicker with traffic. Straight on the lines, no firmware involved |
| BDM (red, next to the translators; labelled from rev B) | FREEZE is high: the target is halted in background mode |

S1 resets the MCU, not the ECU (`cR`/`cs` do that).

Bootloader, once, through J3 with an ISP programmer. Fuses for the 16 MHz
crystal, 512 byte boot section, BOD at 2.7 V. The hex is MiniCore's, PlatformIO
already has it:

```
avrdude -c usbasp -p m328p -U lfuse:w:0xFF:m -U hfuse:w:0xDE:m -U efuse:w:0xFD:m -U flash:w:$HOME/.platformio/packages/framework-arduino-avr-minicore/bootloaders/optiboot_flash/bootloaders/atmega328p/16000000L/optiboot_flash_atmega328p_UART0_115200_16000000L_B5.hex:i
```

After that the firmware goes in over USB like on a Nano.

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

USB strings: out of the box the CH343P says "USB Single Serial" and no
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

Regenerating:

```
python3 tools/gen_v3.py --fab               # stored routing, DRC, gerbers, BOM, CPL in kicad_v3/fab/
env REROUTE=1 python3 tools/gen_v3.py --fab # autoroute again
python3 tools/render3d.py kicad_v3          # kicad_v3/ardubdm-*.png
python3 tools/jlcrot.py kicad_v3/ardubdm.kicad_pcb tools/jlc_corrections_v3.json   # rerun --fab after
```

The USB corner (D+/D- crossover, VBUS bar on the bottom, CC and V3) is laid by
hand in `gen_v3.py`, Freerouting does the rest. Extended JLC parts: the
ATmega328P, SN74LVC1T45, box header, USB-C socket and CH343P.

### T8 pogo probe

The Trionic 8 has no BDM header, only bare pads, one set for the main CPU
and one for the MCP. Both are 2x5 at 1.27 mm pitch with the rows 4.1 mm apart.
Pins 3 and 5 (GND) are one big pad on the main CPU and joined by a thin bridge
on the MCP, which gives away pin 1. The main CPU runs its BDM at 3.3 V and the
MCP at 5 V, and v2/v3 follow header pin 9 on their own. Drawings of both pad
sets are on the [BDM Tool page](https://roffe.nu/bdmtool/).

`kicad_t8probe/` is the tip PCB of a pen-style probe that holds on those pads:
16 x 16 mm, ten P50-E2 pogo pins (0.68 mm barrel in 0.77 mm holes, 0.9 mm
cone head) in the pad grid and a 2x5 2.54 mm pin header on the back for the
standard BDM ribbon, pin for pin. The head is wider than the hole, so the pins
go in tail first from the front and get soldered there (jig below). Trim the
header's solder tails on the front so only the pogo heads reach the ECU.
Renders in `kicad_t8probe/t8probe-renders.png`. Not built or tested.

The pen body is `3d/t8probe-pen.sc` (SolidCraft, parametric), split lengthwise
into two halves: `t8probe-pen-a.stl` and `t8probe-pen-b.stl`, already laid on
the cut face for printing, no supports (both in `t8probe-pen.step`). 90 mm long,
a 21.4 x 19.9 mm head with rounded corners and an 18 x 10 mm rounded grip,
which is as slim as the 12.7 mm ribbon allows. The PCB sits in a pocket at the
tip on a 1.2 mm ledge that takes the push of the pogo pins, the IDC plug
(17.3 x 7 mm) sits in the cavity behind it and the ribbon runs out the back
through a 14.5 x 3.5 mm channel. A normal ready-made BDM cable drops in,
nothing to thread or crimp. Its ribbon has to leave the plug towards the pogo
pins, the other wall is only 0.4 mm away; if it leaves the other way, fold it
back over the top of the plug (that's what the strain relief clip is for).
Four 6 mm bits of 1.75 mm filament in the holes line the halves up, and two
zip ties between the ribs hold them together, one on the head and one at the
back end, away from your fingers. `3d/t8probe-assembly.png` has the opened
pen, the print layout, a cut through the assembled probe, the jig and the
steps; `3d/t8probe-assembly.sc` is that assembly.

Soldering jig: `3d/t8probe-jig.sc` (`.stl`, `.step`), a 22.3 mm block that holds
the probe PCB front up in a top pocket and a spare PCB from the same order in
a side slot below it. The pins drop in tail first through both boards and
stand on the floor, so they come out straight and with the heads 8 mm in
front of the board (set for 16.55 mm PA50-E2 pins: `pin_len` and `protr` in the
design). Solder them on the front, lift the board out, then fit the header.

```
python3 tools/gen_t8probe.py                  # schematic + board with the stored routing, DRC
env REROUTE=1 python3 tools/gen_t8probe.py    # autoroute again
python3 tools/gen_t8probe.py --fab            # gerbers, drill, BOM, CPL in kicad_t8probe/fab/
```

## Serial protocol

Serial: 1000000 baud 8N1 (`BAUD` in `src/main.cpp`). 

- Command: ASCII, terminated with CR (`0x0d`). LF is ignored.
- Reply: optional text line(s) ending in CRLF, then one flag byte:
  `0x0d` = OK, `0x07` = error.
- All numbers are hex, fixed width: `addr8` = 8 digits, `v2`/`v4`/`v8` = 2/4/8 digits, `n2` = 2 digits.
- Max command length 31 characters.
- When a `c`, `m`, `r` or `h` command fails (block transfers excepted) one `err`
  line precedes the `0x07` flag. FREEZE low: `err no target power, VDD x.xxV`
  (VDD below `VDD_MIN_MV`, 4.0 V), else `err target in reset` (RESET low), else
  `err not in BDM`. FREEZE high: the failing frame's response, named
  `err bus error` (`10001`), `err not ready` (`10000`, timed out) or
  `err illegal command` (`1FFFF`), otherwise `err last response xxxxx`.
  `h` commands: power and reset as above, then `err no SYNC answer` or
  `err not in BDM`.

### `a` adapter

| Command | Action | Reply |
|---------|--------|-------|
| `av` | firmware version | `0107` |
| `as` | pin status and transfer statistics | `VDD 4.98V, FREEZE x, RESET x, BKPT x, DSO x, GAP n, RETRIES n, DUMPUS n` |
| `ad` | clock one NOP frame, print its raw 17-bit response (diagnostics) | `xxxxx` |
| `a1` | drive BKPT low | |
| `a2` | drive BKPT high | |
| `a3` | drive RESET low | |
| `a4` | release RESET (hi-Z) | |
| `a5` | drive BERR low | |
| `a6` | drive BERR high | |
| `a7` | BERR as input | |

### `c` target control

| Command | Action |
|---------|--------|
| `cS` | stop: pull BKPT low, wait up to 10 ms for FREEZE |
| `cR` | reset and run: pulse RESET with BKPT released |
| `cs` | restart into BDM: pulse RESET with BKPT held low, wait up to 500 ms for FREEZE |
| `cb` | step: GO then immediately BKPT |
| `cr<addr8>` | run from address. `cr00000000` runs from current PC |
| `cw<addr8>[<ms4>]` | run from address and wait for the target to re-enter BDM (a `BGND` instruction), 2 s or `ms4` milliseconds, then print D0. FREEZE must hold for 200 us to count. Used to run code uploaded to target RAM | `v8` |

### `m` memory (target must be in BDM)

| Command | Action | Reply |
|---------|--------|-------|
| `mb<addr8>` | read byte | `v2` |
| `mw<addr8>` | read word | `v4` |
| `ml<addr8>` | read long | `v8` |
| `mz` | dump next byte (address auto-increments from last read) | `v2` |
| `mx` | dump next word | `v4` |
| `mc` | dump next long | `v8` |
| `mB<addr8><v2>` | write byte | |
| `mW<addr8><v4>` | write word | |
| `mL<addr8><v8>` | write long | |
| `mf<v2>` | fill next byte (address auto-increments from last write) | |
| `mF<v4>` | fill next word | |
| `mM<v8>` | fill next long | |
| `mS<addr8><len4>` + data | block write: after the CR send `len` raw bytes, one flag byte comes back at the end | |
| `mD<addr8><len4>` | block dump: exactly `len` raw bytes, then the flag byte | `len` bytes |

Block dump streams straight from BDM, any `len` up to `ffff` works. Block
write is limited to `len` <= 1024 (`0400`), the serial receive buffer size, because
at 1 Mbaud bytes arrive faster than BDM can write them; a larger block is
drained and refused with `0x07`. Accesses are long words where the address
allows, so 4-aligned start addresses are fastest. If BDM fails mid-transfer the
byte count is still honoured (dump pads with zeros, write drains the input) and
the final flag is `0x07`. A block write gives up with `0x07` if the host stops
sending for 1 s.

Word and long accesses must be even-aligned.

### `r` registers (target must be in BDM)

| Command | Action | Reply |
|---------|--------|-------|
| `rr<n2>` | read system register | `v8` |
| `rW<n2><v8>` | write system register | |
| `ra<n2>` | read D/A register | `v8` |
| `rA<n2><v8>` | write D/A register | |
| `rd` | display all registers | multi-line dump |

System register numbers:

| n | Register | n | Register |
|---|----------|---|----------|
| 00 | RPC (return PC) | 0a | VBR |
| 01 | PCC (current instruction PC) | 0b | SR |
| 08 | ATEMP | 0c | USP |
| 09 | FAR (fault address) | 0d | SSP |
|    | | 0e | SFC |
|    | | 0f | DFC |

D/A register numbers: `00`..`07` = D0..D7, `08`..`0f` = A0..A7.

### `h` HCS12 (MC9S12, single-wire BDM)

Bench-tested on a Saab SID (MC9S12DJ256B) 2026-12-04: reset into BDM, BDM and
CPU registers, block dumps (flash page `3f` byte-identical twice, matches a
known image), RAM writes and blocks, and an EEPROM word program and sector
erase through plain `h` writes. bdmtool reads and writes its flash and
EEPROM as ECU type "Saab SID (HCS12)", with bdmtoy's RAM drivers for the
writes (bench-verified 2026-12-05). Needs a cable from the 10-pin header to
the standard HCS12 6-pin BDM header:

| ArduBDM | HCS12 |
|---------|-------|
| 8 DSI | 1 BKGD |
| 3 or 5 GND | 2 GND |
| 7 RESET | 4 RESET |
| 9 VDD | 6 VDD |
| 4 BKPT bridged to 6 FREEZE in the plug | |

On v2/v3 boards U2's direction comes from FREEZE, so the bridge lets PD5 turn
U2 round: PD5 high drives BKGD from PD3, PD5 low listens. The BDM LED flickers
while it talks. On v1 boards and bare Nanos PD3 sits straight on pin 8 and the
same cable works. With BKPT released R1 pulls it high, and through the bridge
U2 would then hold BKGD low, so any target reset would start in special
single-chip mode. From firmware 0106, until a command other than `av` or `as`
has run, the main loop drives BKPT low whenever FREEZE reads high, which with
this plug happens within microseconds of the target powering up. A running
CPU32 has FREEZE low and is left alone, but FREEZE can blip high while one
powers up (a T8 MCP does), and then it starts halted; bdmtool resets into BDM
anyway. What's left is the bootloader's wait after a DTR reset, before the
firmware runs.

From firmware 0107, after a CPU32 session (any command other than `av`, `as`
and `h`) the adapter releases every line when the target pulls RESET low by
itself (power off, a quick replug, a brown-out) or target VDD drops under 1 V
(the cable moved to another ECU), so the ECU comes back running instead of
starting halted on the BKPT the session left low. Only a falling RESET counts,
so `a1` `a3` `a4` still resets into BDM. After an `h` session BKPT stays low.

Addresses and data are 16 bit: `addr4`, `v2`/`v4`, `n1` = 1 digit.

| Command | Action | Reply |
|---------|--------|-------|
| `hy` | SYNC: time the target's 128-cycle answer. BDM clock = 16 MHz * 128 / n, 188 kHz to 11.6 MHz | `n4` |
| `hf<n4>` | set the timing for a SYNC length of `n` without asking, and use it whenever SYNC gets no answer. SID: `hf03D1` (2.097 MHz) | |
| `hs` | reset with BKGD held low (special single-chip mode, halted in BDM), SYNC, check BDMACT | `n4` |
| `hR` | reset and run, BKGD released | |
| `hS` | stop: set ENBDM, BACKGROUND, wait up to 10 ms for BDMACT | |
| `hg` | GO | |
| `ht` | TRACE1, one instruction | |
| `hb<addr4>` | read byte | `v2` |
| `hw<addr4>` | read word | `v4` |
| `hx<addr4>` | read BDM register byte (BDMSTS = `ff01`) | `v2` |
| `hB<addr4><v2>` | write byte | |
| `hW<addr4><v4>` | write word | |
| `hX<addr4><v2>` | write BDM register byte | |
| `ha<n1>` | read CPU register: 2 NEXT, 3 PC, 4 D, 5 X, 6 Y, 7 SP (target halted) | `v4` |
| `hA<n1><v4>` | write CPU register (target halted) | |
| `hD<addr4><len4>` | block dump: exactly `len` raw bytes, then the flag byte | `len` bytes |
| `hL<addr4><len4>` + data | block write, `len` <= 1024, like `mS` | |

`hs` and `hR` wait up to 1.5 s for RESET to rise: the NG9-3 SRS 12771237 holds
it low about 0.8 s after a reset pulse, and then resets a halted CPU again
within ~50 ms (a watchdog on the board).

Memory commands are hardware commands and work while the target runs. Any `h`
command syncs first if there is no SYNC yet, falling back to the `hf` timing;
reset clears it. The SID's MC9S12DJ256B answers neither SYNC nor the ACK
handshake (an older BDM than the family datasheet's V4), so it needs `hf03D1`
first: 4.194 MHz crystal, BDM clock 2.097 MHz out of reset. `hy` then says
`err no SYNC answer, BKGD stayed high`. On that chip a byte write to ECLKDIV (`0110`) is
ignored, write it as a word (`hW01101800`). Run `hy` again
after changing the BDM clock (CLKSW set and the PLL changed). Block transfers
on a halted target go through X with READ_NEXT/WRITE_NEXT, so X is clobbered;
on a running target, and always for `ff00`-`ffff` (firmware commands see the
BDM ROM there), they take a hardware word access each. Paged flash goes
through the `8000`-`bfff` window with PPAGE (`0030`).

## Status

Bench-verified on a Trionic 7 (2026-09-13): reset into BDM, NOP response
`0FFFF`, full register display, and a full 512 KB block dump (`mD`) that is
byte-identical to a CombiAdapter read of the same ECU. Full 512 KB dump takes
7 s (pipelined DUMP, assembly bit loop, 1 Mbaud; 2 Mbaud tried, the USB bridge
loses data). Chip erase, block write (`mS`) and the RAM flash driver (`cw` +
`driver/am29prog.s`) verified: a full erase, write and verify of the 512 KB
image takes 25 s with bdmtool, 33 s with a verify dump (the word-by-word
path took 5 minutes). 

On a Trionic 5.5 with two AMD 28F010 chips (2026-09-13):
read, chip ID, and the 28F010 RAM driver (`driver/am28prog.s`) verified: erase,
write and verify of the 256 KB image takes 33 s with bdmtool, with the ECU fed
15V. Not yet verified: the PCB.

On a Trionic 8 main CPU (MC68377, BDM at 3.3 V) with its flash chip removed,
v3 board, firmware 0106 (2026-12-13): reset into BDM, NOP `0FFFF`, register
display with the reset values, and 6 KB of random data written into the DPTRAM
(DPTBAR `00FFF684` = `1000`, RAM at 0x100000) in 1 KB `mS` blocks and dumped
back identical. T8 flash read and write not tested yet.

On the same ECU's MCP (MC68F375, BDM at 5 V): reset into BDM, SFC/DFC set to 5,
clock and CMFI mapped with the first half of bdmtool's T8 MCP prep (SYNCR
`D080`, CMFIMCR `C800`, base 0, CMFIMCR `4800`), and the 256 KB flash dumped
twice with identical results, 3.7 s per read. bdmtool's "Trionic 8 MCP" read
(flash plus shadow row, 0x40100 bytes) gave the same flash in 3.8 s. Writing that
read back with bdmtool (`driver/cmfi`: erase all eight sectors, program array and
shadow row) took 23 s, the verify passed, and the MCP ran from it after a reset.

## Printed manual

A two-sided A6 sheet for the box: getting started, the LED's, the header
pinout, Trionic 8 pads and a few fixes. `manual/manual.html` is the text and
layout; `make manual` (`SIZE=a5` for A5) prints it with headless Chrome to
`manual/build/ardubdm-manual-a6.pdf`, trim size plus 2 mm bleed on every
side, with `page-1.png` and `page-2.png` previews. The build fails if the text
runs past two pages. The board picture is cropped from `kicad_v3/ardubdm-top.png`
and the QR code points at roffe.nu/bdmtool. The sheet sells the board as the
BDM Tool adapter; only BDM Tool's own menus still say ArduBDM.

## Quick start

`tools/bdmcmd.py` (pyserial) sends commands from the shell or a prompt and
decodes the replies, including hex dumps for `mD` and files for `mS`:

```
tools/bdmcmd.py -p /dev/ttyUSB5 cs rd ml00040000
tools/bdmcmd.py -p /dev/ttyUSB5            # interactive
```


```
cs            -> 0x0d   (target reset into BDM, FREEZE high)
rd            -> register display
ml00000000    -> first long of the vector table
cr00000000    -> resume
```

`tools/t7ramtest.py` tests the SRAM of a T7 that has the 256 KB mod (two
628128 in place of the 32K x 8 chips). It opens the SRAM chip selects to
256 KB, checks every data and address line per chip and reads back all 256 KB
twice, in about 30 s. A bad joint is reported by chip, line and pin number. The
RAM contents are lost, the flash is not touched. Bench-run 2026-12-23 on a
modded T7: found nine open pins on one chip, passes after resoldering.
`tools/test_t7ramtest.py` runs it against a simulated ECU.

`--stress N` adds N loops, about 30 s each, where the ECU's CPU works the RAM
itself at full bus speed (`driver/t7ram.s`, run from the on-chip RAM): a march
test with five patterns, random longs, byte writes and a 5 s retention pause. It
plants two errors first and stops if it doesn't find them. The simulated ECU
doesn't cover this part.

The T7's SRAM is off after a reset into BDM: besides the chip selects it needs
the ADC module on (`mW00FFF7000000`) and PORTADA bit 12 high (`mW00FFF7061000`).

## Throughput

At 1 Mbaud the link moves 4 bytes in 40 us and BDM needs about 44 us per long
word, so both are near saturation: 512 KB in 7 s.

Block dump pipelines DUMP commands: two 17-bit frames per long word, the next
command shifts in while the previous data shifts out. A frame's answer is fixed
when the frame starts, so fetching before the target has finished its read
costs a whole extra "not ready" frame. The firmware learns the needed pause:
`GAP` in `as` is the current pause in us, `RETRIES` the "not ready" frames
since the last `as`. A settled GAP with RETRIES near zero is the fast state.
Block dump bytes go straight to the UART register, bypassing the Serial buffer
and its interrupt, two bytes after each frame so the UART is never waited on.
`DUMPUS` in `as` is the firmware time in us spent inside block dumps since the
last `as`; compare it with the wall clock to see what the host and USB add.
Block write is not pipelined: a pipelined version (FILL command frame carrying
the previous write's status) corrupted data on the bench, so it uses the plain
write-then-poll sequence Just4Trionic uploads its bootloaders with.

Use large `mD` requests: every request costs a USB round trip, so `len` of
`8000` (32 KB) or more per request keeps that overhead negligible. Drop `BAUD` to 115200 if
a host tool needs it; block write then keeps up without the buffer limit
mattering.

## Flash programming

Programming flash word by word over BDM costs four writes per word and a
serial command for each, minutes for a 512 KB image. `driver/am29prog.s` is a
100-byte CPU32 routine that does it from RAM at bus speed. It runs from the
MCU's internal standby RAM (68332: 2 KB mapped at 0x100000 by writing 0x1000
to RAMBAR at 0xFFFB04), not from the ECU's external SRAM, because after a
reset into BDM the ECU's own chip-select setup never ran and that SRAM reads
back nothing. The flow:
the host uploads it once with `mS`, then per block writes a parameter block
plus up to 1004 bytes of data (one `mS`), and runs it with `cw`. The driver
programs each word with the AMD 29Fxxx unlock sequence, polls until the word
reads back, services the SIM software watchdog, skips 0xFFFF words, and ends
with `BGND` so the adapter regains control. It writes its result into the
parameter block (result word 0 = success, 1 = failed with the address in the
first long) and the host reads that back with `mD`; D0 carries the same.
Parameter layout is documented at the top of the source;
the host must set SR to 0x2700 (`rW0B00002700`) before the first run so ECU
interrupts stay masked.

`driver/am28prog.s` does the same for the 28F010 chips of the Trionic 5,
which have no program or erase engine of their own: every 10 us program pulse,
10 ms erase pulse and verify read is done by the driver, after bdmtoy's
`flash_og.s` and Just4Trionic's `flash_am28`. It has three modes selected in
the parameter block: program (up to 25 pulses per word, a byte lane that
already verified gets no more pulses, chip returned to read mode after each
word), erase pulses over a range that the host has first programmed to
0x0000 with the program mode (Intel requires the array zeroed before erase;
doing that pass from the host gives it progress), and a timing test of
100 x 10 ms that the host runs first to check the delay calibration. The
delay loop counts are parameters; bdmtool times the test mode and scales
them so the pulses are really 10 us / 10 ms (on the bench T5.5 the nominal
counts ran 1.67x slow). Bench-verified on a T5.5.

`driver/cmfi/` is the CMFI driver for the MC68F375's on-chip flash (the
Trionic 8 MCP), vendored unchanged from bdmtoy -- C, not assembly, and the
only driver here that is not ours. That array has no command interface of its
own, so the driver times every program and erase pulse itself; its built-in
parameter tables are CMFI v5.1 at 24 MHz, which is what the MCP runs at after
bdmtool's setup, so the blob is uploaded as-is and never patched. It runs from
the MCP's DPTRAM at 0x100000 (mapped by DPTBAR/DPTMCR) with its buffer at
0x100800, and needs no firmware commands of its own: the host uploads it with
`mS`, sets its arguments with `rA` and runs it with `cw`, like the other two.
It takes its command in D0 (4 = init, 1 = write, 2 = sector erase,
3 = bulk erase) and answers in D0 (1 = ok). Writes are 64-byte aligned, and
the 256-byte shadow row is addressed as offset 0x40000. See `driver/cmfi/README`.
Not yet bench-verified.

Six HCS12 helpers sit next to them: `driver/hcs12sum.s` checksums the SID's
flash per KiB before a write, `driver/srskick.s` is the 47-byte RAM stub the
Saab SRS 12771237 needs running instead of sitting halted (its board resets
the CPU unless PP5 carries a 1 MHz clock and PT4 gets 20 us low pulses), and
`driver/srs95320.s` reads that board's 95320 SPI EEPROM into RAM while doing
the same, with the PT4 pulses paced by the timer every 1000 us, and
`driver/srs95320w.s` writes an image from RAM to it the same way.
`driver/srsflash.s` does the SRS's flash: it stays running with the watchdog
fed and takes commands over BDM, checksums like `hcs12sum.s` or erase and
program one KiB from RAM.
`driver/hcs12kib.s` is the flash driver for the Saab SIU 12767386 (MC9S12DG128),
run halted like bdmtoy's but a KiB at a time: it erases both 512-byte halves
before programming, so it doesn't matter whether the part's sectors are 512 or
1024 bytes.
`build.sh` stops on a branch the assembler had to turn into a jsr: these are
copied out with objcopy without linking, so that jsr would point at 0000.

Build them all with `driver/build.sh` (m68k-elf binutils, plus m68k-elf-gcc
for the CMFI driver and the m68hc1x binutils for the HCS12 ones); bdmtool
embeds the resulting `.bin` files.

## Tuning

`BDM_DELAY_CYCLES` in `src/bdm.cpp` pads each DSCLK half period, 0 by default
for roughly 900 kHz DSCLK (18 cycles per bit, assembly loop). The CPU32 allows
up to target clock / 2. Set it to 16 (1 us, known good on a Trionic 7) if a
target misreads.

## Troubleshooting

Raw 17-bit responses (`ad`, or the `err` line of a failed command): bit 16 is the
status bit. `0FFFF` = command complete, `10000` = not ready, `10001` = bus
error (bad address or no memory there), `1FFFF` = illegal command. Anything
else with bit 16 clear is data.

- `cs` fails: FREEZE never went high. Check RESET actually pulses (`as` while
  holding `a3`), and that BKPT is low across the reset rising edge.
- `rd` prints ` D0-7` then `0x07`: the first register read failed. `as` shows
  whether FREEZE is still high; `ad` shows what the target answers to a NOP.
- Firmware before 0102 answered every single read (`mb/mw/ml`, `ra`, `rr`,
  `cw`) with the value of the *previous* read: a C argument-evaluation-order
  bug in the reply printer, not the target. Update if `ml` of a known address
  answers with the last thing you read.
- Firmware before 0103 printed `err last response` after the resync had
  overwritten it, so it showed a resync NOP's answer, never the failing frame.
- `err no target power` on an ECU whose header has no VDD pin: A0 floats, so
  ignore it there and go by `as`.
- A write to an address with no chip select (for example the 29F unlock
  address 0xAAAA on a T5.5 prepped for 28F010 chips, whose CS1/CS2 start at
  0x40000) never gets DSACK; with the bus monitor off the CPU hangs in that
  cycle and every BDM reply turns to garbage until `cs`.
- 28F010 chips ignore commands, including the ID read, unless Vpp is on
  (bdmtool's T5 prep switches it via PORTQS bit 6).
- A Trionic 5 must be fed 14-15 V on the bench when flashing: it makes the
  12 V programming voltage from its supply, and at 12 V in, erase crawls and
  erase-verify (`A0` command, margin read) returns junk instead of 0xFF. Seen
  on a T5.5: at 12 V supply the first word never verified in 1000 pulses, at
  15 V it verified after 36.
- `ad` answers `1FFFE` or `07FFF` (`0FFFF` shifted a bit): frame alignment is
  off by one clock. The target clocks on every rising edge of BKPT/DSCLK, so
  never drive BKPT high between entering BDM and the first frame (`a2` does
  exactly that; use it only deliberately).

## Not implemented

- Trionic flash dump / erase / program groups (`f`, `T`). Need the T5/T7/T8 bootloader blobs.
- VDD (measured against the Nano's 5 V rail, `VREF_MV` in `src/main.cpp`
  calibrates it) only explains a failed command; commands do not check it first.
- DS is wired to D8 but not used.
- HCS12: the ACK handshake (fixed delays are used), and finding the speed of
  a target without SYNC by itself (give it with `hf`).
