#!/usr/bin/env python3
"""T8 BDM pogo probe: the tip PCB of a pen that is held on the Trionic 8's bare BDM pads.

Ten P50-E2 pogo pins (1.27 mm pitch, 0.68 mm barrel, 0.9 mm cone head) stand in the T8 pad grid: two rows
of five at 1.27 mm, rows 4.1 mm apart (measured on the main CPU pad set; the MCP set looks the same). The
head is wider than the hole, so each pin goes in tail first from the bottom and is soldered on top; the
heads point at the ECU, so the top view below is the pads seen from above.
A 2x5 2.54 mm pin header on top takes the standard BDM ribbon, pin for pin.

  python3 tools/gen_t8probe.py --no-route     schematic + placed, unrouted board
  python3 tools/gen_t8probe.py                + the stored routing put back, DRC
  env REROUTE=1 python3 tools/gen_t8probe.py  autoroute again
  ... --fab                                   also gerbers, drill, BOM and CPL in kicad_t8probe/fab/
  python3 tools/gen_t8probe.py --render       only t8probe-renders.png, from the board as it is
"""
import json, os, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kigen as K, finish
from kigen import P, block, board

K.LIB = 't8probe'
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, '..', 'kicad_t8probe')
FPLIB = os.path.join(OUT, K.LIB + '.pretty')
FREEROUTING = os.environ.get('FREEROUTING', '/home/roffe/OneDrive/J2534/freerouting-2.4.1.jar')

PITCH, ROWS = 1.27, 4.1
DRILL, PAD = 0.77, 1.05
X0, Y0, X1, Y1 = 0.0, 0.0, 16.0, 16.0
XC = (X0 + X1) / 2

SIG = {1: 'DS', 2: 'BERR', 3: 'GND', 4: 'BKPT', 5: 'GND', 6: 'FREEZE', 7: 'RESET', 8: 'DSI', 9: 'VDD', 10: 'DSO'}
NETS = {str(n): s for n, s in SIG.items()}

def pogo_footprint():
    """Origin on pin 1, odd row at y 0, even row ROWS above it, columns to the right: the pads seen from above."""
    name = 'T8_Pogo_2x05_P1.27x4.1'
    pads, models = [], []
    for n in range(1, 11):
        x, y = (n - 1) // 2 * PITCH, 0.0 if n % 2 else -ROWS
        shape = 'rect' if n == 1 else 'circle'
        pads.append(f'\t(pad "{n}" thru_hole {shape} (at {x:.3f} {y:.3f}) (size {PAD} {PAD}) (drill {DRILL}) (layers "*.Cu" "*.Mask"))')
        models.append(f'\t(model "${{KIPRJMOD}}/{K.LIB}.3dshapes/P50-E2.step" (offset (xyz {x:.3f} {-y:.3f} 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))')
    xa, xb = -PAD / 2 - 0.25, 4 * PITCH + PAD / 2 + 0.25
    ya, yb = -ROWS - PAD / 2 - 0.25, PAD / 2 + 0.25
    text = f'''(footprint "{name}"
\t(version 20260206)
\t(generator "gen_t8probe")
\t(layer "F.Cu")
\t(descr "P50 pogo pins on the Trionic 8 BDM pad grid: 2x5, 1.27 mm pitch, rows {ROWS} mm apart")
\t(property "Reference" "J1" (at {2 * PITCH:.3f} {ya - 0.8:.3f} 0) (layer "F.SilkS") (hide yes) (effects (font (size 0.8 0.8) (thickness 0.12))))
\t(property "Value" "{name}" (at {2 * PITCH:.3f} {yb + 0.8:.3f} 0) (layer "F.Fab") (effects (font (size 0.6 0.6) (thickness 0.1))))
\t(attr through_hole)
\t(fp_circle (center {xa - 0.4:.3f} {0.6:.3f}) (end {xa - 0.2:.3f} {0.6:.3f}) (stroke (width 0.2) (type solid)) (fill yes) (layer "F.SilkS"))
\t(fp_rect (start {xa:.3f} {ya:.3f}) (end {xb:.3f} {yb:.3f}) (stroke (width 0.05) (type solid)) (fill no) (layer "F.CrtYd"))
\t(fp_rect (start {xa + 0.1:.3f} {ya + 0.1:.3f}) (end {xb - 0.1:.3f} {yb - 0.1:.3f}) (stroke (width 0.1) (type solid)) (fill no) (layer "F.Fab"))
{chr(10).join(pads)}
{chr(10).join(models)}
)
'''
    os.makedirs(FPLIB, exist_ok=True)
    open(os.path.join(FPLIB, name + '.kicad_mod'), 'w').write(text)
    return K.LIB + ':' + name

main = board('main', 't8probe', 'T8 BDM pogo probe: P50 pins on the T8 pad grid, 2x5 2.54 mm header for the BDM ribbon',
             (X0, Y0, X1, Y1), layers=2, tight=(0.127, 0.5, 0.3),
             texts=[('T8 BDM', XC, 15.2, 'B.SilkS', 1.0)])

block('probe', 'Pogo pins and ribbon header')
fp = pogo_footprint()
# Pogo array centred near the top, header below: odd pins on both share the lower row, so the odd
# tracks run straight down and the even ones go round the array.
P('Connector_Generic:Conn_02x05_Odd_Even', 'P50 pogo', NETS, fp, ref='J1', at=(XC - 2 * PITCH, 7.05), origin=True)
P('Connector_Generic:Conn_02x05_Odd_Even', 'BDM', NETS, 'Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical',
  ref='J2', rot=90, at=(XC - 2 * 2.54, 13.5), origin=True)

PIN_HEADER = 'Connector_PinHeader_2.54mm.3dshapes/PinHeader_2x05_P2.54mm_Vertical.step'
BOX_HEADER = 'Connector_IDC.3dshapes/IDC-Header_2x05_P2.54mm_Vertical.step'

def show_box_header(path):
    """J2 keeps the pin header's silkscreen (the box is longer than the board) but is shown as the box header; same holes, same pin 1."""
    text = open(path).read()
    assert text.count(PIN_HEADER) == 1
    open(path, 'w').write(text.replace(PIN_HEADER, BOX_HEADER))

VIEWS = [('Back: notch at the board edge', ['--side', 'top', '--perspective', '--rotate', '-55,0,-30', '--zoom', '0.45']),
         ('Back, straight on: pin 1 bottom left', ['--side', 'top', '--zoom', '0.6']),
         ('Front (pogo heads, faces the ECU)', ['--side', 'bottom', '--perspective', '--rotate', '-55,0,30', '--zoom', '0.45']),
         ('Side: heads stick out about 8 mm', ['--side', 'front', '--perspective', '--zoom', '0.5'])]

def render(path, out):
    from PIL import Image, ImageDraw, ImageFont
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    font = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 30)
    w, h, bar = 1000, 800, 50
    sheet = Image.new('RGB', (2 * w, 2 * (h + bar)), 'white')
    draw = ImageDraw.Draw(sheet)
    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, 'view.png')
        for i, (label, args) in enumerate(VIEWS):
            subprocess.run(['kicad-cli', 'pcb', 'render', '--quality', 'high', '--background', 'opaque', '-w', str(w), '-h', str(h), *args, '-o', png, path],
                           env=env, check=True, stdout=subprocess.DEVNULL)
            x, y = i % 2 * w, i // 2 * (h + bar)
            draw.text((x + 20, y + 8), label, fill='black', font=font)
            sheet.paste(Image.open(png).convert('RGB'), (x, y + bar))
    sheet.save(out)

def check_design():
    use = {}
    for p in main.parts:
        for pin in p['pins']:
            n = K.pin_net(p, pin)
            if n: use.setdefault(n, set()).add((p['ref'], pin['number']))
    single = sorted(n for n, u in use.items() if len(u) < 2)
    assert not single, 'nets with one pin: %s' % single

if __name__ == '__main__':
    if '--render' in sys.argv:
        render(os.path.join(OUT, main.proj + '.kicad_pcb'), os.path.join(OUT, main.proj + '-renders.png'))
        sys.exit()
    check_design()
    K.write_schematic(main, OUT)
    open(os.path.join(OUT, 'fp-lib-table'), 'w').write('(fp_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.pretty")(options "")(descr "Project footprints"))\n)\n' % (K.LIB, K.LIB))
    routes = os.path.join(OUT, main.proj + '.routes.json')
    fresh = not os.path.exists(routes) or os.environ.get('REROUTE') in ('1', 'local')
    route = '--no-route' not in sys.argv
    path = K.build_pcb(main, OUT, FPLIB, route=route, freerouting=FREEROUTING, passes=os.environ.get('ROUTE_PASSES', '20'), routes=routes)
    if route:
        if fresh:
            finish.finish(path, main)
            while subprocess.run([sys.executable, finish.__file__, 'drop_dangling', path]).returncode == 3: pass
            K.save_routes(path, routes)
        show_box_header(path)
        K.drc(path)
        if '--fab' in sys.argv:
            K.fab(main, path, os.path.join(OUT, 'fab'), None)
