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

ls -l *.bin
