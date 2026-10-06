// CPU32 (MC68332/68376 etc.) background debug mode driver for ATmega328PB.
// Bit-banged over direct PORTD access. Protocol per Motorola CPU32RM sec. 7,
// sequences ported from Just4Trionic (Sophie Dexter / Janis Silins) and bdmtoy.
#pragma once
#include <stdint.h>

// Wiring: 10-pin CPU32 BDM header -> Arduino pin (all PORTD so one port does it)
//   pin 2  BERR        -> D6 (PD6)
//   pin 4  BKPT/DSCLK  -> D5 (PD5)
//   pin 6  FREEZE      -> D4 (PD4)
//   pin 7  RESET       -> D7 (PD7)
//   pin 8  DSI         -> D3 (PD3)   (IFETCH/DSI, data to target)
//   pin 10 DSO         -> D2 (PD2)   (IPIPE/DSO, data from target)
// Order chosen so the PCB routes crossing-free to the header (see kicad/).
//   pin 1  DS          -> D8 (PB0)   input, unused by CPU32 BDM, wired for other targets
//   pin 9  VDD         -> A0 (PC0)   analog input, target voltage shown by `as`
//   pin 3/5 GND
#define BDM_PORT PORTD
#define BDM_PIN  PIND
#define BDM_DDR  DDRD
#define P_DSO    2
#define P_DSI    3
#define P_FREEZE 4
#define P_BKPT   5
#define P_BERR   6
#define P_RESET  7
#define B_DSO    _BV(P_DSO)
#define B_DSI    _BV(P_DSI)
#define B_FREEZE _BV(P_FREEZE)
#define B_BKPT   _BV(P_BKPT)
#define B_BERR   _BV(P_BERR)
#define B_RESET  _BV(P_RESET)

// Return flags, same bytes the johnc/Just4Trionic host tools expect.
#define TERM_OK  13
#define TERM_ERR 7

// 17-bit responses: bit16 = status bit from DSO
#define RSP_CMDCMPLTE 0x0000ffffUL
#define RSP_NOTREADY  0x00010000UL
#define RSP_BERR      0x00010001UL
#define RSP_ILLEGAL   0x0001ffffUL

// BDM command words
#define BDM_NOP   0x0000
#define BDM_GO    0x0c00
#define BDM_WRITE 0x1800
#define BDM_READ  0x1900
#define BDM_FILL  0x1c00
#define BDM_DUMP  0x1d00
#define BDM_WRREG 0x2080  // + reg (0-7 = D0-D7, 8-15 = A0-A7)
#define BDM_RDREG 0x2180
#define BDM_WSREG 0x2480  // + sysreg
#define BDM_RSREG 0x2580
#define BDM_RST   0x0400

// operand size, OR into READ/WRITE/DUMP/FILL
#define BDM_BYTE 0x00
#define BDM_WORD 0x40
#define BDM_LONG 0x80

// system registers
#define SREG_RPC 0x0
#define SREG_PCC 0x1
#define SREG_ATEMP 0x8
#define SREG_FAR 0x9
#define SREG_VBR 0xa
#define SREG_SR 0xb
#define SREG_USP 0xc
#define SREG_SSP 0xd
#define SREG_SFC 0xe
#define SREG_DFC 0xf

#define IN_BDM (BDM_PIN & B_FREEZE)
#define IS_RUNNING ((BDM_PIN & B_RESET) && !IN_BDM)

void bdm_init();
uint32_t bdm_last_response();   // raw 17-bit response of the last frame, for diagnostics
uint32_t bdm_nop();             // clock a NOP frame and return its raw response
extern uint16_t bdm_retries;    // "not ready" frames seen, diagnostics, clear at will
extern uint8_t dump_gap;        // learned pause (us) before fetching in the pipelined dump

// target control
uint8_t stop_chip();
uint8_t reset_chip();
uint8_t restart_chip();
uint8_t run_chip(uint32_t addr);
uint8_t step_chip();
uint8_t run_wait(uint32_t addr, uint16_t ms, uint32_t *d0);   // GO, wait for BGND/FREEZE, read D0
void bkpt_low();
void bkpt_high();
void reset_low();
void reset_high();
void berr_low();
void berr_high();
void berr_input();

// memory. size = BDM_BYTE/WORD/LONG. dump/fill continue from the last read/write address.
uint8_t mem_read(uint32_t *result, uint32_t addr, uint8_t size);
uint8_t mem_dump(uint32_t *result, uint8_t size);
uint8_t mem_write(uint32_t addr, uint32_t value, uint8_t size);
uint8_t mem_fill(uint32_t value, uint8_t size);
// pipelined dump of n longs from addr (even), delivered one at a time to out(); returns longs delivered
uint16_t dump_longs(uint32_t addr, uint16_t n, void (*out)(uint16_t));   // out() called with high then low word

// registers
uint8_t sysreg_read(uint32_t *result, uint8_t reg);
uint8_t sysreg_write(uint8_t reg, uint32_t value);
uint8_t adreg_read(uint32_t *result, uint8_t reg);
uint8_t adreg_write(uint8_t reg, uint32_t value);
