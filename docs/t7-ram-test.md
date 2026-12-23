# T7 RAM test

```
python3 tools/t7ramtest.py -h
```

`tools/t7ramtest.py` tests the SRAM of a T7 that has the 256 KB mod (two
628128 in place of the 32K x 8 chips). It opens the SRAM chip selects to
256 KB, checks every data and address line per chip and reads back all 256 KB
twice, in about 30 s. A bad joint is reported by chip, line and pin number. The
RAM contents are lost, the flash is not touched. Bench-run 2026-12-23 on a
modded T7: found nine open pins on one chip, passes after resoldering.
`tools/test_t7ramtest.py` runs it against a simulated ECU.

## Stress test

`--stress N` adds N loops, about 30 s each, where the ECU's CPU works the RAM
itself at full bus speed (`driver/t7ram.s`, run from the on-chip RAM): a march
test with five patterns, random longs, byte writes and a 5 s retention pause. It
plants two errors first and stops if it doesn't find them. The simulated ECU
doesn't cover this part.

## Doing it by hand

The T7's SRAM is off after a reset into BDM: besides the chip selects it needs
the ADC module on (`mW00FFF7000000`) and PORTADA bit 12 high (`mW00FFF7061000`).
