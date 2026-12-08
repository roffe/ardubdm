// HCS12 (MC9S12, S12 BDM v4) single-wire background debug.
// Cable: BKGD on header pin 8 (DSI), RESET 7, VDD 9, GND 3/5, header pins 4
// (BKPT) and 6 (FREEZE) bridged. On v2/v3 boards U2's DIR is FREEZE, so the
// bridge lets PD5 turn U2 round: PD5 high drives BKGD from PD3, low listens.
#pragma once
#include <stdint.h>

uint16_t hc_sync();             // AVR cycles in the target's 128-cycle SYNC pulse, 0 = no answer
uint16_t hc_sync_len();         // last good sync, 0 = none
uint16_t hc_set_speed(uint16_t n); // timing for a SYNC length of n without asking the target, 0 = out of range
uint16_t hc_set_fixed(uint16_t n); // hc_set_speed, and the fallback whenever SYNC gets no answer
extern const char *hc_sync_fail; // why the last SYNC failed
extern uint16_t hc_sync_raw;     // the last SYNC pulse, good or not
uint8_t hc_reset_run();
uint8_t hc_reset_bdm();         // reset into special single-chip mode, halted in BDM
uint8_t hc_stop();
uint8_t hc_go();
uint8_t hc_trace();
uint8_t hc_read(uint16_t *v, uint16_t addr, bool word, bool bd);
uint8_t hc_write(uint16_t addr, uint16_t v, bool word, bool bd);
uint8_t hc_reg_read(uint16_t *v, uint8_t n);    // n = low nibble of the firmware command: 2 NEXT, 3 PC, 4 D, 5 X, 6 Y, 7 SP
uint8_t hc_reg_write(uint8_t n, uint16_t v);
uint8_t hc_dump(uint16_t addr, uint16_t len, void (*out)(uint8_t));
uint8_t hc_load(uint16_t addr, uint16_t len, int16_t (*in)());
