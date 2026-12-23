# Serial protocol

For the HCS12 commands (`h`) see [hcs12.md](hcs12.md).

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

## `a` adapter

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

BERR is an input until one of these is used. On the T7 it's wired to the MCU, so
`a5` really asserts a bus error on the target. The T5 has no BERR on the header
and v2/v3 boards don't connect it, so there `a5`-`a7` do nothing. A bus cycle
stuck waiting for DSACK is then only ended by the CPU's internal bus monitor
(bdmtool's prep turns it on) or by `cs`.

## `c` target control

| Command | Action |
|---------|--------|
| `cS` | stop: pull BKPT low, wait up to 10 ms for FREEZE |
| `cR` | reset and run: pulse RESET with BKPT released |
| `cs` | restart into BDM: pulse RESET with BKPT held low, wait up to 500 ms for FREEZE |
| `cb` | step: GO then immediately BKPT |
| `cr<addr8>` | run from address. `cr00000000` runs from current PC |
| `cw<addr8>[<ms4>]` | run from address and wait for the target to re-enter BDM (a `BGND` instruction), 2 s or `ms4` milliseconds, then print D0. FREEZE must hold for 200 us to count. Used to run code uploaded to target RAM | `v8` |

## `m` memory (target must be in BDM)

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

## `r` registers (target must be in BDM)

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

## Raw responses

What `ad` and the `err` line of a failed command show, 17 bits. Bit 16 is the
status bit. `0FFFF` = command complete, `10000` = not ready, `10001` = bus
error (bad address or no memory there), `1FFFF` = illegal command. Anything
else with bit 16 clear is data.

## When the target loses power

From firmware 0107, after a CPU32 session (any command other than `av`, `as`
and `h`) the adapter releases every line when the target pulls RESET low by
itself (power off, a quick replug, a brown-out) or target VDD drops under 1 V
(the cable moved to another ECU), so the ECU comes back running instead of
starting halted on the BKPT the session left low. Only a falling RESET counts,
so `a1` `a3` `a4` still resets into BDM. After an `h` session BKPT stays low.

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

## Tuning

`BDM_DELAY_CYCLES` in `src/bdm.cpp` pads each DSCLK half period, 0 by default
for roughly 900 kHz DSCLK (18 cycles per bit, assembly loop). The CPU32 allows
up to target clock / 2. Set it to 16 (1 us, known good on a Trionic 7) if a
target misreads.
