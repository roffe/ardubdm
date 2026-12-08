; Reads the SRS 12771237's 95320 (4 KiB SPI EEPROM on SPI1, CS on PP3) into RAM 0400-13FF
; the way the firmware does it (page 3B 85C7: SPI mode 3, bus/8, READ 03 + address, 03 as
; the dummy byte), then writes 5A to 1400 and goes on feeding the board's watchdog.
; Read only: READ is the only command it sends.
; The watchdog gets its PT4 pulse every 1000 us off TCNT, as the firmware's 1 ms TC1 tick
; does (3E:487B): a byte-counted ~1 ms in the read loop still got the reader reset.
; Special single-chip, registers at 0000, bus 2 MHz. Load at 1800, PC=1800, GO.
; Built by build.sh; bdmtool loads it at 1800 for the SRS EEPROM read.
        .sect .text
        lds   #0x1FF0
        clr   0x1400            ; done flag, set to 5A at the end
        movb  #0x10, 0x0240     ; PTT: PT4 high, then output
        movb  #0x10, 0x0242
        movb  #0x02, 0x00B9     ; PWM5 1 MHz on PP5
        movb  #0x01, 0x00C1
        movb  #0x20, 0x00A0
        movb  #0x01, 0x004D     ; TSCR2: TCNT at bus/2 = 1 MHz
        movb  #0x80, 0x0046     ; TSCR1: TEN
        bsr   kick
        ldd   0x0044
        addd  #1000
        std   0x1402            ; next kick
        bset  0x0258, #0x08     ; PTP: CS high, then PP1-PP3 outputs (DDRP as the firmware)
        bset  0x025A, #0x0E
        movb  #0x02, 0x00F2     ; SPI1BR: bus/8
        clr   0x00F1            ; SPI1CR2
        movb  #0x5C, 0x00F0     ; SPI1CR1: SPE, MSTR, CPOL, CPHA
        bclr  0x0258, #0x08     ; CS low
        ldab  #0x03             ; READ, address 0000
        bsr   xfer
        clrb
        bsr   xfer
        clrb
        bsr   xfer
        ldy   #0x0400
rd:     ldab  #0x03
        bsr   xfer
        stab  1, y+
        bsr   tick
        cpy   #0x1400
        bne   rd
        bset  0x0258, #0x08     ; CS high
        movb  #0x5A, 0x1400
idle:   bsr   tick
        bra   idle

tick:   ldd   0x0044            ; kick once TCNT has passed the next kick time
        subd  0x1402
        bmi   1f
        bsr   kick
        ldd   0x1402
        addd  #1000
        std   0x1402
1:      rts

kick:   bclr  0x0240, #0x10     ; PT4 low ~20 us
        ldx   #13
2:      dbne  x, 2b
        bset  0x0240, #0x10
        rts

xfer:   brclr 0x00F3, #0x20, xfer   ; SPTEF
        stab  0x00F5
3:      brclr 0x00F3, #0x80, 3b     ; SPIF
        ldab  0x00F5
        rts
