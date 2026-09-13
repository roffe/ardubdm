#include <Arduino.h>
#include <util/delay.h>
#include "bdm.h"

#define MCU_SETTLE_MS 10
#define ERR_COUNT 255

// 17-bit responses: bit16 = status bit from DSO
#define RSP_CMDCMPLTE 0x0000ffffUL
#define RSP_NOTREADY  0x00010000UL
#define RSP_BERR      0x00010001UL
#define RSP_ILLEGAL   0x0001ffffUL

// DSCLK half-period pad in CPU cycles. 0 gives about 1 MHz DSCLK with the loop
// overhead; the CPU32 limit is fsys/2, so an 8 MHz target has 4x margin.
// Raise it (16 = 1 us, known good on a Trionic 7) if a target misreads.
#define BDM_DELAY_CYCLES 0
#define BDM_DELAY __builtin_avr_delay_cycles(BDM_DELAY_CYCLES)

static uint32_t bdm_response;
uint32_t bdm_last_response() { return bdm_response; }
uint16_t bdm_retries;     // "not ready" frames since last cleared (diagnostics)
uint8_t dump_gap;         // us the pipelined dump waits before fetching, self-tuned

// One DSCLK: falling edge with DSI = bit, sample DSO, rising edge. The target
// latches DSI and advances DSO on the rising edge; its first response bit is on
// DSO before any clock. Every rising edge is a clock, which is why BKPT must
// stay LOW after entering BDM until the first frame (see stop/restart_chip).
static inline __attribute__((always_inline)) uint8_t bdm_bit(uint8_t out)
{
    BDM_PORT &= ~B_BKPT;
    if (out) BDM_PORT |= B_DSI; else BDM_PORT &= ~B_DSI;
    BDM_DELAY;
    uint8_t in = (BDM_PIN & B_DSO) != 0;
    BDM_PORT |= B_BKPT;
    BDM_DELAY;
    return in;
}

// Shift one 17-bit frame: leading 0 + 16 command/data bits out on DSI,
// status bit + 16 bits in on DSO. The 16-bit part is assembly: 18 cycles per
// bit (about 900 kHz DSCLK), low phase ~12 cycles so DSO, which the target
// advanced on the previous rising edge, has settled long before it is read.
static void bdm_clk(uint16_t value)
{
    BDM_DDR |= B_DSI;
    uint8_t status = bdm_bit(0);
    uint16_t in;
    uint8_t cnt;
    __asm__ __volatile__(
        "ldi  %[cnt], 16            \n\t"
        "clr  %A[in]                \n\t"
        "clr  %B[in]                \n\t"
        "1:                         \n\t"
        "cbi  %[port], %[bkpt]      \n\t"   // falling edge
        "sbrc %B[val], 7            \n\t"
        "sbi  %[port], %[dsi]       \n\t"   // DSI = bit 15
        "sbrs %B[val], 7            \n\t"
        "cbi  %[port], %[dsi]       \n\t"
        "lsl  %A[val]               \n\t"
        "rol  %B[val]               \n\t"
        "lsl  %A[in]                \n\t"
        "rol  %B[in]                \n\t"
        ".rept %[pad]               \n\t"
        "nop                        \n\t"
        ".endr                      \n\t"
        "sbic %[pin], %[dso]        \n\t"   // sample DSO
        "ori  %A[in], 1             \n\t"
        "sbi  %[port], %[bkpt]      \n\t"   // rising edge: target latches DSI, advances DSO
        ".rept %[pad]               \n\t"
        "nop                        \n\t"
        ".endr                      \n\t"
        "dec  %[cnt]                \n\t"
        "brne 1b                    \n\t"
        : [in] "=&r" (in), [cnt] "=&d" (cnt), [val] "+r" (value)
        : [port] "I" (_SFR_IO_ADDR(BDM_PORT)), [pin] "I" (_SFR_IO_ADDR(BDM_PIN)),
          [bkpt] "I" (P_BKPT), [dsi] "I" (P_DSI), [dso] "I" (P_DSO), [pad] "i" (BDM_DELAY_CYCLES));
    BDM_DDR &= ~B_DSI;
    BDM_PORT &= ~B_DSI;
    bdm_response = ((uint32_t)status << 16) | in;
}

// Resync the serial interface to a frame boundary after an error.
static void bdm_clear()
{
    for (uint8_t i = 0; i < 4; i++) bdm_clk(BDM_NOP);
    uint8_t n = 64;
    while (n-- && bdm_bit(0)) ;
    n = 64;
    while (n-- && !bdm_bit(0)) ;
    for (uint8_t i = 0; i < 15; i++) bdm_bit(0);
}

// Clock `next` frames until a response that is not "not ready"; true if it is data.
static bool fetch(uint32_t *w, uint16_t next)
{
    uint8_t wait = ERR_COUNT;
    for (;;) {
        bdm_clk(next);
        if (bdm_response != RSP_NOTREADY || !--wait) break;
        bdm_retries++;
    }
    if (bdm_response >= RSP_NOTREADY) return false;
    *w = bdm_response;
    return true;
}

static bool bdm_read(uint32_t *result, uint16_t cmd, const uint32_t *addr)
{
    *result = 0;
    bdm_clk(cmd);
    if (bdm_response > RSP_NOTREADY) return false;   // response belongs to the previous command; only BERR/ILLEGAL matter
    if (addr) {
        bdm_clk(*addr >> 16);
        if (bdm_response > RSP_NOTREADY) return false;
        bdm_clk(*addr);
        if (bdm_response > RSP_NOTREADY) return false;
    }
    for (uint8_t w = (cmd & BDM_LONG) ? 2 : 1; w; w--) {
        uint32_t v;
        if (!fetch(&v, BDM_NOP)) return false;
        *result = (*result << 16) | v;
    }
    return true;
}

// Pipelined long-word dump: READ.L addr, then two frames per long: a NOP
// fetches the high word, the next DUMP.L fetches the low word and starts the
// next read. A frame's response is fixed when the frame starts, so the NOP must
// not start before the target has finished the read: a "not ready" costs a
// whole extra frame (~25 us), a short pause costs only itself. dump_gap grows
// by 1 us whenever a retry happens and settles at the target's real latency.
// out() gets the high and the low word separately, right after each frame, so
// a UART emitter can keep exactly two bytes in flight per 20 us frame instead
// of bursting four and stalling. Returns the number of longs delivered; on a
// BDM error the interface is resynced and the count is short.
uint16_t dump_longs(uint32_t addr, uint16_t n, void (*out)(uint16_t))
{
    uint16_t done = 0;
    if (!IN_BDM) return 0;
    bdm_clk(BDM_READ | BDM_LONG);
    if (bdm_response > RSP_NOTREADY) goto fail;
    bdm_clk(addr >> 16);
    if (bdm_response > RSP_NOTREADY) goto fail;
    bdm_clk(addr);
    if (bdm_response > RSP_NOTREADY) goto fail;
    for (; done < n; done++) {
        uint32_t hi, lo;
        uint16_t r = bdm_retries;
        for (uint8_t g = dump_gap; g; g--) _delay_us(1);
        if (!fetch(&hi, BDM_NOP)) goto fail;
        if (bdm_retries != r && dump_gap < 40) dump_gap++;
        out(hi);
        if (!fetch(&lo, done + 1 < n ? (BDM_DUMP | BDM_LONG) : BDM_NOP)) goto fail;
        out(lo);
    }
    return n;
fail:
    bdm_clear();
    return done;
}

static bool bdm_write(const uint32_t *addr, uint16_t cmd, uint32_t value)
{
    bdm_clk(cmd);
    if (bdm_response > RSP_NOTREADY) return false;
    if (addr) {
        bdm_clk(*addr >> 16);
        if (bdm_response > RSP_NOTREADY) return false;
        bdm_clk(*addr);
        if (bdm_response > RSP_NOTREADY) return false;
    }
    if (cmd & BDM_LONG) {
        bdm_clk(value >> 16);
        if (bdm_response > RSP_NOTREADY) return false;
    }
    bdm_clk(value);
    if (bdm_response > RSP_NOTREADY) return false;
    uint8_t wait = ERR_COUNT;
    do bdm_clk(BDM_NOP); while (bdm_response == RSP_NOTREADY && --wait);
    return bdm_response == RSP_CMDCMPLTE;
}

static bool wait_freeze(uint16_t ms);
uint32_t bdm_nop() { bdm_clk(BDM_NOP); return bdm_response; }

// Run from addr (0 = current PC) and wait up to ms for the target to come
// back into BDM (BGND instruction or breakpoint). FREEZE must then hold for
// 200 us: Just4Trionic notes T5 boards flicker it while the CPU runs.
// Returns D0 through *d0 (unreliable on some targets, see README).
uint8_t run_wait(uint32_t addr, uint16_t ms, uint32_t *d0)
{
    if (run_chip(addr) != TERM_OK) return TERM_ERR;
    uint32_t t = millis();
    while (IN_BDM && millis() - t < 5) ;          // FREEZE drops once it is running
    for (;;) {
        uint32_t used = millis() - t;
        if (used >= ms || !wait_freeze(ms - used)) return TERM_ERR;
        uint8_t stable = 0;
        while (IN_BDM && stable < 20) { delayMicroseconds(10); stable++; }
        if (stable == 20) break;
    }
    return adreg_read(d0, 0);
}

// wait up to ms for FREEZE, true if target entered background mode
static bool wait_freeze(uint16_t ms)
{
    uint32_t t = millis();
    while (!IN_BDM && millis() - t < ms) ;
    return IN_BDM;
}

void bdm_init()
{
    // everything hi-Z, no pullups on DSO/FREEZE (target drives them)
    BDM_DDR &= ~(B_BERR | B_BKPT | B_RESET | B_DSI | B_DSO | B_FREEZE);
    BDM_PORT &= ~(B_BERR | B_BKPT | B_RESET | B_DSI | B_DSO | B_FREEZE);
}

// BKPT stays a driven output while in BDM: released, the target pulls it high,
// which is a rising edge = a clock, and the frame alignment is lost. Same
// reason stop/restart/step leave it LOW after FREEZE: the first frame's rising
// edge must be the first clock the target sees.
void bkpt_low()  { BDM_PORT &= ~B_BKPT; BDM_DDR |= B_BKPT; }
void bkpt_high() { BDM_PORT |= B_BKPT;  BDM_DDR |= B_BKPT; }
static void bkpt_release() { BDM_DDR &= ~B_BKPT; BDM_PORT &= ~B_BKPT; }
// RESET is open-drain on the target: only ever drive low or release.
void reset_low()  { BDM_PORT &= ~B_RESET; BDM_DDR |= B_RESET; }
void reset_high() { BDM_DDR &= ~B_RESET; BDM_PORT &= ~B_RESET; }
void berr_low()   { BDM_PORT &= ~B_BERR; BDM_DDR |= B_BERR; }
void berr_high()  { BDM_PORT |= B_BERR;  BDM_DDR |= B_BERR; }
void berr_input() { BDM_DDR &= ~B_BERR;  BDM_PORT &= ~B_BERR; }

uint8_t stop_chip()
{
    bkpt_low();
    if (!wait_freeze(MCU_SETTLE_MS)) { bkpt_release(); return TERM_ERR; }
    return TERM_OK;
}

uint8_t reset_chip()
{
    bkpt_release();
    reset_low();
    delay(MCU_SETTLE_MS);
    reset_high();
    delay(MCU_SETTLE_MS);
    return IS_RUNNING ? TERM_OK : TERM_ERR;
}

// Reset with BKPT held low across the rising edge: BDM enabled at reset,
// target stops before the first instruction fetch.
uint8_t restart_chip()
{
    bkpt_low();
    reset_low();
    delay(25);
    reset_high();
    if (!wait_freeze(500)) { bkpt_release(); return TERM_ERR; }
    return TERM_OK;
}

uint8_t run_chip(uint32_t addr)
{
    if (!IN_BDM) return TERM_ERR;
    if (addr && sysreg_write(SREG_RPC, addr) != TERM_OK) return TERM_ERR;
    bdm_clk(BDM_GO);
    return TERM_OK;
}

uint8_t step_chip()
{
    if (!IN_BDM) return TERM_ERR;
    bdm_clk(BDM_GO);
    bkpt_low();
    delay(MCU_SETTLE_MS);
    if (!IN_BDM) { bkpt_release(); return TERM_ERR; }
    return TERM_OK;
}

static uint8_t rd(uint32_t *result, uint16_t cmd, const uint32_t *addr)
{
    if (!IN_BDM) return TERM_ERR;
    if (bdm_read(result, cmd, addr)) return TERM_OK;
    bdm_clear();
    return TERM_ERR;
}

static uint8_t wr(const uint32_t *addr, uint16_t cmd, uint32_t value)
{
    if (!IN_BDM) return TERM_ERR;
    if (bdm_write(addr, cmd, value)) return TERM_OK;
    bdm_clear();
    return TERM_ERR;
}

uint8_t mem_read(uint32_t *result, uint32_t addr, uint8_t size) { return rd(result, BDM_READ | size, &addr); }
uint8_t mem_dump(uint32_t *result, uint8_t size)                { return rd(result, BDM_DUMP | size, NULL); }
uint8_t mem_write(uint32_t addr, uint32_t value, uint8_t size)  { return wr(&addr, BDM_WRITE | size, value); }
uint8_t mem_fill(uint32_t value, uint8_t size)                  { return wr(NULL, BDM_FILL | size, value); }

// Note: on a Trionic 7 register reads come back stale in a way not yet
// understood (memory reads are exact). Do not rely on them for control flow.
uint8_t sysreg_read(uint32_t *result, uint8_t reg) { return rd(result, BDM_RSREG | (reg & 0xf), NULL); }
uint8_t sysreg_write(uint8_t reg, uint32_t value)  { return wr(NULL, BDM_WSREG | (reg & 0xf), value); }
uint8_t adreg_read(uint32_t *result, uint8_t reg)  { return rd(result, BDM_RDREG | (reg & 0xf), NULL); }
uint8_t adreg_write(uint8_t reg, uint32_t value)   { return wr(NULL, BDM_WRREG | (reg & 0xf), value); }
