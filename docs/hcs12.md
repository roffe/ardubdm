# HCS12 (MC9S12, single-wire BDM)

The `h` commands of the [serial protocol](protocol.md), and the cable they
need.

## Cable

A cable from the 10-pin header to the standard HCS12 6-pin BDM header:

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
same cable works.

## Commands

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

## Good to know

Memory commands are hardware commands and work while the target runs. Any `h`
command syncs first if there is no SYNC yet, falling back to the `hf` timing;
reset clears it. The SID's MC9S12DJ256B answers neither SYNC nor the ACK
handshake (an older BDM than the family datasheet's V4), so it needs `hf03D1`
first: 4.194 MHz crystal, BDM clock 2.097 MHz out of reset. `hy` then says `err
no SYNC answer, BKGD stayed high`. On that chip a byte write to ECLKDIV
(`0110`) is ignored, write it as a word (`hW01101800`). Run `hy` again after
changing the BDM clock (CLKSW set and the PLL changed). Block transfers on a
halted target go through X with READ_NEXT/WRITE_NEXT, so X is clobbered; on a
running target, and always for `ff00`-`ffff` (firmware commands see the BDM ROM
there), they take a hardware word access each. Paged flash goes through the
`8000`-`bfff` window with PPAGE (`0030`).

### BKPT after power-up

With BKPT released R1 pulls it high, and through the bridge U2 would then hold
BKGD low, so any target reset would start in special single-chip mode. From
firmware 0106, until a command other than `av` or `as` has run, the main loop
drives BKPT low whenever FREEZE reads high, which with this plug happens within
microseconds of the target powering up. A running CPU32 has FREEZE low and is
left alone, but FREEZE can blip high while one powers up (a T8 MCP does), and
then it starts halted; bdmtool resets into BDM anyway. What's left is the
bootloader's wait after a DTR reset, before the firmware runs.

## Tested

Bench-tested on a Saab SID (MC9S12DJ256B) 2026-12-04: reset into BDM, BDM and
CPU registers, block dumps (flash page `3f` byte-identical twice, matches a
known image), RAM writes and blocks, and an EEPROM word program and sector
erase through plain `h` writes. bdmtool reads and writes its flash and EEPROM
as ECU type "Saab SID (HCS12)", with bdmtoy's RAM drivers for the writes
(bench-verified 2026-12-05).
