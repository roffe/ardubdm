#!/usr/bin/env python3
"""ArduBDM v2: ATmega328P on the board, CPU32 BDM header behind isolating translators, saabdiag expansion jack.
A saabdiag addon: powered and driven through the 3.5 mm jack, no USB. Flashed through the ISP holes (J3).

  python3 tools/gen.py --no-route     schematic + placed, unrouted board
  python3 tools/gen.py                + the stored routing (kicad_v2/ardubdm.routes.json) put back, DRC
  env REROUTE=1 python3 tools/gen.py  autoroute again (freerouting jar from FREEROUTING) and close the leftovers
  ... --fab                           also gerbers, drill, JLC BOM and CPL in kicad_v2/fab/

Coordinates in mm, top view, jack mouth on the left edge, BDM box header at the right end like v1. Every part on top.
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kigen as K, finish
from kigen import P, block, board, FLAG

K.LIB = 'ardubdm'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'kicad_v2')
FPLIB = os.path.join(OUT, K.LIB + '.pretty')
FREEROUTING = os.environ.get('FREEROUTING', '/home/roffe/OneDrive/J2534/freerouting-2.4.1.jar')

X0, Y0, X1, Y1 = 0.0, 0.0, 53.5, 22.6
YM = (Y0 + Y1) / 2

def jack_footprint():
    """XKB PJ-320A, 3.5 mm 4 pole jack with through-hole tabs, as on the saabdiag. Barrel along x, mouth at -x: the body
    starts at x = -6.35, the nose ends at -8.35. Origin 4.75 mm behind the front peg. Pads are named like the pins of
    KiCad's AudioJack4."""
    tab = '  (pad "%s" thru_hole oval (at %.2f %.2f) (size 2.2 1.2) (drill oval 1.6 0.6) (layers "*.Cu" "*.Mask")%s)'
    pads = [tab % ('R2', -3.15, -2.4, ''), tab % ('R1', -0.15, -2.4, ''), tab % ('T', 3.85, -2.4, ''), tab % ('S', 4.85, 2.4, ' (zone_connect 1)')]
    pads += ['  (pad "" np_thru_hole circle (at %.2f 0) (size 1.2 1.2) (drill 1.2) (layers "*.Cu" "*.Mask"))' % x for x in (-4.75, 2.25)]
    return '''(footprint "Jack_3.5mm_XKB_PJ-320A_Horizontal" (version 20240108) (generator "gen") (layer "F.Cu")
  (descr "XKB PJ-320A 3.5 mm 4 pole jack, through-hole, horizontal. Tabs in 1.6 x 0.6 mm plated slots, pegs in 1.2 mm holes, body 12.2 x 6.1 x 5.0 mm with a 2 mm nose.")
  (tags "audio jack 3.5mm TRRS through hole")
  (attr through_hole)
  (fp_text reference "REF**" (at 0 0) (layer "F.Fab") (effects (font (size 0.8 0.8) (thickness 0.12))))
  (fp_text value "PJ-320A" (at 0 4.3) (layer "F.Fab") (effects (font (size 1 1) (thickness 0.15))))
  (fp_rect (start -6.35 -3.05) (end 5.85 3.05) (stroke (width 0.1) (type default)) (fill none) (layer "F.Fab"))
  (fp_rect (start -8.35 -2.5) (end -6.35 2.5) (stroke (width 0.1) (type default)) (fill none) (layer "F.Fab"))
  (fp_line (start -5.6 -3.3) (end 5.85 -3.3) (stroke (width 0.12) (type default)) (layer "F.SilkS"))
  (fp_line (start -5.6 3.3) (end 5.85 3.3) (stroke (width 0.12) (type default)) (layer "F.SilkS"))
  (fp_rect (start -8.6 -3.55) (end 6.2 3.55) (stroke (width 0.05) (type default)) (fill none) (layer "F.CrtYd"))
%s
)''' % '\n'.join(pads)

K.custom('2N7002', K.flat_block('Transistor_FET', '2N7002'))     # derived in the KiCad library; a flat project copy keeps ERC quiet
K.power('GND', 'power:GND'); K.power('+5V', 'power:+5V'); K.power('VDD', 'power:VDD')

R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'
RLC = {'100R': 'C22775', '1k': 'C21190', '2.2k': 'C4190', '10k': 'C25804', '47k': 'C25819', '100k': 'C25803', '1M': 'C22935'}
CLC = {'100nF': 'C14663', '12pF': 'C38523', '10uF': 'C19702'}
def R(v, a, b, **kw): return P('Device:R', v, {'1': a, '2': b}, R0603, lcsc=RLC[v], **kw)
def C(v, a, b='GND', **kw): return P('Device:C', v, {'1': a, '2': b}, C0603, lcsc=CLC[v], **kw)
def FET(g, d, s='GND', **kw): return P(K.LIB + ':2N7002', '2N7002', {'G': g, 'D': d, 'S': s}, 'Package_TO_SOT_SMD:SOT-23', lcsc='C8545', **kw)
def T45(a, b, dirn, **kw):
    return P('Logic_LevelTranslator:SN74LVC1T45DBV', 'SN74LVC1T45', {'VCCA': '+5V', 'VCCB': 'VDD', 'GND': 'GND', 'A': a, 'B': b, 'DIR': dirn},
             lcsc='C7843', mpn='SN74LVC1T45DBVR', **kw)

main = board('main', 'ardubdm', 'ArduBDM v2: ATmega328P, isolated CPU32 BDM front end, saabdiag expansion jack', (X0, Y0, X1, Y1), layers=2,
             power_class=['GND', '+5V', 'VDD', 'VJACK'],
             pours=[('F.Cu', 'GND', (X0, Y0, X1, Y1)), ('B.Cu', 'GND', (X0, Y0, X1, Y1))],
             texts=[('ArduBDM v2', 26.0, YM, 'B.SilkS', 2.0), ('ISP', 11.8, 18.7, 'F.SilkS', 0.8)],
             notes=['Every BDM line goes through a dual supply translator (VCCA = 5 V from the jack, VCCB = target VDD on header pin 9). With either supply at 0 V both its ports are high impedance: the adapter cannot feed an ECU that is off and an ECU cannot feed the adapter.',
                    'DSI turns round with FREEZE: driven only while the target is in BDM, released for IFETCH when it runs. BKPT is always driven, high while the MCU resets or is unprogrammed (R1).',
                    'DS (1) and BERR (2) are not connected: no CPU32 BDM tool uses them.',
                    'J2 to the saabdiag 3.5 mm jack with a straight 4 pole cable: T (tip) TTL out into its RS-232 receiver (saabdiag sets RXINV), R1 (ring) its RS-232 driver into a FET inverter on PD0, R2 (ring 2) its switched 5 V, S (sleeve) ground. PB1 is tied low, which makes the firmware run the UART at 250 kbaud.',
                    'J3 is AVR ISP (not fitted). Fuses: lfuse 0xFF, hfuse 0xD9, efuse 0xFD (16 MHz crystal, no bootloader, BOD 2.7 V).'])

block('mcu', 'ATmega328P, 16 MHz, ISP')
# turned 180: PD2-PD7 face the translators on the right, PD0/PD1 and RESET the jack side on the left
MX = 20.6
P('MCU_Microchip_ATmega:ATmega328P-A', 'ATmega328P-AU', {'VCC': '+5V', 'AVCC': '+5V', 'GND': 'GND', 'AREF': 'AREF', 'XTAL1/PB6': 'XT1', 'XTAL2/PB7': 'XT2',
  'PD0': 'RXD', 'PD1': 'TXD', 'PD2': 'DSO_A', 'PD3': 'DSI_D3', 'PD4': 'FREEZE_A', 'PD5': 'BKPT_A', 'PD7': 'RESET_A', 'PB1': 'GND',
  'PB3': 'MOSI', 'PB4': 'MISO', 'PB5': 'SCK', 'PC0': 'VSENSE', '~{RESET}/PC6': 'NRST'}, lcsc='C14877', mpn='ATMEGA328P-AU', ref='U5', rot=180, at=(MX, YM))
C('100nF', '+5V', ref='C10', rot=90, at=(27.2, 12.9)); C('100nF', '+5V', ref='C11', rot=90, at=(27.2, 16.1))
C('100nF', '+5V', ref='C15', rot=90, at=(14.3, 7.6)); C('100nF', 'AREF', ref='C16', rot=90, at=(14.3, 11.0))
P('Device:Crystal_GND24', '16MHz', {'1': 'XT1', '3': 'XT2', '2': 'GND', '4': 'GND'}, 'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm', lcsc='C13738',
  mpn='X322516MLB4SI', ref='Y1', rot=90, at=(27.7, 8.9))
C('12pF', 'XT1', ref='C12', at=(27.7, 5.6)); C('12pF', 'XT2', ref='C13', at=(27.7, 4.0))   # 9 pF crystal: 2 x (9 - about 3 pF of pins and board)
R('10k', 'NRST', '+5V', ref='R16', at=(21.0, 18.5))
P('Connector_Generic:Conn_02x03_Odd_Even', 'ISP', {'1': 'MISO', '2': '+5V', '3': 'SCK', '4': 'MOSI', '5': 'NRST', '6': 'GND'},
  'Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical', ref='J3', rot=90, at=(6.5, 18.7))
FLAG('GND'); FLAG('+5V'); FLAG('VDD')

# vertical box header on the right like v1: pin 1 top left, the signals on the outer column
block('bdm', 'BDM header and front end: SN74LVC1T45, A = 5 V, B = target VDD')
P('Connector_Generic:Conn_02x05_Odd_Even', 'BDM', {'3': 'GND', '4': 'BKPT', '5': 'GND', '6': 'FREEZE', '7': 'RESET', '8': 'DSI', '9': 'VDD', '10': 'DSO'},
  'Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical', lcsc='C2977596', mpn='ZHOURI DC3-2.54-10PAS', ref='J1', at=(X1 - 8.24, YM - 5.08), origin=True)
UX, UY = 37.2, (2.8, 8.4, 14.0, 19.6)
T45('BKPT_A', 'BKPT_B', '+5V', ref='U1', at=(UX, UY[0]))
T45('FREEZE_A', 'FREEZE', 'GND', ref='U3', at=(UX, UY[1]))
T45('DSI_A', 'DSI_B', 'FREEZE_A', ref='U2', at=(UX, UY[2]))
T45('DSO_A', 'DSO', 'GND', ref='U4', at=(UX, UY[3]))
for i, y in enumerate(UY):
    C('100nF', '+5V', ref='C%d' % (2 * i + 1), rot=90, at=(UX - 3.1, y))
    C('100nF', 'VDD', ref='C%d' % (2 * i + 2), rot=90, at=(UX + 3.1, y))
R('100R', 'BKPT_B', 'BKPT', ref='R2', at=(UX, 5.6))
R('100k', 'VDD', 'GND', ref='R10', at=(UX, 11.2))                        # VCCB at 0 V with no ribbon in
R('100R', 'DSI_B', 'DSI', ref='R6', at=(UX, 16.8))
AX = 31.6       # A side resistors in a column between the MCU and the translators
R('10k', 'BKPT_A', '+5V', ref='R1', at=(AX, 2.8))                        # BKPT high while the MCU is in reset or blank
R('100k', 'FREEZE_A', 'GND', ref='R7', at=(AX, 8.4))
R('1k', 'DSI_D3', 'DSI_A', ref='R4', at=(AX, 13.2))                      # harmless if a frame is clocked while the target runs
R('100k', 'DSI_A', 'GND', ref='R5', at=(AX, 15.6))
R('100k', 'DSO_A', 'GND', ref='R8', at=(AX, 19.6))
FET('+5V', 'RESET', 'RESET_A', ref='Q1', at=(17.0, 19.4))                # gate on 5 V: PD7 low pulls RESET low, the ECU's own resets read back through the body diode
R('47k', 'RESET_A', '+5V', ref='R9', at=(24.9, 18.5))
R('10k', 'BKPT', 'VDD', ref='R3', at=(17.0, 2.0))                        # BKPT high with the adapter unpowered
R('1M', 'VDD', 'VSENSE', ref='R11', at=(20.6, 2.0))                      # PC0 reads VDD 1:1, a few uA into an unpowered MCU
C('100nF', 'VSENSE', ref='C9', rot=90, at=(14.3, 14.4))

# jack on the left edge, its tabs face up: the parts that hang on them sit above it, the ISP holes below
block('jack', 'saabdiag expansion jack: TTL out, RS-232 in, 5 V in')
P('Connector_Audio:AudioJack4', 'PJ-320A', {'T': 'JACK_T', 'R1': 'JACK_R', 'R2': 'VJACK', 'S': 'GND'}, K.LIB + ':Jack_3.5mm_XKB_PJ-320A_Horizontal',
  lcsc='C2884926', mpn='XKB PJ-320A', ref='J2', at=(X0 + 6.55, YM), origin=True, edge=True)     # body 0.2 mm inside the edge, the nose 1.8 mm out
P('Device:D_Schottky', 'B5819W', {'A': 'VJACK', 'K': '+5V'}, 'Diode_SMD:D_SOD-123', lcsc='C8598', ref='D1', at=(2.9, 5.7))   # ring 2 is an output on the saabdiag
C('10uF', '+5V', ref='C14', at=(2.9, 2.0))
R('1k', 'TXD', 'JACK_T', ref='R12', at=(10.6, 5.9))                      # limits what a plug wiping past the contacts can do to PD1
R('2.2k', 'JACK_R', 'RX_G', ref='R13', at=(7.2, 5.9))
R('100k', 'RX_G', 'GND', ref='R14', at=(7.2, 3.0))
R('10k', 'RXD', '+5V', ref='R17', at=(7.2, 1.0))
FET('RX_G', 'RXD', ref='Q2', at=(10.9, 2.4))                              # RS-232 space (+5 V) pulls PD0 low, mark (-5 V) or nothing leaves it high

def check_design():
    use = {}
    for p in main.parts:
        for pin in p['pins']:
            n = K.pin_net(p, pin)
            if n: use.setdefault(n, set()).add((p['ref'], pin['number']))
    single = sorted(n for n, u in use.items() if len(u) < 2)
    assert not single, 'nets with one pin: %s' % single

if __name__ == '__main__':
    check_design()
    os.makedirs(FPLIB, exist_ok=True)
    open(os.path.join(FPLIB, 'Jack_3.5mm_XKB_PJ-320A_Horizontal.kicad_mod'), 'w').write(jack_footprint())
    K.write_schematic(main, OUT)
    open(os.path.join(OUT, 'fp-lib-table'), 'w').write('(fp_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.pretty")(options "")(descr "Project footprints"))\n)\n' % (K.LIB, K.LIB))
    routes = os.path.join(OUT, main.proj + '.routes.json')
    fresh = not os.path.exists(routes) or os.environ.get('REROUTE') in ('1', 'local')
    route = '--no-route' not in sys.argv
    path = K.build_pcb(main, OUT, FPLIB, route=route, freerouting=FREEROUTING, passes=os.environ.get('ROUTE_PASSES', '30'), routes=routes)
    if route:
        if fresh:
            finish.finish(path, main)
            finish.merge_close_vias(path)
            while subprocess.run([sys.executable, finish.__file__, 'drop_dangling', path]).returncode == 3: pass
            K.save_routes(path, routes); K.add_pours(main, path)
        K.drc(path)
        if '--fab' in sys.argv:
            cf = os.path.join(HERE, 'jlc_corrections.json')
            K.fab(main, path, os.path.join(OUT, 'fab'), json.load(open(cf)) if os.path.exists(cf) else None)
