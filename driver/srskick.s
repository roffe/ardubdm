; Keepalive for the Saab SRS 12771237 (MC9S12DT128 family): its board resets a CPU
; that stops feeding PP5 and PT4 about 140 ms after reset. bdmtool runs this from RAM
; right after the reset into BDM, then reads with hardware commands while it runs.
; Special single-chip, registers at 0000, bus 2 MHz (4 MHz crystal, no PLL). Same as
; the application: PP5 = PWM5 at 1 MHz, PT4 low for 20 us about every 1 ms.
        .sect .text
        movb  #0x10, 0x0240     ; PTT: PT4 high before it becomes an output
        movb  #0x10, 0x0242     ; DDRT
        movb  #0x02, 0x00B9     ; PWMPER5
        movb  #0x01, 0x00C1     ; PWMDTY5
        movb  #0x20, 0x00A0     ; PWME
kick:   bclr  0x0240, #0x10
        ldx   #13               ; 13 x 3 cycles at 2 MHz, ~20 us low
1:      dbne  x, 1b
        bset  0x0240, #0x10
        ldx   #666              ; ~1 ms high
2:      dbne  x, 2b
        bra   kick
