# Flash drivers

Programming flash word by word over BDM costs four writes per word and a serial
command for each, minutes for a 512 KB image. The drivers in `driver/` do it
from the target's own RAM at bus speed.

Build them all with `driver/build.sh` (m68k-elf binutils, plus m68k-elf-gcc for
the CMFI driver and the m68hc1x binutils for the HCS12 ones); bdmtool embeds
the resulting `.bin` files.

## `am29prog.s`: AMD 29Fxxx (T7)

A 100-byte CPU32 routine. It runs from the MCU's internal standby RAM (68332: 2
KB mapped at 0x100000 by writing 0x1000 to RAMBAR at 0xFFFB04), not from the
ECU's external SRAM, because after a reset into BDM the ECU's own chip-select
setup never ran and that SRAM reads back nothing.

1. The host sets SR to 0x2700 (`rW0B00002700`) so ECU interrupts stay masked.
2. It uploads the driver once with `mS`.
3. Per block it writes a parameter block plus up to 1004 bytes of data (one `mS`) and runs it with `cw`.
4. It reads the result back from the parameter block with `mD`.

The driver programs each word with the AMD 29Fxxx unlock sequence, polls until
the word reads back, services the SIM software watchdog, skips 0xFFFF words,
and ends with `BGND` so the adapter regains control. It writes its result into
the parameter block (result word 0 = success, 1 = failed with the address in
the first long); D0 carries the same. The parameter layout is documented at the
top of the source.

## `am28prog.s`: 28F010 (T5)

`driver/am28prog.s` does the same for the 28F010 chips of the Trionic 5, which
have no program or erase engine of their own: every 10 us program pulse, 10 ms
erase pulse and verify read is done by the driver, after bdmtoy's `flash_og.s`
and Just4Trionic's `flash_am28`. It has three modes selected in the parameter
block: program (up to 25 pulses per word, a byte lane that already verified
gets no more pulses, chip returned to read mode after each word), erase pulses
over a range that the host has first programmed to 0x0000 with the program mode
(Intel requires the array zeroed before erase; doing that pass from the host
gives it progress), and a timing test of 100 x 10 ms that the host runs first
to check the delay calibration. The delay loop counts are parameters; bdmtool
times the test mode and scales them so the pulses are really 10 us / 10 ms (on
the bench T5.5 the nominal counts ran 1.67x slow). Bench-verified on a T5.5.

## `cmfi/`: MC68F375 on-chip flash (T8 MCP)

`driver/cmfi/` is the CMFI driver for the MC68F375's on-chip flash (the Trionic
8 MCP), vendored unchanged from bdmtoy -- C, not assembly, and the only driver
here that is not ours. That array has no command interface of its own, so the
driver times every program and erase pulse itself; its built-in parameter
tables are CMFI v5.1 at 24 MHz, which is what the MCP runs at after bdmtool's
setup, so the blob is uploaded as-is and never patched. It runs from the MCP's
DPTRAM at 0x100000 (mapped by DPTBAR/DPTMCR) with its buffer at 0x100800, and
needs no firmware commands of its own: the host uploads it with `mS`, sets its
arguments with `rA` and runs it with `cw`, like the other two. It takes its
command in D0 (4 = init, 1 = write, 2 = sector erase, 3 = bulk erase) and
answers in D0 (1 = ok). Writes are 64-byte aligned, and the 256-byte shadow row
is addressed as offset 0x40000. See `driver/cmfi/README`. Bench-verified, see
[bench-tests.md](bench-tests.md).

## HCS12

Six HCS12 helpers sit next to them: `driver/hcs12sum.s` checksums the SID's
flash per KiB before a write, `driver/srskick.s` is the 47-byte RAM stub the
Saab SRS 12771237 needs running instead of sitting halted (its board resets the
CPU unless PP5 carries a 1 MHz clock and PT4 gets 20 us low pulses), and
`driver/srs95320.s` reads that board's 95320 SPI EEPROM into RAM while doing
the same, with the PT4 pulses paced by the timer every 1000 us, and
`driver/srs95320w.s` writes an image from RAM to it the same way.
`driver/srsflash.s` does the SRS's flash: it stays running with the watchdog
fed and takes commands over BDM, checksums like `hcs12sum.s` or erase and
program one KiB from RAM. `driver/hcs12kib.s` is the flash driver for the Saab
SIU 12767386 (MC9S12DG128), run halted like bdmtoy's but a KiB at a time: it
erases both 512-byte halves before programming, so it doesn't matter whether
the part's sectors are 512 or 1024 bytes. `build.sh` stops on a branch the
assembler had to turn into a jsr: these are copied out with objcopy without
linking, so that jsr would point at 0000.
