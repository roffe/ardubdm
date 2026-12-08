#include <Arduino.h>
#include <util/delay_basic.h>
#include "bdm.h"
#include "hcs12.h"

#define HC_BACKGROUND 0x90
#define HC_GO         0x08
#define HC_TRACE1     0x10
#define HC_READ_NEXT  0x62
#define HC_WRITE_NEXT 0x42
#define HC_WRITE_X    0x45
#define HC_BDMSTS     0xff01
#define HC_ENBDM      0x80
#define HC_BDMACT     0x40

// SYNC pulse limits in AVR cycles: about 11.6 MHz (edges run out of room)
// down to 188 kHz (delay counts overflow 8 bits).
#define SYNC_MIN 176
#define SYNC_MAX 10880

static uint16_t n128;               // AVR cycles per 128 BDM cycles, 0 = not synced
static uint16_t fixed;              // from hf, for targets that don't answer SYNC
const char *hc_sync_fail = "";
uint16_t hc_sync_raw;
static uint8_t s1, s2, s3;          // send loop delays, 3 cycles each
static uint8_t r1, r2, r3;          // receive loop delays

uint16_t hc_sync_len() { return n128; }

static uint16_t cyc(uint16_t k) { return ((uint32_t)k * n128 + 64) >> 7; }

static uint8_t loops(int16_t c)
{
    c = (c + 1) / 3;
    return c < 1 ? 1 : c > 255 ? 255 : c;
}

// BKGD released: U2 listens, PD3 input without pull-up
static void idle()
{
    BDM_PORT &= ~B_BKPT;
    BDM_DDR |= B_BKPT;
    BDM_DDR &= ~B_DSI;
    BDM_PORT &= ~B_DSI;
}

static void bkgd_low()
{
    BDM_PORT |= B_DSI;
    BDM_DDR |= B_DSI;
    BDM_PORT |= B_BKPT;
    BDM_PORT &= ~B_DSI;
}

// Bit = 16 BDM cycles. Host to target: low at 0, high at 4 for a 1 or 13 for
// a 0, target samples at 10. Timeline in AVR cycles from the falling cbi:
// 1 rises at 3+3*s1, 0 at 4+3*(s1+s2), period 13+3*(s1+s2+s3).
static void send(uint16_t v, uint8_t bits)
{
    uint8_t t;
    BDM_PORT |= B_DSI;
    BDM_DDR |= B_DSI;
    BDM_PORT |= B_BKPT;
    __asm__ __volatile__(
        "1:   cli                   \n\t"
        "     cbi  %[port], %[dsi]  \n\t"
        "     mov  %[t], %[d1]      \n\t"
        "2:   dec  %[t]             \n\t"
        "     brne 2b               \n\t"
        "     sbrc %B[v], 7         \n\t"
        "     sbi  %[port], %[dsi]  \n\t"
        "     mov  %[t], %[d2]      \n\t"
        "3:   dec  %[t]             \n\t"
        "     brne 3b               \n\t"
        "     sbi  %[port], %[dsi]  \n\t"
        "     sei                   \n\t"
        "     lsl  %A[v]            \n\t"
        "     rol  %B[v]            \n\t"
        "     mov  %[t], %[d3]      \n\t"
        "4:   dec  %[t]             \n\t"
        "     brne 4b               \n\t"
        "     dec  %[n]             \n\t"
        "     brne 1b               \n\t"
        : [v] "+r" (v), [n] "+r" (bits), [t] "=&r" (t)
        : [port] "I" (_SFR_IO_ADDR(BDM_PORT)), [dsi] "I" (P_DSI),
          [d1] "r" (s1), [d2] "r" (s2), [d3] "r" (s3)
        : "memory");
    idle();
}

// Target to host: host pulls low, lets go by 4, the target holds a 0 to 13 or
// kicks a 1 high at 7, host samples at 10. U2 drives only while PD5 is high;
// PD3 goes input before U2 turns round so DSI_A stays low on R5 meanwhile.
// Release at 4+3*r1, sample at 6+3*(r1+r2), period 22+3*(r1+r2+r3).
static uint16_t recv()
{
    uint16_t v = 0;
    uint8_t n = 16, t;
    __asm__ __volatile__(
        "1:   cli                   \n\t"
        "     sbi  %[port], %[dsi]  \n\t"
        "     sbi  %[ddr], %[dsi]   \n\t"
        "     sbi  %[port], %[dir]  \n\t"
        "     cbi  %[port], %[dsi]  \n\t"
        "     mov  %[t], %[d1]      \n\t"
        "2:   dec  %[t]             \n\t"
        "     brne 2b               \n\t"
        "     cbi  %[ddr], %[dsi]   \n\t"
        "     cbi  %[port], %[dir]  \n\t"
        "     mov  %[t], %[d2]      \n\t"
        "3:   dec  %[t]             \n\t"
        "     brne 3b               \n\t"
        "     in   %[t], %[pin]     \n\t"
        "     sei                   \n\t"
        "     lsl  %A[v]            \n\t"
        "     rol  %B[v]            \n\t"
        "     sbrc %[t], %[dsi]     \n\t"
        "     ori  %A[v], 1         \n\t"
        "     mov  %[t], %[d3]      \n\t"
        "4:   dec  %[t]             \n\t"
        "     brne 4b               \n\t"
        "     dec  %[n]             \n\t"
        "     brne 1b               \n\t"
        : [v] "+d" (v), [n] "+r" (n), [t] "=&r" (t)
        : [port] "I" (_SFR_IO_ADDR(BDM_PORT)), [ddr] "I" (_SFR_IO_ADDR(BDM_DDR)), [pin] "I" (_SFR_IO_ADDR(BDM_PIN)),
          [dsi] "I" (P_DSI), [dir] "I" (P_BKPT),
          [d1] "r" (r1), [d2] "r" (r2), [d3] "r" (r3)
        : "memory");
    return v;
}

static void wait_cycles(uint16_t k) { _delay_loop_2(cyc(k) / 4 + 1); }

uint16_t hc_set_speed(uint16_t n)
{
    n128 = 0;
    if (n < SYNC_MIN || n > SYNC_MAX) return 0;
    n128 = n;
    s1 = loops(cyc(4) - 3);
    s2 = loops(cyc(13) - 4 - 3 * s1);
    s3 = loops(cyc(18) - 13 - 3 * (s1 + s2));
    r1 = loops(cyc(4) - 4);
    r2 = loops(cyc(10) - 6 - 3 * r1);
    r3 = loops(cyc(18) - 22 - 3 * (r1 + r2));
    return n128;
}

// Hold BKGD low for longer than 128 BDM cycles at the slowest clock, let go,
// and time the target's 128-cycle answer on Timer1 at the AVR clock.
uint16_t hc_sync()
{
    uint16_t t0, t1;
    n128 = 0;
    idle();
    bkgd_low();
    delayMicroseconds(1000);
    TCCR1A = 0;
    TCCR1B = _BV(CS10);
    cli();
    BDM_PORT |= B_DSI;
    idle();
    TCNT1 = 0;
    TIFR1 = _BV(TOV1);
    hc_sync_fail = "BKGD stayed high";
    while (BDM_PIN & B_DSI)
        if (TIFR1 & _BV(TOV1)) goto fail;
    t0 = TCNT1;
    hc_sync_fail = "BKGD stuck low";
    while (!(BDM_PIN & B_DSI))
        if (TIFR1 & _BV(TOV1)) goto fail;
    t1 = TCNT1;
    sei();
    hc_sync_raw = t1 -= t0;
    hc_sync_fail = "pulse out of range";
    return hc_set_speed(t1);
fail:
    sei();
    return 0;
}

uint16_t hc_set_fixed(uint16_t n)
{
    fixed = hc_set_speed(n);
    return fixed;
}

static bool ready()
{
    idle();
    return n128 || hc_sync() || (fixed && hc_set_speed(fixed));
}

static void cmd(uint8_t c) { send((uint16_t)c << 8, 8); }

static uint16_t fw_read(uint8_t c)
{
    cmd(c);
    wait_cycles(44);
    return recv();
}

static void fw_write(uint8_t c, uint16_t v)
{
    cmd(c);
    send(v, 16);
    wait_cycles(32);
}

// Hardware commands work whether the target runs or not; bd picks the BDM
// register space (BDMSTS at FF01). A byte rides in the half its address picks.
uint8_t hc_read(uint16_t *v, uint16_t addr, bool word, bool bd)
{
    if (!ready()) return TERM_ERR;
    cmd(0xe0 | (word ? 0x08 : 0) | (bd ? 0x04 : 0));
    send(addr, 16);
    wait_cycles(150);
    uint16_t r = recv();
    *v = word ? r : (addr & 1) ? r & 0xff : r >> 8;
    return TERM_OK;
}

uint8_t hc_write(uint16_t addr, uint16_t v, bool word, bool bd)
{
    if (!ready()) return TERM_ERR;
    cmd(0xc0 | (word ? 0x08 : 0) | (bd ? 0x04 : 0));
    send(addr, 16);
    send(word || (addr & 1) ? v : v << 8, 16);
    wait_cycles(150);
    return TERM_OK;
}

static bool active()
{
    uint16_t s;
    return hc_read(&s, HC_BDMSTS, false, true) == TERM_OK && (s & HC_BDMACT);
}

static uint8_t fw_cmd(uint8_t c)
{
    if (!active()) return TERM_ERR;
    cmd(c);
    wait_cycles(64);
    return TERM_OK;
}

uint8_t hc_go()    { return fw_cmd(HC_GO); }
uint8_t hc_trace() { return fw_cmd(HC_TRACE1); }

uint8_t hc_reg_read(uint16_t *v, uint8_t n)
{
    if (n < 2 || n > 7 || !active()) return TERM_ERR;
    *v = fw_read(0x60 | n);
    return TERM_OK;
}

uint8_t hc_reg_write(uint8_t n, uint16_t v)
{
    if (n < 2 || n > 7 || !active()) return TERM_ERR;
    fw_write(0x40 | n, v);
    return TERM_OK;
}

uint8_t hc_stop()
{
    uint16_t s;
    if (hc_read(&s, HC_BDMSTS, false, true) != TERM_OK) return TERM_ERR;
    if (!(s & HC_ENBDM)) hc_write(HC_BDMSTS, s | HC_ENBDM, false, true);
    cmd(HC_BACKGROUND);
    wait_cycles(64);
    for (uint8_t i = 0; i < 10; i++) {
        if (active()) return TERM_OK;
        delay(1);
    }
    return TERM_ERR;
}

// The SRS 12771237 holds RESET low for ~0.8 s after a reset pulse. Kept
// under bdmtool's 2 s reply timeout.
static bool wait_reset_release()
{
    reset_high();
    uint32_t t = millis();
    while (!(BDM_PIN & B_RESET))
        if (millis() - t > 1500) return false;
    return true;
}

uint8_t hc_reset_run()
{
    idle();
    n128 = 0;
    reset_low();
    delay(10);
    return wait_reset_release() ? TERM_OK : TERM_ERR;
}

// BKGD low across the RESET rising edge selects special single-chip mode,
// where the CPU comes up halted in active BDM.
uint8_t hc_reset_bdm()
{
    idle();
    n128 = 0;
    reset_low();
    bkgd_low();
    delay(10);
    bool up = wait_reset_release();
    delay(10);
    idle();
    if (!up) return TERM_ERR;
    delay(2);
    return ready() && active() ? TERM_OK : TERM_ERR;
}

// Halted targets go through X with READ_NEXT/WRITE_NEXT (X is clobbered),
// running ones a hardware word access each. Odd ends go as bytes. Always
// moves len bytes so the host stays in step; zeros out when not synced.
// Firmware commands see the BDM ROM at FF00-FFFF, so the vectors go by hardware access.
uint8_t hc_dump(uint16_t addr, uint16_t len, void (*out)(uint8_t))
{
    bool ok = ready(), act = ok && active(), xset = false;
    while (len) {
        uint16_t v = 0;
        if ((addr & 1) || len == 1) {
            if (ok) hc_read(&v, addr, false, false);
            out(v);
            addr++;
            len--;
            continue;
        }
        if (act && addr < 0xff00) {
            if (!xset) fw_write(HC_WRITE_X, addr - 2);
            xset = true;
            v = fw_read(HC_READ_NEXT);
        } else if (ok)
            hc_read(&v, addr, true, false);
        out(v >> 8);
        out(v);
        addr += 2;
        len -= 2;
    }
    return ok ? TERM_OK : TERM_ERR;
}

uint8_t hc_load(uint16_t addr, uint16_t len, int16_t (*in)())
{
    bool ok = ready(), act = ok && active(), xset = false;
    while (len) {
        int16_t hi = in();
        if (hi < 0) return TERM_ERR;
        if ((addr & 1) || len == 1) {
            if (ok) hc_write(addr, hi, false, false);
            addr++;
            len--;
            continue;
        }
        int16_t lo = in();
        if (lo < 0) return TERM_ERR;
        uint16_t v = (uint16_t)hi << 8 | lo;
        if (act && addr < 0xff00) {
            if (!xset) fw_write(HC_WRITE_X, addr - 2);
            xset = true;
            fw_write(HC_WRITE_NEXT, v);
        } else if (ok)
            hc_write(addr, v, true, false);
        addr += 2;
        len -= 2;
    }
    return ok ? TERM_OK : TERM_ERR;
}
