; HCS12 flash driver that works a KiB at a time, for parts whose sector size isn't known
; (512 or 1024 bytes): erases both 512-byte halves of the KiB, then programs it. bdmtool
; runs it on a target halted in BDM (the SIU 12767386's MC9S12DG128), loaded at 2000, with
; bdmtoy's flash.s calling convention, parameters above SP:
;   +4 buffer, +6 address in the 8000-BFFF window (KiB aligned), +8 length (whole KiBs), +10 page
; FCLKDIV is loaded by bdmtool. Ends in BGND with D = 1, or D = 80xx with FSTAT's
; PVIOL/ACCERR bits when the flash refused a command, or 8001 when a word reads back wrong.
        .sect .text
        ldab  10, sp
        stab  0x0030            ; PPAGE
        ldaa  #0x3F
        sba
        lsra
        lsra
        staa  0x0103            ; FCNFG BKSEL: 64 KiB per block from page 3F down
        movb  #0xFF, 0x0104     ; FPROT: nothing protected
        movb  #0x30, 0x0105     ; clear PVIOL, ACCERR
        ldx   4, sp             ; buffer
        ldy   6, sp             ; flash

kib:    pshx                    ; erase both halves
        std   0, y
        ldaa  #0x40
        bsr   launch
        bne   fail
        leay  0x200, y
        std   0, y
        ldaa  #0x40
        bsr   launch
        bne   fail
        leay  -0x200, y
        pulx

        leax  0x400, x          ; program: X runs to the end of this KiB of the buffer
        pshx
        leax  -0x400, x
        pshy
1:      ldd   2, x+
        cpd   #0xFFFF           ; erased already
        beq   2f
        std   0, y
        ldaa  #0x20             ; word program
        bsr   launch
        bne   fail
2:      leay  2, y
        cpx   2, sp
        bne   1b

        puly                    ; compare
        leax  -0x400, x
3:      ldd   2, x+
        cpd   2, y+
        bne   bad
        cpx   0, sp
        bne   3b
        leas  2, sp

        ldd   8, sp             ; next KiB
        subd  #0x400
        std   8, sp
        bne   kib
        ldd   #1
        bgnd

bad:    ldd   #0x8001
        bgnd
fail:   tab
        ldaa  #0x80
        bgnd

; Flash command A on the word latched at Y; Z clear and A = PVIOL/ACCERR when refused.
launch: staa  0x0106            ; FCMD
        movb  #0x80, 0x0105     ; FSTAT: CBEIF starts it
        ldaa  0x0105
        anda  #0x30
        bne   4f
5:      brclr 0x0105, #0x40, 5b ; CCIF
        clra
4:      rts
