#!/bin/sh
# Assemble the CPU32 flash driver. Needs m68k-elf binutils.
set -e
cd "$(dirname "$0")"
for f in am29prog am28prog t7ram; do
m68k-elf-as -m68332 -o $f.o $f.s
m68k-elf-objcopy -O binary $f.o $f.bin
m68k-elf-objdump -d -m68332 $f.o
rm $f.o
done
# CMFI driver (MC68F375 on-chip flash, Trionic 8 MCP). C, so it needs
# m68k-elf-gcc as well; see cmfi/README for where it came from.
(
cd cmfi
m68k-elf-as -mcpu32 --register-prefix-optional entry.s -o entry.o
m68k-elf-gcc -mcpu32 -std=gnu99 -Werror -Wall -Wpedantic -O1 -fomit-frame-pointer -c cmfi.c -o cmfi.o
m68k-elf-gcc -o cpu32cmfi.elf entry.o cmfi.o -mcpu32 -nostdlib -Tlink.ld
m68k-elf-objcopy -O binary cpu32cmfi.elf ../cpu32cmfi.bin
rm -f entry.o cmfi.o cpu32cmfi.elf
)

# HCS12 flash checksums (SID), linked at 2400 where bdmtool loads it. Needs the m68hc1x binutils.
HC=${HC:-$HOME/opt/m68hc1x/bin/m68hc11-}
${HC}as -m68hcs12 -o hcs12sum.o hcs12sum.s
${HC}ld -m m68hc12elf -T hcs12sum.ld -e 0 -o hcs12sum.elf hcs12sum.o
${HC}objcopy -O binary hcs12sum.elf hcs12sum.bin
rm -f hcs12sum.o hcs12sum.elf

# SRS 12771237 RAM programs: the keepalive (position independent, loaded at 1000),
# the 95320 SPI EEPROM reader and writer and the flash driver (loaded at 1800), and the
# SIU 12767386's KiB flash driver (loaded at 2000).
for f in srskick srs95320 srs95320w srsflash hcs12kib; do
${HC}as -m68hcs12 -o $f.o $f.s
# objcopy does not link: a bsr relaxed to jsr would come out as jsr 0000
if ${HC}objdump -r $f.o | grep R_M68HC | grep -qv _RL_; then echo "$f.s: unresolved relocation (a bsr out of range?)"; exit 1; fi
${HC}objcopy -O binary $f.o $f.bin
rm -f $f.o
done

ls -l *.bin
