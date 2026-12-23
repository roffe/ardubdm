| SRAM exerciser for CPU32 targets, used by tools/t7ramtest.py --stress.
| Runs from on-chip RAM, position independent, uses no stack.
| Load at BASE, set registers, run an entry with `cw`; D0 = bad cells on return.
|
| BASE+0  march:  per word read (expect D2), write D3, read back (expect D3)
|                 A0 start, A1 step, D1 word count, A4 word to read in between,
|                 so an open data line shows that and not the last value written
| BASE+4  fill:   write D3.w, A0 start, A1 step, D1 word count
| BASE+8  random write, BASE+12 random check: longs from the seed in D2,
|                 A0 start, D1 long count
| BASE+16 bytes:  write D3.b, A0 start, A1 step, D1 byte count
|
| D4 bad reads, D5 wrong bits, A2 first and A3 last bad address. Cleared by the host.

        .text
        bra.w   march
        bra.w   fill
        bra.w   rwrite
        bra.w   rcheck
        bra.w   bytes

march:
        move.w  (%a4),%d6
        move.w  (%a0),%d0
        cmp.w   %d2,%d0
        bne.s   bad1
m1:     move.w  %d3,(%a0)
        move.w  (%a4),%d6
        move.w  (%a0),%d0
        cmp.w   %d3,%d0
        bne.s   bad2
m2:     adda.l  %a1,%a0
        subq.l  #1,%d1
        bne.s   march
        bra.s   done
bad1:   eor.w   %d2,%d0
        lea     m1(%pc),%a5
        bra.s   note
bad2:   eor.w   %d3,%d0
        lea     m2(%pc),%a5
note:   or.w    %d0,%d5
        tst.l   %d4
        bne.s   n1
        movea.l %a0,%a2
n1:     movea.l %a0,%a3
        addq.l  #1,%d4
        jmp     (%a5)

fill:   move.w  %d3,(%a0)
        adda.l  %a1,%a0
        subq.l  #1,%d1
        bne.s   fill
        bra.s   done

rwrite: mulu.l  #69069,%d2
        addq.l  #1,%d2
        move.l  %d2,(%a0)+
        subq.l  #1,%d1
        bne.s   rwrite
        bra.s   done

rcheck: mulu.l  #69069,%d2
        addq.l  #1,%d2
        move.l  (%a0),%d0
        cmp.l   %d2,%d0
        beq.s   r1
        eor.l   %d2,%d0
        move.l  %d0,%d6
        swap    %d6
        or.w    %d6,%d0
        lea     r1(%pc),%a5
        bra.s   note
r1:     addq.l  #4,%a0
        subq.l  #1,%d1
        bne.s   rcheck
        bra.s   done

bytes:  move.b  %d3,(%a0)
        adda.l  %a1,%a0
        subq.l  #1,%d1
        bne.s   bytes

done:   move.l  %d4,%d0
        lea     result(%pc),%a5
        movem.l %d4-%d5/%a2-%a3,(%a5)
        bgnd
        .balign 4
result: .long   0, 0, 0, 0
