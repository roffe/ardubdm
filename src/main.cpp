// Serial front end. Wire protocol is the johnc "USB BDM v2.0" / Just4Trionic
// one: ASCII command terminated by CR (0x0d); reply text (if any) then one
// flag byte, 0x0d = ok, 0x07 = error. All numbers are hex, fixed width.
//
//  av              firmware version
//  as              pin status
//  ad              clock a NOP, print raw 17-bit response (diagnostics)
//  a1..a7          BKPT low/high, RESET low/high, BERR low/high/input
//  cS cR cs cb     stop / reset / restart (reset into BDM) / step
//  cr<addr8>       run from addr (00000000 = current PC)
//  cw<addr8>[<ms4>] run from addr, wait for BGND (2 s, or ms), print D0
//  mb mw ml <addr8>           read byte/word/long
//  mz mx mc                   dump next byte/word/long
//  mB<addr8><v2> mW<addr8><v4> mL<addr8><v8>   write
//  mf<v2> mF<v4> mM<v8>       fill next
//  mS<addr8><len4> + raw bytes   block write (binary follows the CR)
//  mD<addr8><len4>            block dump, replies len raw bytes then the flag
//  rr<n2> rW<n2><v8>          system register read/write (n = 00..0f)
//  ra<n2> rA<n2><v8>          D0-7 (00-07) / A0-7 (08-0f) read/write
//  rd                         display all registers
// HCS12 (hcs12.h for the cable), addresses and data 16 bit:
//  hy                         SYNC, prints the answer's length in AVR cycles (BDM clock = 16 MHz * 128 / n)
//  hs                         reset into special single-chip mode (halted in BDM), prints the SYNC length
//  hf<n4>                     timing for SYNC length n, used whenever SYNC gets no answer (SID: 03D1)
//  hR hS hg ht                reset and run / stop (BACKGROUND) / go / trace one instruction
//  hb hw hx <addr4>           read byte / word / BDM register byte
//  hB<addr4><v2> hW<addr4><v4> hX<addr4><v2>   write
//  ha<n1> hA<n1><v4>          CPU register read/write, n = 2 NEXT, 3 PC, 4 D, 5 X, 6 Y, 7 SP
//  hD<addr4><len4>            block dump, replies len raw bytes then the flag
//  hL<addr4><len4> + raw bytes  block write (binary follows the CR)
#include <Arduino.h>
#include "bdm.h"
#include "hcs12.h"

#define FW_VERSION "0107"
#define BAUD 1000000 // 16 MHz AVR divides this exactly. 2 Mbaud also divides exactly but the Nano USB bridge (CDC/ACM) drops bytes there
#define ADDON_BAUD 250000 // saabdiag expansion jack: its RS-232 driver is only specified to 250 kbps
#define P_ADDON 9 // v2 board pulls D9 low while the saabdiag jack powers it; floats high on v1 boards and bare Nanos
#define CMD_BUF_LEN 32
#define VREF_MV 5000 // ADC reference = Nano 5 V rail; measure it and adjust for an exact VDD reading
#define VDD_MIN_MV 4000 // below this a failed command blames target power (CPU32 needs 4.5 V; slack for the reference)
#define VDD_OFF_MV 1000 // below this the target is unpowered; 3.3 V targets sit well above it

static char cmd_buf[CMD_BUF_LEN];
static uint32_t dump_us; // firmware time spent in pipelined dumps since last `as`
static uint8_t cmd_len;
static char claimed_by; // group of the last command other than av/as, 0 if none since reset

static bool hex2int(uint32_t *val, const char *s, uint8_t len)
{
  *val = 0;
  for (; len; len--, s++)
  {
    char c = *s | 0x20;
    uint8_t n;
    if (c >= '0' && c <= '9')
      n = c - '0';
    else if (c >= 'a' && c <= 'f')
      n = c - 'a' + 10;
    else
      return false;
    *val = (*val << 4) | n;
  }
  return true;
}

static void print_hex(uint32_t v, uint8_t digits)
{
  for (int8_t i = digits - 1; i >= 0; i--)
  {
    uint8_t n = (v >> (i * 4)) & 0xf;
    Serial.write(n < 10 ? '0' + n : 'A' + n - 10);
  }
}

static void print_hexln(uint32_t v, uint8_t digits)
{
  print_hex(v, digits);
  Serial.print("\r\n");
}

// Takes the result by pointer on purpose: with a value argument the compiler
// may read it before the call that fills it in (argument evaluation order is
// unspecified, GCC on AVR goes right to left), and every single read then
// reports the previous command's value.
static uint8_t print_result(uint8_t ret, const uint32_t *v, uint8_t digits)
{
  if (ret == TERM_OK)
    print_hexln(*v, digits);
  return ret;
}

// A0 against the Nano's own 5 V rail; VREF_MV is the knob if that rail is off nominal
static uint16_t vdd_mv() { return (uint32_t)analogRead(A0) * VREF_MV / 1023; }

static void print_vdd()
{
  uint16_t mv = vdd_mv();
  Serial.print("VDD ");
  Serial.print(mv / 1000);
  Serial.write('.');
  if (mv % 1000 < 100)
    Serial.write('0');
  Serial.print(mv % 1000 / 10);
  Serial.print("V");
}

// Why a c/m/r command failed, most basic cause first (as BD32 does).
static void print_error()
{
  bool hc = cmd_buf[0] == 'h';
  if (hc || !IN_BDM)
  {
    if (vdd_mv() < VDD_MIN_MV)
    {
      Serial.print("err no target power, ");
      print_vdd();
    }
    else if (!(BDM_PIN & B_RESET))
      Serial.print("err target in reset");
    else if (hc && !hc_sync_len())
    {
      Serial.print("err no SYNC answer, ");
      Serial.print(hc_sync_fail);
      if (hc_sync_fail[0] == 'p')
      {
        Serial.write(' ');
        print_hex(hc_sync_raw, 4);
      }
    }
    else
      Serial.print("err not in BDM");
  }
  else if (bdm_last_response() == RSP_BERR)
    Serial.print("err bus error");
  else if (bdm_last_response() == RSP_NOTREADY)
    Serial.print("err not ready");
  else if (bdm_last_response() == RSP_ILLEGAL)
    Serial.print("err illegal command");
  else
  {
    Serial.print("err last response ");
    print_hex(bdm_last_response(), 5);
  }
  Serial.print("\r\n");
}

static uint8_t regs_display()
{
  uint32_t v;
  Serial.print(" D0-7");
  for (uint8_t i = 0; i < 8; i++)
  {
    if (adreg_read(&v, i) != TERM_OK)
      return TERM_ERR;
    Serial.write(' ');
    print_hex(v, 8);
  }
  Serial.print("\r\n A0-7");
  for (uint8_t i = 8; i < 16; i++)
  {
    if (adreg_read(&v, i) != TERM_OK)
      return TERM_ERR;
    Serial.write(' ');
    print_hex(v, 8);
  }
  static const char *const names[] = {"RPC", "PCC", "ATEMP", "FAR", "VBR", "SR", "USP", "SSP", "SFC", "DFC"};
  static const uint8_t ids[] = {SREG_RPC, SREG_PCC, SREG_ATEMP, SREG_FAR, SREG_VBR, SREG_SR, SREG_USP, SREG_SSP, SREG_SFC, SREG_DFC};
  for (uint8_t i = 0; i < sizeof(ids); i++)
  {
    if (sysreg_read(&v, ids[i]) != TERM_OK)
      return TERM_ERR;
    Serial.print("\r\n ");
    Serial.print(names[i]);
    Serial.write(' ');
    print_hex(v, 8);
  }
  Serial.print("\r\n");
  return TERM_OK;
}

// Block transfers stream straight through: no buffer, a BDM long access is much
// faster than 4 bytes at 115200 baud. Sizes follow alignment (long/word/byte),
// FILL/DUMP continue from the previous access. On a BDM error the remaining
// input is still drained (write) or padded with zeros (dump) so the byte count
// stays in sync with the host; the flag byte reports the error. Block dump has no
// size limit: the firmware sets the pace.
static uint8_t chunk(uint32_t addr, uint16_t len)
{
  return (addr & 1) ? 1 : len >= 4 ? 4
                      : len >= 2   ? 2
                                   : 1;
}

static uint8_t block_write(uint32_t addr, uint16_t len)
{
  // Serial is faster than BDM, so a block must fit the RX buffer; larger ones are drained and refused.
  bool first = true, ok = len <= SERIAL_RX_BUFFER_SIZE;
  uint8_t buf[4];
  while (len)
  {
    uint8_t n = chunk(addr, len);
    if (Serial.readBytes(buf, n) != n)
      return TERM_ERR;
    if (ok)
    {
      uint32_t v = 0;
      for (uint8_t i = 0; i < n; i++)
        v = (v << 8) | buf[i];
      uint8_t size = n == 4 ? BDM_LONG : n == 2 ? BDM_WORD
                                                : BDM_BYTE;
      ok = (first ? mem_write(addr, v, size) : mem_fill(v, size)) == TERM_OK;
    }
    first = false;
    addr += n;
    len -= n;
  }
  return ok ? TERM_OK : TERM_ERR;
}

// Raw UART writes: no ring buffer, no TX interrupt stalling the bit loop.
// Only safe once Serial's own buffer is drained (flush) and until the next Serial.write.
static void emit_byte(uint8_t b)
{
  while (!(UCSR0A & _BV(UDRE0)))
    ;
  UDR0 = b;
}
static void emit_word(uint16_t v)
{
  emit_byte(v >> 8);
  emit_byte(v);
}

static uint8_t block_read(uint32_t addr, uint16_t len)
{
  bool first = true, ok = true;
  uint16_t n = (addr & 1) ? 0 : len / 4; // aligned bulk goes through the pipelined dump
  if (n)
  {
    Serial.flush();
    uint32_t t = micros();
    uint16_t got = dump_longs(addr, n, emit_word);
    dump_us += micros() - t;
    for (uint16_t i = got; i < n; i++)
    {
      emit_word(0);
      emit_word(0);
    }
    ok = got == n;
    first = false;
    addr += 4UL * n;
    len -= 4 * n;
  }
  while (len)
  {
    uint8_t n = chunk(addr, len);
    uint8_t size = n == 4 ? BDM_LONG : n == 2 ? BDM_WORD
                                              : BDM_BYTE;
    uint32_t v = 0;
    if (ok)
      ok = (first ? mem_read(&v, addr, size) : mem_dump(&v, size)) == TERM_OK;
    if (!ok)
      v = 0;
    for (int8_t i = n - 1; i >= 0; i--)
      Serial.write((uint8_t)(v >> (8 * i)));
    first = false;
    addr += n;
    len -= n;
  }
  return ok ? TERM_OK : TERM_ERR;
}

static void serial_out(uint8_t b) { Serial.write(b); }

static int16_t serial_in()
{
  uint8_t b;
  return Serial.readBytes(&b, 1) == 1 ? b : -1;
}

static uint8_t hcs12(char cmd, const char *arg, uint8_t alen)
{
  uint32_t addr = 0, val = 0, n = 0;
  uint16_t v;
  if (strchr("bwxBWXDL", cmd))
  {
    if (alen < 4 || !hex2int(&addr, arg, 4))
      return TERM_ERR;
    arg += 4;
    alen -= 4;
  }
  switch (cmd)
  {
  case 'y':
  case 's':
    if (alen || (cmd == 's' ? hc_reset_bdm() != TERM_OK : !hc_sync()))
      return TERM_ERR;
    print_hexln(hc_sync_len(), 4);
    return TERM_OK;
  case 'f':
    return (alen == 4 && hex2int(&val, arg, 4) && hc_set_fixed(val)) ? TERM_OK : TERM_ERR;
  case 'R':
    return alen ? TERM_ERR : hc_reset_run();
  case 'S':
    return alen ? TERM_ERR : hc_stop();
  case 'g':
    return alen ? TERM_ERR : hc_go();
  case 't':
    return alen ? TERM_ERR : hc_trace();
  case 'b':
  case 'w':
  case 'x':
    if (alen || hc_read(&v, addr, cmd == 'w', cmd == 'x') != TERM_OK)
      return TERM_ERR;
    print_hexln(v, cmd == 'w' ? 4 : 2);
    return TERM_OK;
  case 'B':
  case 'W':
  case 'X':
    n = cmd == 'W' ? 4 : 2;
    return (alen == n && hex2int(&val, arg, n)) ? hc_write(addr, val, cmd == 'W', cmd == 'X') : TERM_ERR;
  case 'a':
    if (alen != 1 || !hex2int(&n, arg, 1) || hc_reg_read(&v, n) != TERM_OK)
      return TERM_ERR;
    print_hexln(v, 4);
    return TERM_OK;
  case 'A':
    return (alen == 5 && hex2int(&n, arg, 1) && hex2int(&val, arg + 1, 4)) ? hc_reg_write(n, val) : TERM_ERR;
  case 'D':
  case 'L':
    if (alen != 4 || !hex2int(&val, arg, 4))
      return TERM_ERR;
    if (cmd == 'D')
      return hc_dump(addr, val, serial_out);
    if (val <= SERIAL_RX_BUFFER_SIZE)
      return hc_load(addr, val, serial_in);
    while (val-- && serial_in() >= 0) // serial outruns BDM, a block must fit the RX buffer
      ;
    return TERM_ERR;
  }
  return TERM_ERR;
}

static uint8_t execute()
{
  char grp = cmd_buf[0], cmd = cmd_buf[1];
  uint32_t addr = 0, val = 0, res;
  const char *arg = cmd_buf + 2;
  uint8_t alen = cmd_len - 2;

  if (grp != 'a' || !strchr("vs", cmd))
    claimed_by = grp;
  switch (grp)
  {
  case 'a':
    if (alen)
      return TERM_ERR;
    switch (cmd)
    {
    case 'v':
      Serial.print(FW_VERSION "\r\n");
      return TERM_OK;
    case 's':
    {
      print_vdd();
      Serial.print(", FREEZE ");
      Serial.print(IN_BDM ? 1 : 0);
      Serial.print(", RESET ");
      Serial.print((BDM_PIN & B_RESET) ? 1 : 0);
      Serial.print(", BKPT ");
      Serial.print((BDM_PIN & B_BKPT) ? 1 : 0);
      Serial.print(", DSO ");
      Serial.print((BDM_PIN & B_DSO) ? 1 : 0);
      Serial.print(", GAP ");
      Serial.print(dump_gap);
      Serial.print(", RETRIES ");
      Serial.print(bdm_retries);
      bdm_retries = 0;
      Serial.print(", DUMPUS "); Serial.print(dump_us); dump_us = 0;
      Serial.print("\r\n");
      return TERM_OK;
    }
    case 'd':
      if (!IN_BDM)
        return TERM_ERR;
      print_hexln(bdm_nop(), 5);
      return TERM_OK;
    case '1':
      bkpt_low();
      return TERM_OK;
    case '2':
      bkpt_high();
      return TERM_OK;
    case '3':
      reset_low();
      return TERM_OK;
    case '4':
      reset_high();
      return TERM_OK;
    case '5':
      berr_low();
      return TERM_OK;
    case '6':
      berr_high();
      return TERM_OK;
    case '7':
      berr_input();
      return TERM_OK;
    }
    break;

  case 'c':
    switch (cmd)
    {
    case 'S':
      return stop_chip();
    case 'R':
      return reset_chip();
    case 's':
      return restart_chip();
    case 'b':
      return step_chip();
    case 'r':
      return (alen == 8 && hex2int(&addr, arg, 8)) ? run_chip(addr) : TERM_ERR;
    case 'w':
      val = 2000;
      if ((alen != 8 && alen != 12) || !hex2int(&addr, arg, 8) || (alen == 12 && !hex2int(&val, arg + 8, 4)))
        return TERM_ERR;
      return print_result(run_wait(addr, val, &res), &res, 8);
    }
    break;

  case 'm':
  {
    // commands taking an address
    if (strchr("bwlBWLSD", cmd))
    {
      if (alen < 8 || !hex2int(&addr, arg, 8))
        return TERM_ERR;
      arg += 8;
      alen -= 8;
    }
    uint8_t size = strchr("bzBf", cmd) ? BDM_BYTE : strchr("wxWF", cmd) ? BDM_WORD
                                                                        : BDM_LONG;
    uint8_t digits = size == BDM_BYTE ? 2 : size == BDM_WORD ? 4
                                                             : 8;
    switch (cmd)
    {
    case 'b':
    case 'w':
    case 'l':
      return alen ? TERM_ERR : print_result(mem_read(&res, addr, size), &res, digits);
    case 'z':
    case 'x':
    case 'c':
      return alen ? TERM_ERR : print_result(mem_dump(&res, size), &res, digits);
    case 'B':
    case 'W':
    case 'L':
      return (alen == digits && hex2int(&val, arg, digits)) ? mem_write(addr, val, size) : TERM_ERR;
    case 'f':
    case 'F':
    case 'M':
      return (alen == digits && hex2int(&val, arg, digits)) ? mem_fill(val, size) : TERM_ERR;
    case 'S':
    case 'D':
      if (alen != 4 || !hex2int(&val, arg, 4))
        return TERM_ERR;
      return cmd == 'S' ? block_write(addr, val) : block_read(addr, val);
    }
    break;
  }

  case 'r':
    if (cmd == 'd')
      return alen ? TERM_ERR : regs_display();
    if (alen < 2 || !hex2int(&addr, arg, 2))
      return TERM_ERR;
    if (alen == 10 && !hex2int(&val, arg + 2, 8))
      return TERM_ERR;
    switch (cmd)
    {
    case 'r':
      return alen == 2 ? print_result(sysreg_read(&res, addr), &res, 8) : TERM_ERR;
    case 'a':
      return alen == 2 ? print_result(adreg_read(&res, addr), &res, 8) : TERM_ERR;
    case 'W':
      return alen == 10 ? sysreg_write(addr, val) : TERM_ERR;
    case 'A':
      return alen == 10 ? adreg_write(addr, val) : TERM_ERR;
    }
    break;

  case 'h':
    return hcs12(cmd, arg, alen);
  }
  return TERM_ERR;
}

void setup()
{
  pinMode(P_ADDON, INPUT_PULLUP);
  Serial.begin(digitalRead(P_ADDON) ? BAUD : ADDON_BAUD);
  Serial.setTimeout(1000); // block write: give up if the host stalls
  bdm_init();
}

void loop()
{
  // A CPU32 session leaves BKPT low, so when the target resets on its own (power
  // off, brown-out) or its power is gone (cable moved to another ECU), let go of
  // the lines or it comes back halted. Only a falling RESET counts: one still low
  // after a3/a4 must keep BKPT low. The HCS12 plug wants BKPT low, so that stays.
  static bool reset_was_high;
  bool reset_high = BDM_PIN & B_RESET;
  bool reset_fell = reset_was_high && !reset_high && !(BDM_DDR & B_RESET);
  reset_was_high = reset_high;
  if (claimed_by && claimed_by != 'h')
  {
    static uint32_t vdd_ms;
    if (reset_fell)
      bdm_init();
    else if (millis() - vdd_ms >= 10)
    {
      vdd_ms = millis();
      if (vdd_mv() < VDD_OFF_MV)
        bdm_init();
    }
  }
  // With the HCS12 plug FREEZE is BKPT, which R1 holds high, and U2 then pins
  // BKGD low: an S12 reset would come up halted. A running CPU32 has FREEZE low,
  // but it can blip high while the target powers up, and that catches it too.
  if (!claimed_by && IN_BDM)
    bkpt_low();
  if (!Serial.available())
    return;
  char c = Serial.read();
  if (c == '\r')
  {
    cmd_buf[cmd_len] = 0;
    uint8_t ret = cmd_len >= 2 ? execute() : TERM_ERR;
    // say why, except after block transfers where the byte count is the contract
    if (ret != TERM_OK && strchr("cmrh", cmd_buf[0]) && !strchr(cmd_buf[0] == 'm' ? "SD" : cmd_buf[0] == 'h' ? "DL" : "", cmd_buf[1]))
      print_error();
    Serial.write(ret);
    cmd_len = 0;
  }
  else if (c != '\n' && cmd_len < CMD_BUF_LEN - 1)
  {
    cmd_buf[cmd_len++] = c;
  }
}
