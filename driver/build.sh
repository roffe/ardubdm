#!/bin/sh
# Assemble the CPU32 flash driver. Needs m68k-elf binutils.
set -e
cd "$(dirname "$0")"
for f in am29prog am28prog; do
m68k-elf-as -m68332 -o $f.o $f.s
m68k-elf-objcopy -O binary $f.o $f.bin
m68k-elf-objdump -d -m68332 $f.o
rm $f.o
done
ls -l *.bin
