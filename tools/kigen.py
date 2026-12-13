#!/usr/bin/env python3
"""KiCad generator library: part/net tables in, label-style schematic and placed, autorouted PCB out.

One design can hold several boards. Each board gets its own KiCad project (schematic + PCB).
Parts are placed either at an absolute position or by flowing through a cell (a rectangle on one
side of a board that fills left to right, row by row).
"""
import re, uuid, os, sys, json, math, subprocess, tempfile

SYMDIR = '/usr/share/kicad/symbols/'
FPDIR = '/usr/share/kicad/footprints/'
LIB = 'saabdiag'
U = 2.54
G = 1.27

# ---------------- S-expressions and library symbols ----------------
def tokenize(s): return re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+', s)
def parse(tokens, i=0):
    out = []
    while i < len(tokens):
        t = tokens[i]
        if t == '(':
            node, i = parse(tokens, i + 1); out.append(node)
        elif t == ')': return out, i + 1
        else: out.append(t); i += 1
    return out, i
def dump(node, ind=0):
    if not isinstance(node, list): return node
    if all(not isinstance(c, list) for c in node): return '(' + ' '.join(node) + ')'
    s = '(' + ' '.join(c for c in node if not isinstance(c, list))
    for c in node:
        if isinstance(c, list): s += '\n' + '  ' * (ind + 1) + dump(c, ind + 1)
    return s + ')'
_libcache = {}
def extract_block(lib, name):
    if lib not in _libcache: _libcache[lib] = open(SYMDIR + lib + '.kicad_sym').read()
    s = _libcache[lib]; i = s.find('(symbol "%s"' % name); assert i >= 0, (lib, name)
    d = 0; j = i
    while True:
        c = s[j]
        if c == '(': d += 1
        elif c == ')':
            d -= 1
            if d == 0: break
        j += 1
    return s[i:j + 1]
def flat_block(lib, name):
    blk = extract_block(lib, name); m = re.search(r'\(extends "([^"]+)"\)', blk)
    if not m: return blk
    par = m.group(1)
    ptop = parse(tokenize(flat_block(lib, par)))[0][0]; ctop = parse(tokenize(blk))[0][0]
    cprops = {n[1]: n for n in ctop if isinstance(n, list) and n[0] == 'property'}
    ptop[1] = '"%s"' % name
    for i, n in enumerate(ptop):
        if isinstance(n, list) and n[0] == 'property' and n[1] in cprops: ptop[i] = cprops[n[1]]
    for n in ptop:
        if isinstance(n, list) and n[0] == 'symbol': n[1] = '"' + name + n[1].strip('"')[len(par):] + '"'
    return dump(ptop)
def pins_of(block):
    top = parse(tokenize(block))[0][0]; res = []
    def walk(node):
        for n in node:
            if isinstance(n, list) and n:
                if n[0] == 'symbol': walk(n)
                elif n[0] == 'pin':
                    p = {'type': n[1]}
                    for c in n[2:]:
                        if isinstance(c, list):
                            if c[0] == 'at': p['x'], p['y'], p['angle'] = float(c[1]), float(c[2]), int(float(c[3]))
                            elif c[0] == 'name': p['name'] = c[1].strip('"')
                            elif c[0] == 'number': p['number'] = c[1].strip('"')
                    res.append(p)
    walk([top]); return res

def box_symbol(name, left, right, fp, desc, top=(), bottom=(), ref='U'):
    """Rectangle symbol. Pins are (number, name, type): left/right on 2.54 pitch, top/bottom on 5.08."""
    n = max(len(left), len(right), 1); w = 15.24 if max(len(top), len(bottom)) <= 2 else 5.08 * (max(len(top), len(bottom)) + 1)
    h = math.ceil((n + 1) / 2) * 5.08
    ent = []
    def pin(num, nm, typ, x, y, ang):
        ent.append('(pin %s line (at %g %g %d) (length 2.54) (name "%s" (effects (font (size 1.27 1.27)))) (number "%s" (effects (font (size 1.27 1.27)))))' % (typ, x, y, ang, nm, num))
    for i, (num, nm, typ) in enumerate(left): pin(num, nm, typ, -w / 2 - U, h / 2 - U * (i + 1), 0)
    for i, (num, nm, typ) in enumerate(right): pin(num, nm, typ, w / 2 + U, h / 2 - U * (i + 1), 180)
    for i, (num, nm, typ) in enumerate(top): pin(num, nm, typ, -5.08 * (len(top) - 1) / 2 + 5.08 * i, h / 2 + U, 270)
    for i, (num, nm, typ) in enumerate(bottom): pin(num, nm, typ, -5.08 * (len(bottom) - 1) / 2 + 5.08 * i, -h / 2 - U, 90)
    return '''(symbol "%s" (in_bom yes) (on_board yes)
  (property "Reference" "%s" (at 0 %g 0) (effects (font (size 1.27 1.27))))
  (property "Value" "%s" (at 0 %g 0) (effects (font (size 1.27 1.27))))
  (property "Footprint" "%s" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
  (property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
  (property "Description" "%s" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))
  (symbol "%s_0_1" (rectangle (start %g %g) (end %g %g) (stroke (width 0.254) (type default)) (fill (type background))))
  (symbol "%s_1_1"
    %s
  ))''' % (name, ref, h / 2 + 6.35, name, -h / 2 - 6.35, fp, desc, name, -w / 2, h / 2, w / 2, -h / 2, name, '\n    '.join(ent))
def power_symbol(name, gnd=False):
    """power:+5V (or power:GND) under another net name"""
    if gnd: return extract_block('power', 'GND').replace('GND', name)
    return re.sub(r'\+5V(?![0-9A-Za-z])', name, extract_block('power', '+5V'))

TRACK, CLEAR, VIA, VIA_DRILL = 0.15, 0.15, 0.6, 0.3
PWR_TRACK, PWR_VIA, PWR_VIA_DRILL = 0.4, 0.8, 0.4
EDGE_CLEAR = 0.4

# ---------------- design model ----------------
CUSTOM = {}          # name -> symbol text, library LIB
POWER_NETS = {}      # net -> 'lib:symbol'
boards = {}; parts = []; counters = {}
cur = {'board': None, 'block': None, 'cell': None}

def custom(name, text): CUSTOM[name] = text
def power(net, sym=None, gnd=False):
    if sym is None:
        CUSTOM[net] = power_symbol(net, gnd); sym = '%s:%s' % (LIB, net)
    POWER_NETS[net] = sym

class Board:
    def __init__(self, key, proj, title, rect, **kw):
        self.key, self.proj, self.title = key, proj, title
        self.x0, self.y0, self.x1, self.y1 = rect
        self.blocks = []; self.cells = {}; self.parts = []
        self.root = str(uuid.uuid5(uuid.NAMESPACE_DNS, proj))
        self.planes = kw.get('planes', [])        # (layer name, net, (x0, y0, x1, y1))
        self.keepouts = kw.get('keepouts', [])    # (x0, y0, x1, y1), no copper on any layer
        self.no_tracks = kw.get('no_tracks', [])  # (layer name, (x0, y0, x1, y1)): no tracks or vias on that layer, pours stay
        self.pours = kw.get('pours', [])          # like planes, added after routing
        self.inner_signal = kw.get('inner_signal', [])   # inner layers the router may use
        self.power_class = kw.get('power_class', [])
        self.pre = kw.get('pre', [])              # (net, width, [point, ...]) laid before the autorouter and locked; a point is (x, y), 'REF.PAD' or 'via', 'B' and 'F' switch what follows to that layer (starts on F.Cu)
        self.stitch = kw.get('stitch', [])        # (net, x, y): vias into the planes with no track on them
        self.texts = kw.get('texts', []); self.holes = kw.get('holes', [])
        self.notes = kw.get('notes', [])
        self.layers = kw.get('layers', 4)
        self.tight = kw.get('tight')                  # (clearance, via, drill) the finishing router may go down to: the fab's limits, not the autorouter's
        self.fr_fanout = kw.get('fr_fanout', True)    # freerouting's own fanout stage; it hangs on a large two-sided board
        self.track, self.clear, self.via, self.via_drill = kw.get('rules', (TRACK, CLEAR, VIA, VIA_DRILL))
def board(key, proj, title, rect, **kw):
    b = Board(key, proj, title, rect, **kw); boards[key] = b; cur['board'] = b; cur['cell'] = None; return b
def block(name, title, brd=None):
    b = boards[brd] if brd else cur['board']; cur['board'] = b
    blk = dict(name=name, title=title, parts=[]); b.blocks.append(blk); cur['block'] = blk; return blk
class Cell:
    def __init__(self, name, brd, side, x, y, w, gap=0.0, after=None, margin=0.4):
        self.name, self.board, self.side, self.x, self.y, self.w, self.gap = name, brd, side, x, y, w, gap
        self.cx, self.cy, self.rh = x, y, 0.0; self.after, self.margin = after, margin
def cell(name, side, x, y, w, brd=None, gap=0.0, after=None, margin=0.4):
    """y is the top of the cell, or after=<cell> to start right below a cell that is declared (and so filled) before it"""
    b = boards[brd] if brd else cur['board']
    if isinstance(after, str): after = b.cells[after]
    c = Cell(name, b, side, x, y, w, gap, after, margin); b.cells[name] = c; cur['cell'] = c; return c

def P(sym, value, nets, fp=None, ref=None, cell=None, rot=0, at=None, side=None, nl=False, sp=0.0, padnets=None, mpn='', origin=False, dnp=False, edge=False, lcsc=''):
    """Add a part. nets: pin number or pin name -> net. Placement: at=(x, y) with side, or the current cell."""
    lib, name = sym.split(':')
    txt = CUSTOM[name] if lib == LIB else flat_block(lib, name)
    pins = pins_of(txt)
    if fp is None:
        m = re.search(r'\(property "Footprint" "([^"]*)"', txt); fp = m.group(1) if m else ''
    if ref is None:
        prefix = re.search(r'\(property "Reference" "([^"]*)"', txt).group(1)
        counters[prefix] = counters.get(prefix, 0) + 1; ref = '%s%d' % (prefix, counters[prefix])
    for k in nets:
        assert any(p['number'] == k or p['name'] == k for p in pins), 'no pin %s on %s' % (k, sym)
    assert not any(q['ref'] == ref for q in parts), 'reference %s used twice' % ref
    b = cur['board']; c = cell if cell is not None else cur['cell']
    if isinstance(c, str): c = b.cells[c]
    p = dict(ref=ref, lib=lib, name=name, value=value, fp=fp, nets=nets, pins=pins, sym=txt, board=b, block=cur['block'],
             uuid=str(uuid.uuid5(uuid.UUID(b.root), ref)), cell=None if at else c, rot=rot, at=at, side=side or (c.side if c and not at else 'F'),
             nl=nl, sp=sp, padnets=padnets or {}, mpn=mpn, origin=origin, dnp=dnp, edge=edge, lcsc=lcsc)
    parts.append(p); b.parts.append(p); cur['block']['parts'].append(p); return p
def pin_net(part, pin):
    for k, v in part['nets'].items():
        if pin['number'] == k: return v
    for k, v in part['nets'].items():
        if pin['name'] == k: return v
    return None
def FLAG(net): return P('power:PWR_FLAG', 'PWR_FLAG', {'1': net}, fp='')

# ---------------- schematic ----------------
def rot_pt(px, py, rot):
    c, s = round(math.cos(math.radians(rot))), round(math.sin(math.radians(rot)))
    return (px * c - py * s, -(px * s + py * c))
def pin_end(at, pin):
    x, y, r = at; dx, dy = rot_pt(pin['x'], pin['y'], r); return (round(x + dx, 3), round(y + dy, 3))
def pin_dir(at, pin):
    return {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}[(pin['angle'] + at[2]) % 360]
def lab_len(net): return len(net) * 1.05 + 1.5
def snap(v): return round(v / G) * G

def part_bbox(p):
    """bbox of a part placed at the origin, labels and power symbols included"""
    xs, ys = [-2.0, 2.0], [-2.0, 2.0]
    for pin in p['pins']:
        e = pin_end((0, 0, 0), pin); d = pin_dir((0, 0, 0), pin); n = pin_net(p, pin)
        L = 0 if not n else (7.5 if n in POWER_NETS else lab_len(n))
        xs += [e[0], e[0] + d[0] * L]; ys += [e[1], e[1] + d[1] * L]
        if n and d[0] == 0: xs += [e[0] - 2.2, e[0] + 2.2]
        if n and d[1] == 0: ys += [e[1] - 1.6, e[1] + 1.0]
    big = len({pin_end((0, 0, 0), q) for q in p['pins']}) > 3
    return min(xs) - (1 if big else 0.5), min(ys) - (4.5 if big else 0.5), max(xs) + (1 if big else 5.5), max(ys) + (4.5 if big else 0.5)

def write_schematic(b, outdir):
    items = []; libsyms = {}; pwr = [0]
    def add_lib(lib, name, txt): libsyms.setdefault('%s:%s' % (lib, name), txt.replace('(symbol "%s"' % name, '(symbol "%s:%s"' % (lib, name), 1))
    def emit_power(net, x, y, d):
        lib, name = POWER_NETS[net].split(':'); pwr[0] += 1
        add_lib(lib, name, CUSTOM[name] if lib == LIB else extract_block(lib, name))
        gnd = net.startswith('GND')
        rot = ({(0, -1): 180, (0, 1): 0, (-1, 0): 270, (1, 0): 90} if gnd else {(0, -1): 0, (0, 1): 180, (-1, 0): 90, (1, 0): 270})[d]
        ref = '#PWR%03d' % pwr[0]; vx, vy = d[0] * 4.2, d[1] * 4.2
        items.append('(symbol (lib_id "%s:%s") (at %g %g %d) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)\n  (uuid "%s")\n'
            '  (property "Reference" "%s" (at %g %g 0) (effects (font (size 1.27 1.27)) hide))\n  (property "Value" "%s" (at %g %g %d) (effects (font (size 1 1))))\n'
            '  (property "Footprint" "" (at %g %g 0) (effects (font (size 1.27 1.27)) hide))\n  (property "Datasheet" "" (at %g %g 0) (effects (font (size 1.27 1.27)) hide))\n'
            '  (pin "1" (uuid "%s"))\n  (instances (project "%s" (path "/%s" (reference "%s") (unit 1))))\n)' % (
            lib, name, x, y, rot, uuid.uuid4(), ref, x, y, net, x + vx + (0.9 if d[0] == 0 else 0), y + vy + (1.6 * d[1] if d[0] == 0 else 0), 90 if d[0] == 0 else 0, x, y, x, y, uuid.uuid4(), b.proj, b.root, ref))
    def emit_label(net, x, y, d):
        ang = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}[d]
        just = 'right bottom' if ang in (180, 270) else 'left bottom'
        items.append('(label "%s" (at %g %g %d) (effects (font (size 1.27 1.27)) (justify %s)) (uuid "%s"))' % (net, x, y, ang, just, uuid.uuid4()))
    def emit_part(p, sx, sy):
        at = (sx, sy, 0); hidden = p['lib'] == 'power'
        ends = [pin_end(at, q) for q in p['pins']]; ys = [e[1] for e in ends] or [sy]; xs = [e[0] for e in ends] or [sx]
        big = len(set(ends)) > 3
        if big: rp, vp, just = (sx, min(ys) - 3.2), (sx, max(ys) + 3.6), ''
        else: rp, vp, just = (max(xs) + 1.6, sy - 1.2), (max(xs) + 1.6, sy + 1.2), ' (justify left)'
        s = '(symbol (lib_id "%s:%s") (at %g %g 0) (unit 1) (exclude_from_sim no) (in_bom %s) (on_board %s) (dnp %s)\n  (uuid "%s")\n' % (
            p['lib'], p['name'], sx, sy, 'no' if hidden or p['fp'].startswith('Jumper:') else 'yes', 'no' if hidden else 'yes', 'yes' if p['dnp'] else 'no', p['uuid'])
        for k, v, pos, hide in [('Reference', p['ref'], rp, ' hide' if hidden else ''), ('Value', p['value'], vp, ' hide' if hidden else ''),
                                ('Footprint', p['fp'], (sx, sy), ' hide'), ('Datasheet', '', (sx, sy), ' hide'), ('MPN', p['mpn'], (sx, sy), ' hide'), ('LCSC', p['lcsc'], (sx, sy), ' hide')]:
            if k in ('MPN', 'LCSC') and not v: continue
            s += '  (property "%s" "%s" (at %g %g 0) (effects (font (size 1.27 1.27))%s%s))\n' % (k, v.replace('"', "'"), pos[0], pos[1], just, hide)
        seen = set()
        for pin in p['pins']:
            if pin['number'] in seen: continue
            seen.add(pin['number']); s += '  (pin "%s" (uuid "%s"))\n' % (pin['number'], uuid.uuid4())
        s += '  (instances (project "%s" (path "/%s" (reference "%s") (unit 1))))\n)' % (b.proj, b.root, p['ref'])
        items.append(s); add_lib(p['lib'], p['name'], p['sym'])
        done = set()
        for pin in p['pins']:
            e = pin_end(at, pin); d = pin_dir(at, pin); n = pin_net(p, pin)
            if (e, n) in done: continue
            done.add((e, n))
            if n is None:
                if pin['type'] != 'no_connect' and not any(pin_net(p, q) for q in p['pins'] if pin_end(at, q) == e):
                    items.append('(no_connect (at %g %g) (uuid "%s"))' % (e[0], e[1], uuid.uuid4()))
            elif n in POWER_NETS: emit_power(n, e[0], e[1], d)
            else: emit_label(n, e[0], e[1], d)
    ROW_W, COL_H = 330.0, 560.0
    x0, y = 15.0, 15.0; colw = 0.0; sheet_w = sheet_h = 0.0
    for blk in b.blocks:
        # flow the block's parts in rows, then place the block in the current column
        rows = []; cx = 0.0; cyy = 0.0; rh = 0.0; placed = []
        for p in blk['parts']:
            bx0, by0, bx1, by1 = part_bbox(p); w, h = bx1 - bx0, by1 - by0
            if cx + w > ROW_W and cx > 0: cx = 0.0; cyy += rh + 3; rh = 0.0
            placed.append((p, cx - bx0, cyy - by0)); cx += w + 1.5; rh = max(rh, h)
        bw = max([px + part_bbox(p)[2] for p, px, py in placed] + [len(blk['title']) * 1.7]); bh = cyy + rh
        if y + bh + 8 > COL_H and y > 15: x0 += colw + 14; y = 15.0; colw = 0.0
        items.append('(text "%s" (exclude_from_sim no) (at %g %g 0) (effects (font (size 2 2) bold) (justify left bottom)) (uuid "%s"))' % (blk['title'].replace('"', "'"), x0, y + 3, uuid.uuid4()))
        for p, px, py in placed: emit_part(p, snap(x0 + px), snap(y + 7 + py))
        y += bh + 16; colw = max(colw, bw); sheet_w = max(sheet_w, x0 + colw); sheet_h = max(sheet_h, y)
    ny = sheet_h + 4
    for txt, sz in [(b.title, 3.0)] + [(t, 1.6) for t in b.notes]:
        items.append('(text "%s" (exclude_from_sim no) (at 15 %g 0) (effects (font (size %g %g)) (justify left bottom)) (uuid "%s"))' % (txt.replace('"', "'"), ny, sz, sz, uuid.uuid4()))
        ny += sz * 2.2
    W, H = math.ceil((sheet_w + 20) / 10) * 10, math.ceil((ny + 15) / 10) * 10
    os.makedirs(outdir, exist_ok=True)
    open(os.path.join(outdir, b.proj + '.kicad_sch'), 'w').write(
        '(kicad_sch (version 20250114) (generator "kigen") (generator_version "9.0")\n  (uuid "%s")\n  (paper "User" %d %d)\n  (lib_symbols\n%s\n  )\n%s\n  (sheet_instances (path "/" (page "1")))\n)\n' % (
        b.root, W, H, '\n'.join(libsyms.values()), '\n'.join(items)))
    open(os.path.join(outdir, LIB + '.kicad_sym'), 'w').write('(kicad_symbol_lib (version 20241209) (generator "kigen") (generator_version "9.0")\n%s\n)\n' % '\n'.join(CUSTOM.values()))
    open(os.path.join(outdir, 'sym-lib-table'), 'w').write('(sym_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/%s.kicad_sym")(options "")(descr "Project symbols"))\n)\n' % (LIB, LIB))
    open(os.path.join(outdir, 'fp-lib-table'), 'w').write('(fp_lib_table (version 7)\n  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/../%s.pretty")(options "")(descr "Project footprints"))\n)\n' % (LIB, LIB))
    pro_path = os.path.join(outdir, b.proj + '.kicad_pro')
    pro = json.load(open(pro_path)) if os.path.exists(pro_path) else {'meta': {'filename': b.proj + '.kicad_pro', 'version': 1}, 'sheets': [[b.root, 'Root']]}
    ns = pro.setdefault('net_settings', {'classes': [], 'meta': {'version': 5}, 'net_colors': None, 'netclass_assignments': None, 'netclass_patterns': []})
    keep = {c.get('name'): c for c in ns.get('classes', [])}
    dflt = dict(keep.get('Default', {'name': 'Default', 'priority': 2147483647}), clearance=b.tight[0] if b.tight else b.clear, track_width=b.track, via_diameter=b.via, via_drill=b.via_drill)
    ns['classes'] = [dflt, {'name': 'power', 'track_width': PWR_TRACK, 'clearance': b.tight[0] if b.tight else b.clear, 'via_diameter': PWR_VIA, 'via_drill': PWR_VIA_DRILL, 'priority': 0}]
    ns['netclass_patterns'] = [{'netclass': 'power', 'pattern': n if n in POWER_NETS else '/' + n} for n in b.power_class]
    rules = pro.setdefault('board', {}).setdefault('design_settings', {}).setdefault('rules', {})
    rules.update(min_clearance=0.1, min_track_width=0.1, min_copper_edge_clearance=0.3, min_via_diameter=0.45, min_via_annular_width=0.1,
                 min_through_hole_diameter=0.2, min_hole_clearance=0.2, min_hole_to_hole=0.25, min_text_height=0.5, min_text_thickness=0.08, min_silk_clearance=0.0)
    open(pro_path, 'w').write(json.dumps(pro, indent=2))
    nets = {v for p in b.parts for v in p['nets'].values() if v}
    print('%s schematic: %d parts, %d nets, sheet %d x %d mm' % (b.key, len(b.parts), len(nets), W, H))

# ---------------- PCB ----------------
def build_pcb(b, outdir, fplib, route=True, freerouting=None, passes='60', routes=None):
    """Place, then either put back the routing stored in the routes file or fan out, autoroute and load the session."""
    import pcbnew
    mmv = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
    brd = pcbnew.BOARD(); path = os.path.join(outdir, b.proj + '.kicad_pcb'); brd.SetFileName(path)
    ds = brd.GetDesignSettings(); ds.SetCopperLayerCount(b.layers)
    TRACK, CLEAR, VIA, VIA_DRILL = b.track, b.clear, b.via, b.via_drill
    ds.m_TrackMinWidth = pcbnew.FromMM(0.1); ds.m_MinClearance = pcbnew.FromMM(0.12); ds.m_ViasMinSize = pcbnew.FromMM(0.45); ds.m_MinThroughDrill = pcbnew.FromMM(0.2)
    ds.m_CopperEdgeClearance = pcbnew.FromMM(0.3); ds.m_HoleToHoleMin = pcbnew.FromMM(0.25)
    LAYER = {'F.Cu': pcbnew.F_Cu, 'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu, 'In3.Cu': pcbnew.In3_Cu, 'In4.Cu': pcbnew.In4_Cu, 'B.Cu': pcbnew.B_Cu}
    for ln in ['In%d.Cu' % i for i in range(1, b.layers - 1)]:
        if ln not in b.inner_signal: brd.SetLayerType(LAYER[ln], pcbnew.LT_POWER)
    dn = ds.m_NetSettings.GetDefaultNetclass(); dn.SetClearance(pcbnew.FromMM(CLEAR)); dn.SetTrackWidth(pcbnew.FromMM(TRACK)); dn.SetViaDiameter(pcbnew.FromMM(VIA)); dn.SetViaDrill(pcbnew.FromMM(VIA_DRILL))
    nc = pcbnew.NETCLASS('power'); nc.SetTrackWidth(pcbnew.FromMM(PWR_TRACK)); nc.SetClearance(pcbnew.FromMM(CLEAR)); nc.SetViaDiameter(pcbnew.FromMM(PWR_VIA)); nc.SetViaDrill(pcbnew.FromMM(PWR_VIA_DRILL))
    ds.m_NetSettings.SetNetclass('power', nc)
    for n in b.power_class: ds.m_NetSettings.SetNetclassPatternAssignment(n if n in POWER_NETS else '/' + n, 'power')
    nets = {}
    nets_by_name = {}
    def pcbname(n): return n if n in POWER_NETS else '/' + n
    def net(n):
        if n not in nets:
            ni = pcbnew.NETINFO_ITEM(brd, pcbname(n)); brd.Add(ni); nets[n] = ni; nets_by_name[pcbname(n)] = ni
        return nets[n]
    def crtyd(fp):
        bb = fp.GetCourtyard(pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() == 0: bb = fp.GetBoundingBox(False)
        return bb
    placed = []
    for p in b.parts:
        if p['lib'] == 'power' or not p['fp']: continue
        lib, name = p['fp'].split(':')
        fp = pcbnew.FootprintLoad(fplib if lib == LIB else FPDIR + lib + '.pretty', name); assert fp, p['fp']
        fp.SetFPIDAsString(p['fp']); fp.SetReference(p['ref']); fp.SetValue(p['value'])
        fp.SetPath(pcbnew.KIID_PATH('/%s/%s' % (b.root, p['uuid'])))
        if p['dnp']: fp.SetDNP(True)
        fp.SetPosition(mmv(0, 0)); brd.Add(fp)
        if p['mpn']: fp.SetField('MPN', p['mpn']); fp.GetField('MPN').SetVisible(False)
        if p['lcsc']: fp.SetField('LCSC', p['lcsc']); fp.GetField('LCSC').SetVisible(False)
        if p['side'] == 'B': fp.Flip(mmv(0, 0), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)   # leaves the footprint at 180 degrees
        fp.SetOrientationDegrees(fp.GetOrientationDegrees() + p['rot'])
        bb = crtyd(fp); w, h = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight()); ox, oy = pcbnew.ToMM(bb.GetCenter().x), pcbnew.ToMM(bb.GetCenter().y)
        if p['at']:
            x, y = p['at'] if p['origin'] else (p['at'][0] - ox, p['at'][1] - oy)
        else:
            c = p['cell']; assert c is not None, 'no placement for %s' % p['ref']
            if c.after is not None: c.y = c.cy = c.after.cy + c.after.rh + c.margin; c.after = None
            c.cx += p['sp']
            if p['nl'] or (c.cx + w > c.x + c.w + 0.01 and c.cx > c.x): c.cx = c.x + p['sp']; c.cy += c.rh + c.gap; c.rh = 0.0
            x, y = c.cx + w / 2 - ox, c.cy + h / 2 - oy; c.cx += w + c.gap; c.rh = max(c.rh, h)
        fp.SetPosition(mmv(x, y))
        for pad in fp.Pads():
            n = p['padnets'].get(pad.GetNumber())
            if n is None:
                for pin in p['pins']:
                    if pin['number'] == pad.GetNumber(): n = pin_net(p, pin); break
            if n: pad.SetNet(net(n))
            else:
                pin = next((q for q in p['pins'] if q['number'] == pad.GetNumber()), None)
                if pin and pad.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH:
                    nm = pin['name'].replace('/', '{slash}')
                    un = 'unconnected-(%s-%sPad%s)' % (p['ref'], nm + '-' if nm not in ('', '~') else '', pin['number'])
                    ni = pcbnew.NETINFO_ITEM(brd, un); brd.Add(ni); pad.SetNet(ni); nets_by_name[un] = ni
        fp.Reference().SetTextSize(mmv(0.6, 0.6)); fp.Reference().SetTextThickness(pcbnew.FromMM(0.1))
        fp.Reference().SetLayer(pcbnew.B_Fab if p['side'] == 'B' else pcbnew.F_Fab)   # too dense for silk references: they live on the fab layers
        placed.append((p, fp))
    for i, (x, y, d) in enumerate(b.holes):
        lib, name = d.split(':') if ':' in d else ('MountingHole', 'MountingHole_' + d)     # a size from KiCad's MountingHole library, or lib:footprint
        fp = pcbnew.FootprintLoad(fplib if lib == LIB else FPDIR + lib + '.pretty', name); fp.SetReference('H%d' % (i + 1)); fp.SetValue(name)
        fp.SetFPIDAsString('%s:%s' % (lib, name)); fp.SetPosition(mmv(x, y)); fp.Reference().SetVisible(False); fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_BOARD_ONLY | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES); brd.Add(fp)
    for txt, x, y, layer, sz, *rot in b.texts:
        t = pcbnew.PCB_TEXT(brd); t.SetText(txt); t.SetLayer({'F.SilkS': pcbnew.F_SilkS, 'B.SilkS': pcbnew.B_SilkS, 'F.Cu': pcbnew.F_Cu, 'B.Cu': pcbnew.B_Cu}[layer]); t.SetPosition(mmv(x, y)); t.SetTextSize(mmv(sz, sz)); t.SetTextThickness(pcbnew.FromMM(sz * 0.15))
        if rot: t.SetTextAngleDegrees(rot[0])
        if layer.startswith('B.'): t.SetMirrored(True)
        brd.Add(t)
    e = pcbnew.PCB_SHAPE(brd); e.SetShape(pcbnew.SHAPE_T_RECT); e.SetStart(mmv(b.x0, b.y0)); e.SetEnd(mmv(b.x1, b.y1)); e.SetLayer(pcbnew.Edge_Cuts); e.SetWidth(pcbnew.FromMM(0.1)); brd.Add(e)
    def poly(r): return [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])] if isinstance(r[0], (int, float)) else list(r)
    def add_zone(layer, n, r, name, thermal=False):
        z = pcbnew.ZONE(brd); z.SetLayer(LAYER[layer]); z.SetNet(net(n)); o = z.Outline(); o.NewOutline()
        for x, y in poly(r): o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        z.SetZoneName(name); z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL if thermal else pcbnew.ZONE_CONNECTION_FULL)
        z.SetMinThickness(pcbnew.FromMM(0.2)); z.SetLocalClearance(pcbnew.FromMM(0.2)); z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); brd.Add(z); return z
    for i, (layer, n, r) in enumerate(b.planes): add_zone(layer, n, r, '%s_%s' % (n, layer)).SetAssignedPriority(i)
    for i, (layer, r) in enumerate([(None, r) for r in b.keepouts] + b.no_tracks):
        ka = pcbnew.ZONE(brd); ka.SetIsRuleArea(True); ka.SetDoNotAllowTracks(True); ka.SetDoNotAllowVias(True); ka.SetDoNotAllowZoneFills(layer is None)
        ka.SetDoNotAllowPads(False); ka.SetDoNotAllowFootprints(False)   # a part can sit in its own keepout (chip antenna)
        if layer: ka.SetLayer(LAYER[layer])
        else: ka.SetLayerSet(pcbnew.LSET.AllCuMask(b.layers))
        o = ka.Outline(); o.NewOutline()
        for x, y in [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]: o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        ka.SetZoneName('keepout%d' % i); brd.Add(ka)
    PLANE = {}                                        # net -> [(layer id, rect)]
    for i, (layer, n, r) in enumerate(b.planes): PLANE.setdefault(n, []).append((LAYER[layer], poly(r), i))
    def pin1(x, y, pg):
        c = False
        for (x1, y1), (x2, y2) in zip(pg, pg[1:] + pg[:1]):
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): c = not c
        return c
    def rin(x, y, pg, m=0.6): return all(pin1(x + dx, y + dy, pg) for dx, dy in ((m, 0), (-m, 0), (0, m), (0, -m)))

    # self-check: courtyard overlaps per side and parts over the edge
    boxes = []
    for p, fp in placed:
        bb = crtyd(fp); pth = [pad.GetBoundingBox() for pad in fp.Pads() if pad.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
        boxes.append((p, [pcbnew.ToMM(v) for v in (bb.GetLeft(), bb.GetTop(), bb.GetRight(), bb.GetBottom())],
                      [[pcbnew.ToMM(v) for v in (q.GetLeft() - 200000, q.GetTop() - 200000, q.GetRight() + 200000, q.GetBottom() + 200000)] for q in pth]))
    def hit(a, c): return a[0] < c[2] - 0.01 and c[0] < a[2] - 0.01 and a[1] < c[3] - 0.01 and c[1] < a[3] - 0.01
    bad = 0
    for i, (p, r, pth) in enumerate(boxes):
        if not (p['origin'] or p['edge']) and (r[0] < b.x0 + 0.2 or r[1] < b.y0 + 0.2 or r[2] > b.x1 - 0.2 or r[3] > b.y1 - 0.2): print('  EDGE', p['ref'], [round(v, 1) for v in r]); bad += 1
        for q, r2, pth2 in boxes[i + 1:]:
            if (p['side'] == q['side'] and hit(r, r2)) or (p['side'] != q['side'] and (any(hit(h, r2) for h in pth) or any(hit(h, r) for h in pth2))): print('  OVERLAP', p['ref'], q['ref']); bad += 1
    for c in b.cells.values(): print('  cell %-8s %s x %5.1f..%5.1f  y %5.1f..%5.1f' % (c.name, c.side, c.x, c.x + c.w, c.y, c.cy + c.rh))
    print('%s pcb: %d footprints, %d nets, %d placement issues' % (b.key, len(placed), len(nets), bad))
    def lay_pre():
        """The hand-routed tracks and vias from the design tables. Calling it again only locks what is already there."""
        def same(p, q): return abs(p.x - q.x) < 10000 and abs(p.y - q.y) < 10000
        old_t = [t for t in brd.Tracks() if t.GetClass() == 'PCB_TRACK']; old_v = [t for t in brd.Tracks() if t.GetClass() == 'PCB_VIA']
        def pad_of(ref):
            r, num = ref.split('.'); fp = brd.FindFootprintByReference(r); assert fp, ref
            return max((p for p in fp.Pads() if p.GetNumber() == num), key=lambda p: p.GetBoundingBox().GetWidth() * p.GetBoundingBox().GetHeight())
        def track(ni, a, c, w, layer):
            for t in old_t:
                if t.GetLayer() == layer and t.GetNetCode() == ni.GetNetCode() and ((same(t.GetStart(), a) and same(t.GetEnd(), c)) or (same(t.GetStart(), c) and same(t.GetEnd(), a))): t.SetLocked(True); return
            t = pcbnew.PCB_TRACK(brd); t.SetStart(a); t.SetEnd(c); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(layer); t.SetNet(ni); t.SetLocked(True); brd.Add(t)
        def via(ni, a, d, drill):
            for v in old_v:
                if v.GetNetCode() == ni.GetNetCode() and same(v.GetPosition(), a): v.SetLocked(True); return
            v = pcbnew.PCB_VIA(brd); v.SetPosition(a); v.SetDrill(pcbnew.FromMM(drill)); v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(d)); v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(ni); v.SetLocked(True); brd.Add(v)
        for n, w, pts in b.pre:
            ni = net(n); last = None; layer = pcbnew.F_Cu
            for pt in pts:
                if pt in ('F', 'B'): layer = pcbnew.F_Cu if pt == 'F' else pcbnew.B_Cu; continue
                if pt == 'via': via(ni, last, *(b.tight[1:] if b.tight else (b.via, b.via_drill))); continue
                if isinstance(pt, str):
                    pad = pad_of(pt); assert pad.GetNetname() == pcbname(n), '%s is on %s, not %s' % (pt, pad.GetNetname(), n); pt = pad.GetPosition()
                else: pt = mmv(*pt)
                if last is not None: track(ni, last, pt, w, layer)
                last = pt
        for n, x, y in b.stitch: via(net(n), mmv(x, y), b.via, b.via_drill)
    if not route: lay_pre()
    pcbnew.SaveBoard(path, brd)
    if not route: return path

    # ---- fan-out: every SMD pad on a plane net gets a stub and a via ----
    filled = [False]
    def in_plane(pos, n):
        if not filled[0]:
            x, y = pcbnew.ToMM(pos.x), pcbnew.ToMM(pos.y)
            return any(rin(x, y, r) for l, r, i in PLANE[n])
        return any(z.GetNetname() == n and z.HitTestFilledArea(l, pos, 0) for z in brd.Zones() if not z.GetIsRuleArea() for l, _, _ in PLANE[n] if z.IsOnLayer(l))
    def seg_dist(p, a, c):
        (ax, ay), (bx, by) = a, c; dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
        return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))
    def near(p, q, tol=0.02): return math.hypot(pcbnew.ToMM(p.x - q.x), pcbnew.ToMM(p.y - q.y)) < tol
    def segseg(a, c, e, f):
        def cross(o, p, q): return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
        if (cross(a, c, e) * cross(a, c, f) < 0) and (cross(e, f, a) * cross(e, f, c) < 0): return 0.0
        return min(seg_dist(a, e, f), seg_dist(c, e, f), seg_dist(e, a, c), seg_dist(f, a, c))
    def player(pad): return pcbnew.B_Cu if pad.GetParentFootprint().IsFlipped() else pcbnew.F_Cu   # pad.GetLayer() says F.Cu for flipped SMD pads too
    def pad_box(pad):   # bounding box, so custom shaped pads (SOT-89 tab) are covered; every part sits at a multiple of 90 degrees
        bb = pad.GetBoundingBox()
        return (pcbnew.ToMM(bb.GetCenter().x), pcbnew.ToMM(bb.GetCenter().y), pcbnew.ToMM(bb.GetWidth()) / 2, pcbnew.ToMM(bb.GetHeight()) / 2, 1.0, 0.0)
    def box_dist(pt, bx):
        cx, cy, hx, hy, c, sn = bx; dx, dy = pt[0] - cx, pt[1] - cy
        lx, ly = dx * c - dy * sn, dx * sn + dy * c
        return math.hypot(max(abs(lx) - hx, 0), max(abs(ly) - hy, 0))
    def seg_pts(a, c, step=0.12):
        n = max(1, int(math.hypot(c[0] - a[0], c[1] - a[1]) / step))
        return [(a[0] + (c[0] - a[0]) * i / n, a[1] + (c[1] - a[1]) * i / n) for i in range(n + 1)]
    def tracks_of(): return [t for t in brd.Tracks() if t.GetClass() == 'PCB_TRACK']
    def vias_of(): return [t for t in brd.Tracks() if t.GetClass() == 'PCB_VIA']
    def stub_state(pad):
        pp = pad.GetPosition(); stubs = [t for t in tracks_of() if t.GetNetname() == pad.GetNetname() and t.GetLayer() == player(pad) and (near(t.GetStart(), pp) or near(t.GetEnd(), pp))]
        for t in stubs:
            other = t.GetEnd() if near(t.GetStart(), pp) else t.GetStart()
            if any(near(v.GetPosition(), other) for v in vias_of()): return stubs, True
        return stubs, False
    def fanout(repair=False):
        pads_all = [(pad.GetNetname(), pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD, player(pad), pad_box(pad)) for fp in brd.GetFootprints() for pad in fp.Pads()]
        vias = [(pcbnew.ToMM(v.GetPosition().x), pcbnew.ToMM(v.GetPosition().y), v.GetNetname()) for v in vias_of()]
        tracks = [((pcbnew.ToMM(t.GetStart().x), pcbnew.ToMM(t.GetStart().y)), (pcbnew.ToMM(t.GetEnd().x), pcbnew.ToMM(t.GetEnd().y)), t.GetNetname(), pcbnew.ToMM(t.GetWidth()) / 2, t.GetLayer()) for t in tracks_of()]
        n_ok = 0; unresolved = []; vr = VIA / 2; tw = 0.125; m = CLEAR + 0.06
        wired = {pt for n, w, pts in b.pre for pt in pts if isinstance(pt, str) and '.' in pt}      # pads the design tables wire by hand
        for fp in brd.GetFootprints():
            c = fp.GetPosition(); pads = list(fp.Pads())
            for i, pad in enumerate(pads):
                n = pad.GetNetname()
                if n not in PLANE or pad.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or '%s.%s' % (fp.GetReference(), pad.GetNumber()) in wired: continue
                stubs, ok = stub_state(pad)
                if ok or (local and stubs): continue
                if repair:
                    for t in stubs: brd.Remove(t)
                lay = player(pad); pp = pad.GetPosition(); px, py = pcbnew.ToMM(pp.x), pcbnew.ToMM(pp.y); dx, dy = px - pcbnew.ToMM(c.x), py - pcbnew.ToMM(c.y)
                d0 = ((1 if dx > 0 else -1), 0) if abs(dx) > abs(dy) else (0, (1 if dy > 0 else -1)) if abs(dy) > 0.01 else (0, 1)
                if len(pads) >= 8: d0 = (-d0[0], -d0[1])   # ICs: under the body, the outside is for signals
                a0 = math.atan2(d0[1], d0[0]); dirs = [a0] + [a0 + k * math.pi / 8 for k in (1, -1, 2, -2, 3, -3, 4, -4, 6, -6, 8)]
                dists = (0.9, 1.2, 1.6, 2.0, 2.6, 3.2, 4.0) if (len(pads) < 8 or i % 2 == 0) else (1.6, 1.2, 2.0, 2.6, 0.9, 3.2, 4.0)
                near_pads = [q for q in pads_all if abs(q[3][0] - px) < 5.5 + q[3][2] and abs(q[3][1] - py) < 5.5 + q[3][3]]
                v = None
                for dist in dists:
                    for ang in dirs:
                        cand = (px + math.cos(ang) * dist, py + math.sin(ang) * dist); stub = ((px, py), cand); sp = seg_pts(*stub)
                        if any((pn != n or pth) and box_dist(cand, bx) < vr + m for pn, pth, pl, bx in near_pads): continue
                        if any(not pth and (pn != n or 4 * bx[2] * bx[3] < 8.0) and box_dist(cand, bx) < VIA_DRILL / 2 + 0.15 for pn, pth, pl, bx in near_pads): continue   # hole out of every SMD pad opening, own net too, except a big pad of its own net (QFN exposed pad)
                        if any(pn != n and (pl == lay or pth) and any(box_dist(q, bx) < tw + m for q in sp) for pn, pth, pl, bx in near_pads): continue
                        if any(math.hypot(cand[0] - w[0], cand[1] - w[1]) < 2 * vr + m or (w[2] != n and seg_dist(w[:2], *stub) < vr + tw + m) for w in vias): continue
                        if any(tn != n and (seg_dist(cand, sa, sb) < vr + hw + m or (tl == lay and segseg(sa, sb, *stub) < tw + hw + m)) for sa, sb, tn, hw, tl in tracks): continue
                        if not (b.x0 + 0.8 < cand[0] < b.x1 - 0.8 and b.y0 + 0.8 < cand[1] < b.y1 - 0.8) or not in_plane(mmv(*cand), n): continue
                        if any(r[0] - vr - 0.2 < cand[0] < r[2] + vr + 0.2 and r[1] - vr - 0.2 < cand[1] < r[3] + vr + 0.2 for r in b.keepouts + [r for l, r in b.no_tracks]): continue
                        v = cand; break
                    if v: break
                if not v: unresolved.append(fp.GetReference() + '-' + pad.GetNumber()); continue
                via = pcbnew.PCB_VIA(brd); via.SetPosition(mmv(*v)); via.SetDrill(pcbnew.FromMM(VIA_DRILL)); via.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(VIA)); via.SetViaType(pcbnew.VIATYPE_THROUGH)
                via.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); via.SetNet(pad.GetNet()); via.SetLocked(True); brd.Add(via)
                t = pcbnew.PCB_TRACK(brd); t.SetStart(pp); t.SetEnd(mmv(*v)); t.SetWidth(pcbnew.FromMM(0.25)); t.SetLayer(lay); t.SetNet(pad.GetNet()); t.SetLocked(True); brd.Add(t)
                vias.append((v[0], v[1], n)); tracks.append(((px, py), v, n, 0.125, lay)); n_ok += 1
        if unresolved: print('  plane pads left to the router:', ' '.join(unresolved))
        return n_ok, len(unresolved)
    stored = routes and os.path.exists(routes) and os.environ.get('REROUTE') != '1'
    local = stored and os.environ.get('REROUTE') == 'local'      # keep the stored routing, route only what a change left open
    if not stored: lay_pre(); print('%s fan-out vias: %d placed, %d left' % ((b.key,) + fanout())); pcbnew.SaveBoard(path, brd)

    # ---- freerouting ----
    dsn = os.path.join(outdir, b.proj + '.dsn'); ses = os.path.join(outdir, b.proj + '.ses')
    def open_count():
        pcbnew.ZONE_FILLER(brd).Fill(brd.Zones()); filled[0] = True; brd.BuildConnectivity()
        return brd.GetConnectivity().GetUnconnectedCount(False)
    def freeroute(n):
        assert pcbnew.ExportSpecctraDSN(brd, dsn)
        def inset(m):
            v = [float(q) for q in m.group(2).split()]; xs, ys = v[0::2], v[1::2]; k = EDGE_CLEAR * 1000
            ax, bx, ay, by = min(xs) + k, max(xs) - k, min(ys) + k, max(ys) - k
            return '%s%d %d  %d %d  %d %d  %d %d  %d %d)' % ((m.group(1),) + tuple(int(q) for q in (bx, ay, ax, ay, ax, by, bx, by, bx, ay)))
        t = open(dsn).read(); t2 = re.sub(r'(\(boundary\s*\(path pcb 0\s+)([-\d.\s]+)\)', inset, t, count=1); assert t2 != t
        open(dsn, 'w').write(t2)
        print('  freerouting %s (%s passes) ...' % (b.key, n)); sys.stdout.flush()
        log = open(os.path.join(outdir, 'freerouting.log'), 'a')
        # no display and a private session bus: freerouting 2.x opens its GUI on the desktop otherwise. It also drops an en/ log folder in its cwd.
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['env', '-u', 'DISPLAY', '-u', 'WAYLAND_DISPLAY', 'dbus-run-session', '--', 'java', '-Djava.awt.headless=true', '-jar', freerouting,
                            '--gui.enabled=false', '--usage_and_diagnostic_data.disable_analytics=true', '--router.automatic_neckdown=false'] + ([] if b.fr_fanout else ['--router.fanout.enabled=false']) + [
                            '-de', os.path.abspath(dsn), '-do', os.path.abspath(ses), '-mp', str(n), '-mt', '1', '-l', 'en'], check=True, timeout=7200, stdout=log, stderr=subprocess.STDOUT, cwd=tmp)
    def load_ses():
        assert os.path.getsize(ses) > 0, 'empty session file'
        assert pcbnew.ImportSpecctraSES(brd, ses)
        lay_pre()
        print('  post-route fan-out repair: %d placed, %d unresolved' % fanout(repair=True))
    if stored:
        print('  routing from %s (REROUTE=1 routes again)' % routes)
        rs = json.load(open(routes))
        if local:      # nets that are gone, and the plane stubs (locked, pad centre to via) of pads that are gone
            pads = [(pad.GetNetname(), pcbnew.ToMM(pad.GetPosition().x), pcbnew.ToMM(pad.GetPosition().y)) for fp in brd.GetFootprints() for pad in fp.Pads()]
            stale = [r for r in rs if r['t'] == 'track' and r['locked'] and not any(n == r['net'] and abs(x - r['x0']) < 0.01 and abs(y - r['y0']) < 0.01 for n, x, y in pads)]
            ends = {(r['net'], r['x1'], r['y1']) for r in stale}; n0 = len(rs)
            rs = [r for r in rs if r['net'] in nets_by_name and r not in stale and not (r['t'] == 'via' and r['locked'] and (r['net'], r['x'], r['y']) in ends)]     # a router's via at the end of a hand route stays
            print('  local: %d of %d stored tracks and vias dropped' % (n0 - len(rs), n0))
        for r in rs:
            if r['t'] == 'via':
                v = pcbnew.PCB_VIA(brd); v.SetPosition(mmv(r['x'], r['y'])); v.SetDrill(pcbnew.FromMM(r['drill'])); v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(r['d']))
                v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(nets_by_name[r['net']]); v.SetLocked(r['locked']); brd.Add(v)
            else:
                t = pcbnew.PCB_TRACK(brd); t.SetStart(mmv(r['x0'], r['y0'])); t.SetEnd(mmv(r['x1'], r['y1'])); t.SetWidth(pcbnew.FromMM(r['w'])); t.SetLayer(LAYER[r['layer']])
                t.SetNet(nets_by_name[r['net']]); t.SetLocked(r['locked']); brd.Add(t)
        lay_pre()
        if local: print('  local fan-out vias: %d placed, %d left' % fanout())
        if local and os.environ.get('ROUTE_OPEN'):      # freerouting for what is open, with the stored routing locked so it stays put
            # ROUTE_OPEN=x0,y0,x1,y1: the unlocked stored tracks with both ends in that box are the router's to move too
            box = [float(v) for v in os.environ['ROUTE_OPEN'].split(',')] if ',' in os.environ['ROUTE_OPEN'] else None
            mm = lambda p: (round(pcbnew.ToMM(p.x), 2), round(pcbnew.ToMM(p.y), 2))
            def ends(t): return [mm(t.GetPosition())] if t.GetClass() == 'PCB_VIA' else sorted((mm(t.GetStart()), mm(t.GetEnd())))
            def key(t): return (t.GetNetname(),) + ((t.GetLayer(),) if t.GetClass() != 'PCB_VIA' else ()) + tuple(ends(t))
            def free(t): return box is not None and all(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in ends(t))
            was = {key(t): t.IsLocked() for t in brd.Tracks()}
            for t in brd.Tracks(): t.SetLocked(t.IsLocked() or not free(t))
            held = {key(t) for t in brd.Tracks() if t.IsLocked()}
            open(os.path.join(outdir, 'freerouting.log'), 'w').close(); freeroute(passes); load_ses()
            now = {key(t) for t in brd.Tracks()}; lost = [k for k in held if k not in now]
            assert not lost, 'freerouting moved %d locked items, e.g. %s' % (len(lost), lost[:3])
            for t in brd.Tracks(): t.SetLocked(was.get(key(t), False))
            print('  %d connections open after freerouting' % open_count())
    else:
        if os.path.exists(ses) and os.environ.get('REROUTE') != '1': print('  reusing %s (REROUTE=1 routes again)' % ses)
        else: open(os.path.join(outdir, 'freerouting.log'), 'w').close(); freeroute(passes)
        load_ses(); print('  %d connections open after freerouting' % open_count())
        smd = [(pad, pad.GetNetname()) for fp in brd.GetFootprints() for pad in fp.Pads() if pad.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
        for v in vias_of():   # vias the router left with a track on one layer only
            layers = {t.GetLayer() for t in tracks_of() if near(v.GetPosition(), t.GetStart()) or near(v.GetPosition(), t.GetEnd())}
            layers |= {player(pad) for pad, n in smd if n == v.GetNetname() and pad.HitTest(v.GetPosition())}
            if len(layers) < 2 and v.GetNetname() not in PLANE: brd.Remove(v)
    for i, (layer, n, r) in enumerate(b.pours if stored and not local else []): add_zone(layer, n, r, '%s_pour_%s' % (n, layer)).SetAssignedPriority(i)
    pcbnew.ZONE_FILLER(brd).Fill(brd.Zones()); filled[0] = True
    pcbnew.SaveBoard(path, brd)
    print('%s routed: %d track segments, %d vias' % (b.key, len(tracks_of()), len(vias_of())))
    return path

def add_pours(b, path):
    """ground pours on the signal layers of a routed board. Last, because a pad that has no via to its plane looks connected under a pour."""
    import pcbnew
    brd = pcbnew.LoadBoard(path)
    LAYER = {'F.Cu': pcbnew.F_Cu, 'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu, 'In3.Cu': pcbnew.In3_Cu, 'In4.Cu': pcbnew.In4_Cu, 'B.Cu': pcbnew.B_Cu}
    for i, (layer, n, r) in enumerate(b.pours):
        z = pcbnew.ZONE(brd); z.SetLayer(LAYER[layer]); z.SetNet(brd.FindNet(n)); o = z.Outline(); o.NewOutline()
        for x, y in ([(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])] if isinstance(r[0], (int, float)) else r): o.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
        z.SetZoneName('%s_pour_%s' % (n, layer)); z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL); z.SetMinThickness(pcbnew.FromMM(0.2)); z.SetLocalClearance(pcbnew.FromMM(0.2))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS); z.SetAssignedPriority(i); brd.Add(z)
    pcbnew.ZONE_FILLER(brd).Fill(brd.Zones()); pcbnew.SaveBoard(path, brd)

def save_routes(path, routes):
    """every track and via of a routed board, so a rebuild puts back exactly this routing"""
    import pcbnew
    brd = pcbnew.LoadBoard(path); mm = pcbnew.ToMM; out = []
    for t in brd.Tracks():
        if t.GetClass() == 'PCB_VIA': out.append(dict(t='via', net=t.GetNetname(), x=mm(t.GetPosition().x), y=mm(t.GetPosition().y), d=mm(t.GetWidth(pcbnew.F_Cu)), drill=mm(t.GetDrill()), locked=t.IsLocked()))
        else: out.append(dict(t='track', net=t.GetNetname(), layer=t.GetLayerName(), x0=mm(t.GetStart().x), y0=mm(t.GetStart().y), x1=mm(t.GetEnd().x), y1=mm(t.GetEnd().y), w=mm(t.GetWidth()), locked=t.IsLocked()))
    open(routes, 'w').write('[\n' + ',\n'.join(json.dumps(r) for r in out) + '\n]\n')
    print('  %d tracks and vias stored in %s' % (len(out), os.path.basename(routes)))

def drc(path, parity=True):
    """kicad-cli DRC, returns {type: count} and prints a summary"""
    rep = path.replace('.kicad_pcb', '-drc.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm'] + (['--schematic-parity'] if parity else []) + ['-o', rep, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    r = json.load(open(rep)); cnt = {}
    for k in ('violations', 'unconnected_items', 'schematic_parity'):
        for v in r.get(k, []): cnt[(k[:5], v['severity'], v['type'])] = cnt.get((k[:5], v['severity'], v['type']), 0) + 1
    for k, n in sorted(cnt.items(), key=lambda kv: -kv[1]): print('  DRC %-6s %-8s %-32s %d' % (k + (n,)))
    return cnt

def fab(b, path, out, corr=None):
    """gerbers + drill (zipped), position file and BOM for one board. corr: ref -> {delta, origin_mm, fp, lcsc} from
    tools/jlcrot.py, turns and moves each CPL row onto JLC's own footprint"""
    import csv, zipfile
    import shutil
    g = os.path.join(out, 'gerber'); shutil.rmtree(g, ignore_errors=True); os.makedirs(g)   # nothing stale goes into the zip
    q = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    paste = ','.join('%s.Paste' % sd for sd in 'FB' if any(p['side'] == sd and p['lcsc'] and not p['dnp'] for p in b.parts))   # no stencil for a side nothing is assembled on
    subprocess.run(['kicad-cli', 'pcb', 'export', 'gerbers', '--layers', 'F.Cu,%s,B.Cu,%s,F.SilkS,B.SilkS,F.Mask,B.Mask,Edge.Cuts' % (','.join('In%d.Cu' % i for i in range(1, b.layers - 1)), paste),
                    '--subtract-soldermask', '--no-protel-ext', '-o', g + '/', path], **q)
    # no drill maps: their legend is drawn outside the board and JLC sizes the board from every file in the zip
    subprocess.run(['kicad-cli', 'pcb', 'export', 'drill', '--format', 'excellon', '--excellon-separate-th', '-o', g + '/', path], **q)
    with zipfile.ZipFile(os.path.join(out, b.proj + '-gerber.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(g)): z.write(os.path.join(g, f), f)
    pos = os.path.join(out, b.proj + '-pos.csv')
    subprocess.run(['kicad-cli', 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both', '--exclude-dnp', '-o', pos, path], **q)
    rows = list(csv.reader(open(pos)))
    jlc = {p['ref']: p for p in b.parts if p['lcsc'] and not p['dnp']}
    corr = corr or {}; stale = []
    def fix(r):
        c = corr.get(r[0]); p = jlc[r[0]]
        if not c or c.get('lcsc') != p['lcsc'] or c.get('fp') != p['fp'].split(':')[-1]: stale.append(r[0]); return r
        k = float(r[5]); a = math.radians(k); ox, oy = c['origin_mm']
        dx, dy = ox * math.cos(a) + oy * math.sin(a), -ox * math.sin(a) + oy * math.cos(a)     # JLC's origin on the board, KiCad frame (y down)
        rr = (k - c['delta']) % 360
        return [r[0], r[1], r[2], '%.4f' % (float(r[3]) + dx), '%.4f' % (float(r[4]) - dy), '%g' % (rr - 360 if rr > 180 else rr), r[6]]
    with open(os.path.join(out, b.proj + '-cpl-jlc.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['Designator', 'Val', 'Package', 'Mid X', 'Mid Y', 'Rotation', 'Layer']); w.writerows(fix(r) for r in rows[1:] if r[0] in jlc)
    if stale: print('  NO JLC placement correction for (run tools/jlcrot.py):', ' '.join(sorted(stale)))
    groups = {}; hand = []
    for p in b.parts:
        if p['lib'] == 'power' or not p['fp'] or p['dnp']: continue
        if not p['lcsc']: hand.append(p['ref'] + ' ' + p['value']); continue
        groups.setdefault((p['value'], p['fp'].split(':')[1], p['lcsc']), []).append(p['ref'])
    def key(r): m = re.match(r'([A-Za-z_]+)(\d+)', r); return (m.group(1), int(m.group(2)))
    with open(os.path.join(out, b.proj + '-bom.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['Comment', 'Designator', 'Footprint', 'LCSC Part #'])
        for (v, fp, lc), refs in sorted(groups.items(), key=lambda kv: key(sorted(kv[1], key=key)[0])):
            w.writerow([v, ','.join(sorted(refs, key=key)), fp, lc])
    if hand: print('  not assembled by JLC (no LCSC part):', ', '.join(hand))
    print('%s fab: %d gerber files, %d placements, %d BOM lines -> %s' % (b.key, len(os.listdir(g)), len(rows) - 1, len(groups), out))
