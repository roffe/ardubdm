# ardubdm

CPU32 (MC68332/MC68376, Trionic 5/7/8 ECUs etc.) background debug mode adapter
on an ATmega328PB. Bit-banged BDM, driven over the serial port with the same
ASCII protocol as Just4Trionic / johnc's USB BDM v2.0, so existing host tools
that speak that protocol should work.

Build and flash with PlatformIO (`pio run -t upload`). Serial: 1000000 baud 8N1
(`BAUD` in `src/main.cpp`; the 16 MHz AVR hits 1 Mbaud exactly and CH340/FT232
Nanos support it).

## Wiring

10-pin CPU32 BDM header to Arduino pin. All signals sit on PORTD so one
register write clocks a bit. Target is 5 V CPU32, no level shifting needed.

| BDM pin | Signal      | Arduino | AVR | Direction                                  |
|---------|-------------|---------|-----|--------------------------------------------|
| 1       | DS          | D8      | PB0 | in, unused by CPU32 BDM, wired for other targets |
| 2       | BERR        | D6      | PD6 | out low / out high / input (`a5`/`a6`/`a7`) |
| 3       | GND         | GND     |     |                                            |
| 4       | BKPT/DSCLK  | D5      | PD5 | out, serial clock while in BDM             |
| 5       | GND         | GND     |     |                                            |
| 6       | FREEZE      | D4      | PD4 | in, high = target is in BDM                |
| 7       | RESET       | D7      | PD7 | out low or released, never driven high     |
| 8       | IFETCH/DSI  | D3      | PD3 | out, data to target (only driven while clocking) |
| 9       | VDD         | A0      | PC0 | in, target power sense (`as`), not tied to Nano 5V |
| 10      | IPIPE/DSO   | D2      | PD2 | in, data from target                       |

BDM header (top view, pin 1 marked on the ECU board):

```
 1 DS      2 BERR
 3 GND     4 BKPT/DSCLK
 5 GND     6 FREEZE
 7 RESET   8 DSI
 9 VDD    10 DSO
```

Pin assignment lives in `src/bdm.h`. Keep the six BDM signals on the same port if you move them.
All ten header pins are wired so the board can serve other BDM flavours later.
The order was picked so the PCB routes to the header without crossings.

## Hardware

`kicad/` holds a KiCad 10 project derived from the Nano ISP hat: an Arduino
Nano (ATmega328PB Nano-compatible board) hat with a shrouded 2x05 IDC box
header for the BDM cable. No other components: the target supplies the
pull-ups on RESET/BKPT/BERR and everything runs at 5 V.

- `ardubdm.kicad_sch`, `ardubdm.kicad_pcb`, `ardubdm.kicad_pro`
- `schematic.pdf`, `ardubdm_top.png`, `ardubdm_bottom.png` for a quick look

Board: 58 x 22.5 mm, two layers, 0.4 mm tracks. The header stands with its
pin rows vertical: with the USB connector on the left, pin 1 is the top-left
pin (marked with a triangle) and the shroud key faces the Nano. Signals run on
the back and wrap over the top of the header to its outer pin column, RESET and
VDD enter the inner column directly, DS and GND run on the front.
The Nano's USB end overhangs the left edge, same as the ISP hat, which is why
DRC reports six "silkscreen clipped by board edge" warnings. ERC and the
schematic parity check are clean.

## Serial protocol

- Command: ASCII, terminated with CR (`0x0d`). LF is ignored.
- Reply: optional text line(s) ending in CRLF, then one flag byte:
  `0x0d` = OK, `0x07` = error.
- All numbers are hex, fixed width: `addr8` = 8 digits, `v2`/`v4`/`v8` = 2/4/8 digits, `n2` = 2 digits.
- Max command length 31 characters.
- When a `c`, `m` or `r` command fails (block transfers excepted) a line
  `err not in BDM` or `err last response xxxxx` precedes the `0x07` flag.

### `a` adapter

| Command | Action | Reply |
|---------|--------|-------|
| `av` | firmware version | `0100` |
| `as` | pin status and dump statistics | `VDD x, FREEZE x, RESET x, BKPT x, DSO x, GAP n, RETRIES n, DUMPUS n` |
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

## Status

Bench-verified on a Trionic 7 (2026-09-13): reset into BDM, NOP response
`0FFFF`, full register display, and a full 512 KB block dump (`mD`) that is
byte-identical to a CombiAdapter read of the same ECU. Full 512 KB dump takes
7 s (pipelined DUMP, assembly bit loop, 1 Mbaud). Block write (`mS`) and the
PCB are not yet verified.

## Quick start

```
cs            -> 0x0d   (target reset into BDM, FREEZE high)
rd            -> register display
ml00000000    -> first long of the vector table
cr00000000    -> resume
```

## Throughput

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
Block write is not pipelined yet.

Use large `mD` requests: every request costs a USB round trip, so `len` of
`8000` (32 KB) or more per request keeps that overhead negligible. Drop `BAUD` to 115200 if
a host tool needs it; block write then keeps up without the buffer limit
mattering.

## Tuning

`BDM_DELAY_CYCLES` in `src/bdm.cpp` pads each DSCLK half period, 0 by default
for roughly 900 kHz DSCLK (18 cycles per bit, assembly loop). The CPU32 allows
up to target clock / 2. Set it to 16 (1 us, known good on a Trionic 7) if a
target misreads.

## Troubleshooting

Raw 17-bit responses (`ad`, or the `err last response` line): bit 16 is the
status bit. `0FFFF` = command complete, `10000` = not ready, `10001` = bus
error (bad address or no memory there), `1FFFF` = illegal command. Anything
else with bit 16 clear is data.

- `cs` fails: FREEZE never went high. Check RESET actually pulses (`as` while
  holding `a3`), and that BKPT is low across the reset rising edge.
- `rd` prints ` D0-7` then `0x07`: the first register read failed. `as` shows
  whether FREEZE is still high; `ad` shows what the target answers to a NOP.
- `ad` answers `1FFFE` or `07FFF` (`0FFFF` shifted a bit): frame alignment is
  off by one clock. The target clocks on every rising edge of BKPT/DSCLK, so
  never drive BKPT high between entering BDM and the first frame (`a2` does
  exactly that; use it only deliberately).

## Not implemented

- Trionic flash dump / erase / program groups (`f`, `T`). Need the T5/T7/T8 bootloader blobs.
- VDD is only reported by `as`; commands do not refuse to run without target power.
- DS is wired to D8 but not used.
