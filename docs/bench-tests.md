# Bench tests

What has been run on real hardware, and how it went.

## Trionic 7

Bench-verified on a Trionic 7 (2026-09-13): reset into BDM, NOP response
`0FFFF`, full register display, and a full 512 KB block dump (`mD`) that is
byte-identical to a CombiAdapter read of the same ECU. Full 512 KB dump takes
7 s (pipelined DUMP, assembly bit loop, 1 Mbaud; 2 Mbaud tried, the USB bridge
loses data). Chip erase, block write (`mS`) and the RAM flash driver (`cw` +
`driver/am29prog.s`) verified: a full erase, write and verify of the 512 KB
image takes 25 s with bdmtool, 33 s with a verify dump (the word-by-word
path took 5 minutes). 

## Trionic 5.5

On a Trionic 5.5 with two AMD 28F010 chips (2026-09-13):
read, chip ID, and the 28F010 RAM driver (`driver/am28prog.s`) verified: erase,
write and verify of the 256 KB image takes 33 s with bdmtool, with the ECU fed
15 V.

## Trionic 8 main CPU

On a Trionic 8 main CPU (MC68377, BDM at 3.3 V) with its flash chip removed,
v3 board, firmware 0106 (2026-12-13): reset into BDM, NOP `0FFFF`, register
display with the reset values, and 6 KB of random data written into the DPTRAM
(DPTBAR `00FFF684` = `1000`, RAM at 0x100000) in 1 KB `mS` blocks and dumped
back identical.

On a complete Trionic 8 (2026-12-29), through the [pogo probe](t8-probe.md): the
1 MB flash read five times with four different probes, all five byte-identical
and both checksum layers valid. Reading and writing the flash is also tested with
a cable soldered to the pads.

## Trionic 8 MCP

On the MCP (MC68F375, BDM at 5 V) of the ECU with its flash chip removed
(2026-12-13): reset into BDM, SFC/DFC set to 5,
clock and CMFI mapped with the first half of bdmtool's T8 MCP prep (SYNCR
`D080`, CMFIMCR `C800`, base 0, CMFIMCR `4800`), and the 256 KB flash dumped
twice with identical results, 3.7 s per read. bdmtool's "Trionic 8 MCP" read
(flash plus shadow row, 0x40100 bytes) gave the same flash in 3.8 s. Writing that
read back with bdmtool (`driver/cmfi`: erase all eight sectors, program array and
shadow row) took 23 s, the verify passed, and the MCP ran from it after a reset.

Read through the [pogo probe](t8-probe.md) as well (2026-12-30): flash and shadow
row match other MCP's with the same software, apart from the 16-byte key that
differs between ECU's. Also tested with a cable soldered to the pads.

## HCS12

See [hcs12.md](hcs12.md#tested).
