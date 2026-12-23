#!/usr/bin/env python3
"""ArduBDM v3: v2's ATmega328P and CPU32 BDM front end, with USB-C and a CH343P USB-UART on the board instead of the saabdiag jack.
Powered from USB. DTR resets the MCU like a Nano, so an optiboot bootloader takes firmware updates over USB (bdmtool, avrdude).

  python3 tools/gen_v3.py --no-route     schematic + placed, unrouted board
  python3 tools/gen_v3.py                + the stored routing (kicad_v3/ardubdm.routes.json) put back, DRC
  env REROUTE=1 python3 tools/gen_v3.py  autoroute again (freerouting jar from FREEROUTING) and close the leftovers
  ... --fab                              also gerbers, drill, JLC BOM and CPL in kicad_v3/fab/

Coordinates in mm, top view, USB-C mouth on the left edge, BDM box header at the right end. Every part on top.
The MCU and BDM blocks are v2's, moved DX to the right.
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kigen as K, finish
from kigen import P, block, board, FLAG

K.LIB = 'ardubdm'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'kicad_v3')
FPLIB = os.path.join(OUT, K.LIB + '.pretty')
FREEROUTING = os.environ.get('FREEROUTING', '/home/roffe/OneDrive/J2534/freerouting-2.4.1.jar')

DX = 12.0
X0, Y0, X1, Y1 = 0.0, 0.0, 53.5 + DX, 22.6
YM = (Y0 + Y1) / 2

K.custom('2N7002', K.flat_block('Transistor_FET', '2N7002'))
K.power('GND', 'power:GND'); K.power('+5V', 'power:+5V'); K.power('VDD', 'power:VDD')

R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'
RLC = {'100R': 'C22775', '1k': 'C21190', '5.1k': 'C23186', '10k': 'C25804', '47k': 'C25819', '100k': 'C25803', '1M': 'C22935'}
CLC = {'100nF': 'C14663', '12pF': 'C38523', '10uF': 'C19702'}
def R(v, a, b, **kw): return P('Device:R', v, {'1': a, '2': b}, R0603, lcsc=RLC[v], **kw)
def C(v, a, b='GND', **kw): return P('Device:C', v, {'1': a, '2': b}, C0603, lcsc=CLC[v], **kw)
def FET(g, d, s='GND', **kw): return P(K.LIB + ':2N7002', '2N7002', {'G': g, 'D': d, 'S': s}, 'Package_TO_SOT_SMD:SOT-23', lcsc='C8545', **kw)
def T45(a, b, dirn, **kw):
    return P('Logic_LevelTranslator:SN74LVC1T45DBV', 'SN74LVC1T45', {'VCCA': '+5V', 'VCCB': 'VDD', 'GND': 'GND', 'A': a, 'B': b, 'DIR': dirn},
             lcsc='C7843', mpn='SN74LVC1T45DBVR', **kw)
def LED(colour, a, k, **kw):
    fp, lcsc = {'green': ('LED_SMD:LED_0805_2012Metric', 'C2297'), 'red': ('LED_SMD:LED_0603_1608Metric', 'C2286')}[colour]
    return P('Device:LED', colour, {'A': a, 'K': k}, fp, lcsc=lcsc, **kw)
def S(x, y): return (x + DX, y)

main = board('main', 'ardubdm', 'ArduBDM v3: ATmega328P, isolated CPU32 BDM front end, USB-C', (X0, Y0, X1, Y1), layers=2,
             power_class=['GND', '+5V', 'VDD'], tight=(0.15, 0.5, 0.3),
             pours=[('F.Cu', 'GND', (X0, Y0, X1, Y1)), ('B.Cu', 'GND', (X0, Y0, X1, Y1))],
             texts=[('ArduBDM v3 rev C', (X0 + X1) / 2, YM, 'B.SilkS', 2.0)],
             notes=['Every BDM line goes through a dual supply translator (VCCA = 5 V from USB, VCCB = target VDD on header pin 9). With either supply at 0 V both its ports are high impedance: the adapter cannot feed an ECU that is off and an ECU cannot feed the adapter.',
                    'DSI turns round with FREEZE: driven only while the target is in BDM, released for IFETCH when it runs. BKPT is always driven, high while the MCU resets or is unprogrammed (R1).',
                    'DS (1) and BERR (2) are not connected: no CPU32 BDM tool uses them.',
                    'USB: CH343P, class CDC (no driver on Windows 10+, macOS, Linux), 5 V I/O. DTR resets the MCU through C20 like a Nano, D5 clamps RESET to 5 V when DTR is released. DSR and CTS are tied low (always ready): they carry ground from the exposed pad out to the pour. PB1 floats, so the firmware runs the UART at 1 Mbaud.',
                    'LEDs: USB on ACT# (lit once the host has configured it), RX and TX on the UART lines (lit while a line is low), BDM on FREEZE (lit while the target is halted in background mode).',
                    'J3 is AVR ISP (not fitted), for the bootloader. Fuses: lfuse 0xFF, hfuse 0xDE, efuse 0xFD (16 MHz crystal, 512 byte optiboot, BOD 2.7 V).'])

block('mcu', 'ATmega328P, 16 MHz, ISP')
MX = 20.6 + DX
P('MCU_Microchip_ATmega:ATmega328P-A', 'ATmega328P-AU', {'VCC': '+5V', 'AVCC': '+5V', 'GND': 'GND', 'AREF': 'AREF', 'XTAL1/PB6': 'XT1', 'XTAL2/PB7': 'XT2',
  'PD0': 'RXD', 'PD1': 'TXD', 'PD2': 'DSO_A', 'PD3': 'DSI_D3', 'PD4': 'FREEZE_A', 'PD5': 'BKPT_A', 'PD7': 'RESET_A',
  'PB3': 'MOSI', 'PB4': 'MISO', 'PB5': 'SCK', 'PC0': 'VSENSE', '~{RESET}/PC6': 'NRST'}, lcsc='C14877', mpn='ATMEGA328P-AU', ref='U5', rot=180, at=(MX, YM))
C('100nF', '+5V', ref='C10', rot=90, at=S(27.2, 12.9)); C('100nF', '+5V', ref='C11', rot=90, at=S(27.2, 16.1))
C('100nF', '+5V', ref='C15', rot=90, at=S(14.3, 7.6)); C('100nF', 'AREF', ref='C16', rot=90, at=S(14.3, 11.0))
P('Device:Crystal_GND24', '16MHz', {'1': 'XT1', '3': 'XT2', '2': 'GND', '4': 'GND'}, 'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm', lcsc='C13738',
  mpn='X322516MLB4SI', ref='Y1', rot=90, at=S(27.7, 8.9))
C('12pF', 'XT1', ref='C12', at=S(27.7, 5.6)); C('12pF', 'XT2', ref='C13', at=S(27.7, 4.0))
R('10k', 'NRST', '+5V', ref='R16', at=S(21.0, 18.5))
# C20 kicks RESET to ~10 V when DTR is released, and a 328P that sees that inside its 65 ms start-up never boots
P('Device:D', '1N4148WS', {'A': 'NRST', 'K': '+5V'}, 'Diode_SMD:D_SOD-323', lcsc='C2128', ref='D5', rot=180, at=(23.0, 21.0))
P('Connector_Generic:Conn_02x03_Odd_Even', 'ISP', {'1': 'MISO', '2': '+5V', '3': 'SCK', '4': 'MOSI', '5': 'NRST', '6': 'GND'},
  'Connector_PinHeader_2.54mm:PinHeader_2x03_P2.54mm_Vertical', ref='J3', rot=90, at=(16.0, 19.3))
FLAG('GND'); FLAG('+5V'); FLAG('VDD')

block('bdm', 'BDM header and front end: SN74LVC1T45, A = 5 V, B = target VDD')
P('Connector_Generic:Conn_02x05_Odd_Even', 'BDM', {'3': 'GND', '4': 'BKPT', '5': 'GND', '6': 'FREEZE', '7': 'RESET', '8': 'DSI', '9': 'VDD', '10': 'DSO'},
  'Connector_IDC:IDC-Header_2x05_P2.54mm_Vertical', lcsc='C2977596', mpn='ZHOURI DC3-2.54-10PAS', ref='J1', at=(X1 - 8.24, YM - 5.08), origin=True)
UX, UY = 37.2 + DX, (2.8, 8.4, 14.0, 19.6)
T45('BKPT_A', 'BKPT_B', '+5V', ref='U1', at=(UX, UY[0]))
T45('FREEZE_A', 'FREEZE', 'GND', ref='U3', at=(UX, UY[1]))
T45('DSI_A', 'DSI_B', 'FREEZE_A', ref='U2', at=(UX, UY[2]))
T45('DSO_A', 'DSO', 'GND', ref='U4', at=(UX, UY[3]))
for i, y in enumerate(UY):
    C('100nF', '+5V', ref='C%d' % (2 * i + 1), rot=90, at=(UX - 3.1, y))
    C('100nF', 'VDD', ref='C%d' % (2 * i + 2), rot=90, at=(UX + 3.1, y))
R('100R', 'BKPT_B', 'BKPT', ref='R2', at=(UX, 5.6))
R('100k', 'VDD', 'GND', ref='R10', at=(UX, 11.2))
R('100R', 'DSI_B', 'DSI', ref='R6', at=(UX, 16.8))
AX = 31.6 + DX
R('10k', 'BKPT_A', '+5V', ref='R1', at=(AX, 2.8))
R('100k', 'FREEZE_A', 'GND', ref='R7', at=(AX, 8.4))
R('1k', 'DSI_D3', 'DSI_A', ref='R4', at=(AX, 13.2))
R('100k', 'DSI_A', 'GND', ref='R5', at=(AX, 15.6))
R('100k', 'DSO_A', 'GND', ref='R8', at=(AX, 19.6))
FET('+5V', 'RESET', 'RESET_A', ref='Q1', at=S(17.0, 19.4))
R('47k', 'RESET_A', '+5V', ref='R9', at=S(24.9, 18.5))
R('10k', 'BKPT', 'VDD', ref='R3', at=S(17.0, 2.0))
R('1M', 'VDD', 'VSENSE', ref='R11', at=S(20.6, 2.0))
C('100nF', 'VSENSE', ref='C9', rot=90, at=S(14.3, 14.4))

# USB-C on the left edge. The CH343P sits right behind it with UD+/UD- level with the A side D+/D- pads, so those run straight;
# the B side pads cross over on the bottom. VBUS pads joined by a bar on the bottom, the CC resistors above and below.
block('usb', 'USB-C and CH343P USB-UART, reset, LEDs')
P('Connector:USB_C_Receptacle_USB2.0_16P', 'USB-C', {'VBUS': '+5V', 'CC1': 'CC1', 'CC2': 'CC2', 'D+': 'USB_DP', 'D-': 'USB_DM', 'GND': 'GND', 'SHIELD': 'GND'},
  'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12', lcsc='C165948', mpn='TYPE-C-31-M-12', ref='J2', rot=270, at=(X0 + 2.75, YM), origin=True, edge=True)
P('Interface_USB:CH343P', 'CH343P', {'VIO': '+5V', 'VDD5': '+5V', 'VBUS': '+5V', 'GND': 'GND', 'GND_EPAD': 'GND', 'TXD': 'RXD', 'RXD': 'TXD', 'V3_{OUT}': 'V3',
  'UD+': 'USB_DP', 'UD-': 'USB_DM', '~{ACT}': 'USB_ACT', '~{DTR}': 'DTR', '~{DSR}': 'GND', '~{CTS}': 'GND'}, 'Package_DFN_QFN:WCH_QFN-16-1EP_3x3mm_P0.5mm_EP1.8x1.8mm',
  lcsc='C2846043', ref='U6', rot=270, at=(13.6, YM - 0.5))
R('5.1k', 'CC1', 'GND', ref='R12', rot=90, at=(8.85, 7.1)); R('5.1k', 'CC2', 'GND', ref='R13', rot=270, at=(9.4, 14.0))
C('100nF', 'V3', ref='C17', rot=90, at=(10.6, 9.2))
C('100nF', '+5V', ref='C18', rot=90, at=(13.6, 7.1)); C('100nF', '+5V', ref='C19', at=(15.9, 7.8))
C('10uF', '+5V', ref='C14', rot=270, at=(12.4, 14.6))
C('100nF', 'DTR', 'NRST', ref='C20', rot=270, at=(14.35, 14.5))
P('Switch:SW_Push', 'RESET', {'1': 'NRST', '2': 'GND'}, 'Button_Switch_SMD:SW_SPST_TS-1088-xR020', lcsc='C720477', mpn='TS-1088-AR02016', ref='S1', rot=180, at=(3.6, 19.9))
main.pre += [('GND', 0.3, ['J2.A1', (6.795, 7.3)]), ('GND', 0.3, ['J2.A12', (6.795, 15.3)]),
             ('+5V', 0.4, ['J2.A4', (7.95, 8.85), 'via', 'B', (7.95, 13.75), 'via', 'F', 'J2.A9']),
             ('+5V', 0.4, [(7.95, 13.75), 'B', (11.4, 13.75), 'via', 'F', (11.925, 13.825), 'C14.1', 'U6.9']),
             ('USB_DP', 0.15, ['J2.A6', (9.4, 11.05), 'U6.7']), ('USB_DM', 0.15, ['J2.A7', (8.6, 11.55), 'U6.8']),     # split where the B side vias land, or they get dropped
             ('USB_DP', 0.15, ['J2.B6', (9.4, 12.05), 'via', 'B', (9.4, 11.05), 'via']),
             ('USB_DM', 0.15, ['J2.B7', (8.6, 10.55), 'via', 'B', (8.6, 11.55), 'via']),
             ('CC1', 0.15, ['J2.A5', (8.85, 10.05), 'R12.1']), ('CC2', 0.15, ['J2.B5', (9.4, 13.05), 'R13.1']),
             ('V3', 0.2, ['U6.6', (10.6, 10.55), 'C17.1']),
             ('GND', 0.2, ['U6.2', (13.85, 10.0)]), ('GND', 0.2, ['U6.14', (14.3, 11.05)]), ('GND', 0.2, ['U6.15', (14.3, 10.55)])]   # GND pin 2 is fenced in by VDD5 and VIO: it reaches the pour through the pad and DSR/CTS
# USB, RX and TX in rows above the CH343P: label, LED, resistor to +5V. Cathode on the signal, lit while it is low.
for y, ref, col, k, r, name in [(1.5, 'D1', 'green', 'USB_ACT', 'R14', 'USB'), (3.5, 'D2', 'red', 'RXD', 'R15', 'RX'), (5.45, 'D3', 'red', 'TXD', 'R17', 'TX')]:
    LED(col, 'LED_' + name, k, ref=ref, at=(19.3, y))
    R('1k', '+5V', 'LED_' + name, ref=r, rot=180, at=(22.6, y))
    main.texts.append((name, 16.3, y, 'F.SilkS', 0.7))
# BDM next to FREEZE_A's pull-down, lit while the target is halted
R('1k', 'FREEZE_A', 'LED_BDM', ref='R18', at=(AX, 6.6))
LED('red', 'LED_BDM', 'GND', ref='D4', at=(AX, 4.6))
main.texts.append(('BDM', AX + 2.3, 5.5, 'F.SilkS', 0.7, 90))   # between D4 and the BKPT_A via

# 3D models (file, offset mm with y up, rotation deg) the library footprints lack; None takes the model off.
# J2 is JLC's own model of C165948, fitted on its pegs and shell legs. KiCad has no WCH QFN model: one with the same land stands in.
MODELS = {'J2': ('${KIPRJMOD}/ardubdm.3dshapes/C165948.step', (0, -1.05, 0), (0, 0, 180)),
          'U6': ('${KICAD10_3DMODEL_DIR}/Package_DFN_QFN.3dshapes/QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm.step', (0, 0, 0), (0, 0, 0)),
          'J3': None}   # ISP holes, no header fitted

def set_models(path):
    import pcbnew
    brd = pcbnew.LoadBoard(path)
    for ref, spec in MODELS.items():
        ms = brd.FindFootprintByReference(ref).Models(); ms.clear()
        if spec:
            m = pcbnew.FP_3DMODEL(); m.m_Filename = spec[0]
            m.m_Offset, m.m_Rotation = pcbnew.VECTOR3D(*spec[1]), pcbnew.VECTOR3D(*spec[2])
            ms.push_back(m)
    pcbnew.SaveBoard(path, brd)

def tidy_vias(path):
    """freerouting puts power nets on the 0.5 mm via of the hand routes and KiCad gives them the power class's 0.4 mm drill"""
    import pcbnew
    brd = pcbnew.LoadBoard(path); n = 0
    for v in brd.Tracks():
        if v.GetClass() == 'PCB_VIA' and v.GetWidth(pcbnew.F_Cu) < pcbnew.FromMM(0.8) and v.GetDrill() > pcbnew.FromMM(0.3):
            v.SetDrill(pcbnew.FromMM(0.3)); n += 1
    pcbnew.SaveBoard(path, brd); print('  %d via drills set to 0.3 mm' % n)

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
    K.write_schematic(main, OUT)
    open(os.path.join(OUT, 'fp-lib-table'), 'w').write('(fp_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.pretty")(options "")(descr "Project footprints"))\n)\n' % (K.LIB, K.LIB))
    routes = os.path.join(OUT, main.proj + '.routes.json')
    fresh = not os.path.exists(routes) or os.environ.get('REROUTE') in ('1', 'local')
    route = '--no-route' not in sys.argv
    path = K.build_pcb(main, OUT, FPLIB, route=route, freerouting=FREEROUTING, passes=os.environ.get('ROUTE_PASSES', '30'), routes=routes)
    set_models(path)
    if route:
        if fresh:
            tidy_vias(path)
            finish.finish(path, main)
            finish.merge_close_vias(path)
            while subprocess.run([sys.executable, finish.__file__, 'drop_dangling', path]).returncode == 3: pass
            K.save_routes(path, routes); K.add_pours(main, path)
        K.drc(path)
        if '--fab' in sys.argv:
            cf = os.path.join(HERE, 'jlc_corrections_v3.json')
            K.fab(main, path, os.path.join(OUT, 'fab'), json.load(open(cf)) if os.path.exists(cf) else None)
