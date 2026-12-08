; Flash checksums and programming for the SRS 12771237 (MC9S12DT128 family). The board
; resets a CPU that stops pulsing PT4, so unlike the SID's drivers this one never halts:
; bdmtool loads it at 1800 right after the reset into BDM, and while it feeds the
; watchdog it takes commands written over BDM to 1402:
;   01  checksums of every KiB from page [1403] to 3F into 0800, s1/s2 as hcs12sum.s
;   02  erase the KiB at [1404] in page [1403] and program it from 0400-07FF
; 1400 = 5A when done, or FSTAT's PVIOL/ACCERR bits when the flash refused a command.
; Erasing both 512-byte halves covers the KiB whether the sectors are 512 or 1024 bytes.
; Special single-chip, registers at 0000, bus 2 MHz (4 MHz crystal).
        .sect .text
        lds   #0x1FF0
        clr   0x1402            ; RAM keeps the last run's command over a reset
        movb  #0x10, 0x0240     ; PTT: PT4 high, then output
        movb  #0x10, 0x0242
        movb  #0x02, 0x00B9     ; PWM5 1 MHz on PP5
        movb  #0x01, 0x00C1
        movb  #0x20, 0x00A0
        movb  #0x01, 0x004D     ; TSCR2: TCNT at bus/2 = 1 MHz
        movb  #0x80, 0x0046     ; TSCR1: TEN
        ldd   0x0044
        std   0x1406            ; next kick: now
        movb  #0x16, 0x0100     ; FCLKDIV: 4 MHz / 23 = 174 kHz
idle:   bsr   tick
        ldaa  0x1402
        beq   idle
        clr   0x1402
        cmpa  #0x01
        beq   sums
        cmpa  #0x02
        beq   prog
        bra   idle

sums:   movw  #0x0800, 0x1408   ; out
        movb  0x1403, 0x140A    ; page
5:      movb  0x140A, 0x0030
        ldx   #0x8000
6:      clra                    ; one KiB: D = s1, Y = s2
        clrb
        tfr   d, y
        movb  #16, 0x140C
7:      movb  #32, 0x140B       ; tick every 32 words, ~0.2 ms
8:      addd  2, x+
        leay  d, y
        dec   0x140B
        bne   8b
        pshd
        bsr   tick
        puld
        dec   0x140C
        bne   7b
        pshy
        ldy   0x1408
        std   2, y+
        puld
        std   2, y+
        sty   0x1408
        cpx   #0xC000
        bne   6b
        inc   0x140A
        ldaa  0x140A
        cmpa  #0x40
        bne   5b
        lbra  done

tick:   ldd   0x0044            ; kick once TCNT has passed the next kick time
        subd  0x1406
        bmi   1f
        pshx                    ; PT4 low ~20 us
        bclr  0x0240, #0x10
        ldx   #13
2:      dbne  x, 2b
        bset  0x0240, #0x10
        pulx
        ldd   0x1406
        addd  #1000
        std   0x1406
1:      rts

; Flash command A on the word latched at Y, waits for it with the watchdog fed.
launch: staa  0x0106            ; FCMD
        movb  #0x80, 0x0105     ; FSTAT: CBEIF starts it
        ldaa  0x0105
        anda  #0x30             ; PVIOL, ACCERR
        bne   fail
3:      bsr   tick
        brclr 0x0105, #0x40, 3b ; CCIF
        rts
fail:   leas  2, sp
        staa  0x1400
        lbra  idle

prog:   ldab  0x1403
        stab  0x0030            ; PPAGE
        ldaa  #0x3F
        sba
        lsra
        lsra
        staa  0x0103            ; FCNFG: BKSEL, 64 KiB per block from page 3F down
        movb  #0xFF, 0x0104     ; FPROT: nothing protected
        movb  #0x30, 0x0105     ; clear PVIOL, ACCERR
        ldy   0x1404
        std   0, y
        ldaa  #0x40             ; sector erase
        bsr   launch
        leay  0x200, y
        std   0, y
        ldaa  #0x40
        bsr   launch
        ldy   0x1404
        ldx   #0x0400
4:      ldd   2, x+
        std   2, y+
        ldaa  #0x20             ; word program
        bsr   launch
        cpx   #0x0800
        bne   4b
done:   movb  #0x5A, 0x1400
        lbra  idle
