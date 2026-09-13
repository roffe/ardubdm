| ardubdm flash driver for CPU32 targets with AMD 29Fxxx-style flash (T7, T8).
| Runs from target RAM, position independent, uses no stack.
|
| Host protocol (see README "Flash programming"):
|   1. map RAM (68332: RAMBAR 0xFFFB04 = 0x1000 puts 2 KB at BASE=0x100000)
|      and upload this binary once at BASE (block write `mS`)
|   2. per block, write at BASE+0x60:
|        +0  dest address        (long)
|        +4  unlock address 1    (long)  0xAAAA on Trionic
|        +8  unlock address 2    (long)  0x5554 on Trionic
|        +12 SIM SWSR address    (long)  0xFFFA27, watchdog serviced per word
|        +16 word count          (word)
|        +18 result              (word)  written by the driver, see below
|        +20 data words
|   3. set SR to 0x2700 (rW0B00002700) so ECU interrupts stay off, then run
|      from BASE with `cw` (go, wait for BGND). Result word: 0 = all words
|      programmed, 1 = a word failed and +0 then holds its address (D0 and
|      A0 carry the same).
| Words that are 0xFFFF are skipped: programming only clears bits.

        .text
start:
        lea     params(%pc),%a1
        movea.l (%a1)+,%a0              | dest
        movea.l (%a1)+,%a2              | unlock address 1
        movea.l (%a1)+,%a3              | unlock address 2
        movea.l (%a1)+,%a4              | software watchdog service register
        move.w  (%a1)+,%d1              | word count
        addq.l  #2,%a1                  | skip result, a1 -> data
        moveq   #0,%d0
        subq.w  #1,%d1
        bmi.s   done                    | count was 0
loop:
        move.w  (%a1)+,%d0
        cmpi.w  #0xFFFF,%d0
        beq.s   next
        move.b  #0x55,(%a4)             | service the SIM watchdog
        move.b  #0xAA,(%a4)
        move.w  #0xAAAA,(%a2)           | unlock
        move.w  #0x5555,(%a3)
        move.w  #0xA0A0,(%a2)           | program command
        move.w  %d0,(%a0)               | data
        move.w  #2000-1,%d3             | up to 2000 polls (~2 ms), chip max is ~200 us
poll:
        move.w  (%a0),%d2
        cmp.w   %d2,%d0
        beq.s   next
        dbra    %d3,poll
        moveq   #1,%d0                  | failed, A0 = address
        bra.s   done
next:
        addq.l  #2,%a0
        dbra    %d1,loop
        moveq   #0,%d0
done:
        lea     params(%pc),%a1
        move.l  %a0,(%a1)               | failing (or final) address
        move.w  %d0,18(%a1)             | result
        bgnd

        .org    0x60
params:
        .long   0, 0, 0, 0
        .word   0, 0
