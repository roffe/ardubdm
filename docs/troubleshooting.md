# Troubleshooting

Raw 17-bit responses (`ad`, or the `err` line of a failed command) are explained in
[protocol.md](protocol.md#raw-responses).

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
