; Writes a 4 KiB image from RAM 0400-13FF to the SRS 12771237's 95320 (SPI1, CS on PP3)
; the way the firmware does (page 3B 889E: WREN 06, then 02 + address + one 32-byte page,
; then RDSR until WIP clears), feeding the board's watchdog throughout like srs95320.s.
; Started right after the reset into BDM, it only feeds the watchdog until the host has
; loaded the image and written A5 to 1402. Then 1401 = status register before the write,
; and 1400 = 5A when the last page is done.
; Special single-chip, registers at 0000, bus 2 MHz. Built by build.sh; bdmtool loads it at 1800.
        .sect .text
        lds   #0x1FF0
        clr   0x1400            ; done
        clr   0x1402            ; go
        movb  #0x10, 0x0240     ; PTT: PT4 high, then output
        movb  #0x10, 0x0242
        movb  #0x02, 0x00B9     ; PWM5 1 MHz on PP5
        movb  #0x01, 0x00C1
        movb  #0x20, 0x00A0
        movb  #0x01, 0x004D     ; TSCR2: TCNT at bus/2 = 1 MHz
        movb  #0x80, 0x0046     ; TSCR1: TEN
        ldd   0x0044
        std   0x1406            ; next kick: now, the first tick kicks (kick is out of bsr range here)
        bset  0x0258, #0x08     ; PTP: CS high, then PP1-PP3 outputs
        bset  0x025A, #0x0E
        movb  #0x02, 0x00F2     ; SPI1BR: bus/8
        clr   0x00F1            ; SPI1CR2
        movb  #0x5C, 0x00F0     ; SPI1CR1: SPE, MSTR, CPOL, CPHA
wait:   bsr   tick
        ldaa  0x1402
        cmpa  #0xA5
        bne   wait
        bsr   rdsr
        stab  0x1401
        ldy   #0x0400
page:   bclr  0x0258, #0x08     ; WREN
        ldab  #0x06
        bsr   xfer
        bset  0x0258, #0x08
        bclr  0x0258, #0x08     ; WRITE, address = Y - 0400
        ldab  #0x02
        bsr   xfer
        tfr   y, d
        subd  #0x0400
        std   0x1404
        ldab  0x1404
        bsr   xfer
        ldab  0x1405
        bsr   xfer
1:      ldab  1, y+             ; one 32-byte page
        bsr   xfer
        bsr   tick
        tfr   y, d
        andb  #0x1F
        bne   1b
        bset  0x0258, #0x08     ; CS high starts the write cycle
2:      bsr   tick
        bsr   rdsr
        bitb  #0x01             ; WIP
        bne   2b
        cpy   #0x1400
        bne   page
        movb  #0x5A, 0x1400
idle:   bsr   tick
        bra   idle

rdsr:   bclr  0x0258, #0x08     ; RDSR, 05 sent twice as the firmware does
        ldab  #0x05
        bsr   xfer
        ldab  #0x05
        bsr   xfer
        bset  0x0258, #0x08
        rts

tick:   ldd   0x0044            ; kick once TCNT has passed the next kick time
        subd  0x1406
        bmi   3f
        bsr   kick
        ldd   0x1406
        addd  #1000
        std   0x1406
3:      rts

kick:   bclr  0x0240, #0x10     ; PT4 low ~20 us
        ldx   #13
4:      dbne  x, 4b
        bset  0x0240, #0x10
        rts

xfer:   brclr 0x00F3, #0x20, xfer   ; SPTEF
        stab  0x00F5
5:      brclr 0x00F3, #0x80, 5b     ; SPIF
        ldab  0x00F5
        rts
