| ardubdm flash driver for CPU32 targets with Intel/AMD 28F010-class flash
| (Trionic 5: two 8-bit chips side by side on the 16-bit bus). These chips have
| no internal program/erase engine: every pulse and verify is done by this code.
| Algorithm after bdmtoy's flash_og.s and Just4Trionic's flash_am28.
| Runs from target RAM, position independent, stack at BASE+0x800 (2 KB RAM).
|
| Host protocol (see README "Flash programming"):
|   1. map RAM (68332: RAMBAR 0xFFFB04 = 0x1000 puts 2 KB at BASE=0x100000),
|      upload this binary once at BASE (block write `mS`)
|   2. per run, write at BASE+0x180:
|        +0  address          (long)  program: dest, erase: start
|        +4  end address      (long)  erase: exclusive end
|        +8  mode             (word)  1 program, 2 erase pulses, 3 timing test
|        +10 word count       (word)  program
|        +12 result           (word)  out: 0 ok, 1 failed (+0 = address)
|        +14 stat             (word)  out: program: most pulses one word took,
|                                          erase: pulses left of 1000
|        +16 delay 10 us      (word)  dbra loop counts, host calibrates
|        +18 delay 6 us       (word)
|        +20 delay 10 ms      (word)
|        +22 pad              (word)
|        +24 data words               program
|   3. run from BASE with `cw` (wait long enough: an erase over the whole chip
|      can take many seconds), then read the header back.
| Program: compare first; up to 25 pulses of 0x40 setup, data, 10 us, 0xC0
| verify, 6 us, read. A byte lane that already matches gets 0x00 (read) as
| its command so it takes no further pulses. Erase: the host first programs
| the range to 0x0000 with mode 1 (Intel requires it), then mode 2 pulses
| 0x20 0x20, 10 ms, 0xA0 verify, read, walking the range, 1000 pulses max.

        .text
start:
        lea     start+0x800(%pc),%sp
        lea     params(%pc),%a3
        movea.l (%a3),%a0               | address
        movea.l 4(%a3),%a2              | end
        move.w  8(%a3),%d0              | mode
        move.w  10(%a3),%d1             | count
        lea     24(%a3),%a1             | data
        lea     0xFFFA27,%a4            | SIM SWSR: watchdog serviced per pulse
        moveq   #0,%d7                  | stat
        cmpi.w  #1,%d0
        beq     program
        cmpi.w  #2,%d0
        beq     erase
        cmpi.w  #3,%d0
        beq     timing
        bra     fail

program:
        subq.w  #1,%d1
        bmi     ok
pword:  move.w  (%a1)+,%d5
        bsr     progword
        bne     fail
        addq.l  #2,%a0
        dbra    %d1,pword
ok:     moveq   #0,%d0
        bra     done
fail:   moveq   #1,%d0
done:   move.l  %a0,(%a3)
        move.w  %d0,12(%a3)
        move.w  %d7,14(%a3)
        bgnd

| Program word d5 at (a0). Returns with Z set on success. Clobbers d2-d4, d6.
progword:
        move.w  #24,%d3                 | 25 tries
        move.w  #-1,%d4                 | both lanes active
        move.w  (%a0),%d2
        cmp.w   %d5,%d2
        beq     pwok                    | already right
pulse:  move.b  #0x55,(%a4)
        move.b  #0xAA,(%a4)
        move.w  %d2,%d6
        eor.w   %d5,%d6                 | per-bit difference
        tst.b   %d6
        bne     1f
        andi.w  #0xFF00,%d4             | low lane right: its chip gets 0x00 = read
1:      ror.w   #8,%d6
        tst.b   %d6
        bne     2f
        andi.w  #0x00FF,%d4             | high lane right
2:      move.w  #0x4040,%d6
        and.w   %d4,%d6
        move.w  %d6,(%a0)               | program setup
        move.w  %d5,(%a0)               | data
        move.w  16(%a3),%d6
        bsr     delay                   | 10 us pulse
        move.w  #0xC0C0,%d6
        and.w   %d4,%d6
        move.w  %d6,(%a0)               | program verify
        move.w  18(%a3),%d6
        bsr     delay                   | 6 us
        move.w  (%a0),%d2
        cmp.w   %d5,%d2
        beq     pwdone
        dbra    %d3,pulse
        tst.w   %d3                     | -1: Z clear = failed
        rts
pwdone: clr.w   (%a0)                   | back to read mode
        move.w  #24,%d6
        sub.w   %d3,%d6                 | pulses used
        cmp.w   %d7,%d6
        bls     3f
        move.w  %d6,%d7
3:      move.w  (%a0),%d2
        cmp.w   %d5,%d2
        beq     pwok
        dbra    %d3,pulse               | reads wrong in read mode: pulse again
        tst.w   %d3
        rts
pwok:   rts                             | Z set by the beq that got us here

erase:  move.w  #1000,%d3
eloop:  cmpi.w  #-1,(%a0)
        beq     enext
        move.b  #0x55,(%a4)
        move.b  #0xAA,(%a4)
        move.w  #0x2020,(%a0)
        move.w  #0x2020,(%a0)
        move.w  20(%a3),%d6
        bsr     delay                   | 10 ms erase pulse
        move.w  #0xA0A0,(%a0)           | erase verify at this address
        move.w  18(%a3),%d6
        bsr     delay                   | 6 us
        cmpi.w  #-1,(%a0)
        bne     eagain
        clr.w   (%a0)                   | read mode, then re-check from here
        bra     eloop
eagain: subq.w  #1,%d3
        bne     eloop
        bra     fail
enext:  addq.l  #2,%a0
        cmpa.l  %a2,%a0
        bcs     eloop
        move.w  %d3,%d7                 | pulses left
        bra     ok

timing: move.w  #100,%d1                | 100 x "10 ms": host times this run
tloop:  move.w  20(%a3),%d6
        bsr     delay
        subq.w  #1,%d1
        bne     tloop
        bra     ok

delay:  dbra    %d6,delay
        rts

        .org    0x180
params:
        .long   0, 0
        .word   0, 0, 0, 0, 0, 0, 0, 0
