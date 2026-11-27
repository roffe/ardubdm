#!/usr/bin/env python3
"""JLC placement corrections: python3 tools/jlcrot.py [board.kicad_pcb [corrections.json]]

JLC draws their own (EasyEDA) footprint at the CPL position and rotation. For every part with an LCSC number this
compares that footprint's pads with the KiCad footprint's, by pad number, and finds the rotation that lines them up
and the offset between KiCad's anchor and JLC's origin. Writes tools/jlc_corrections.json, which kigen.fab() applies
to the CPL. A correction belongs to a footprint and an LCSC part, so what is already in that file is reused and only new
combinations are fetched (delete the file to fetch everything again). EasyEDA footprints are cached in tools/jlc_footprints.json.

Diodes and LEDs are matched by pin name, not number: JLC's parts number anode and cathode either way round (the red KT-0603R has
pin 1 as the anode, its green and blue sisters as the cathode), KiCad's footprints always have the cathode on pad 1."""
import json, math, os, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, 'jlc_footprints.json')
OUT = os.path.join(HERE, 'jlc_corrections.json')
MIL10 = 0.254       # EasyEDA unit

def easyeda_pads(lcsc, cache):
    if lcsc not in cache or 'pins' not in cache[lcsc]:
        url = 'https://easyeda.com/api/products/%s/components?version=6.4.19.5' % lcsc
        d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'curl/8.0'}), timeout=30))
        pk = d['result']['packageDetail']; ds = pk['dataStr']
        hx, hy = float(ds['head']['x']), float(ds['head']['y']); pads = []
        for s in ds['shape']:
            f = s.split('~')
            if f[0] == 'PAD': pads.append((f[8], (float(f[2]) - hx) * MIL10, (float(f[3]) - hy) * MIL10, float(f[4]) * float(f[5]) * MIL10 ** 2))
        pins = [(q[4].split('~')[4], q[3].split('~')[4]) for q in (s.split('^^') for s in d['result']['dataStr']['shape'] if s.startswith('P~'))]      # (number, name) of the symbol's pins
        cache[lcsc] = {'package': pk.get('title'), 'pads': pads, 'pins': pins}
    return cache[lcsc]

def rot(x, y, deg):      # KiCad's sense: positive is counter-clockwise on screen, y down
    a = math.radians(deg); return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)

def fit(kp, jp):
    """rotation delta (JLC footprint = KiCad footprint turned by delta) and JLC's origin in KiCad footprint coordinates"""
    common = sorted(set(kp) & set(jp))
    if len(common) < 2: return None
    best = None
    for d in (0, 90, 180, 270):
        r = {n: rot(*kp[n], d) for n in common}
        ox = sum(jp[n][0] - r[n][0] for n in common) / len(common); oy = sum(jp[n][1] - r[n][1] for n in common) / len(common)
        err = max(math.hypot(r[n][0] + ox - jp[n][0], r[n][1] + oy - jp[n][1]) for n in common)
        if best is None or err < best[1]: best = (d, err, ox, oy)
    d, err, ox, oy = best
    return d, err, rot(-ox, -oy, -d), len(common)     # JLC origin in the KiCad frame: undo the shift, then the turn

def main(path, out=OUT):
    import pcbnew
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    old = json.load(open(out)) if os.path.exists(out) else {}
    brd = pcbnew.LoadBoard(path); res = {}; seen = {'%s|%s' % (r['fp'], r['lcsc']): r for r in old.values() if 'error' not in r}
    for fp in brd.GetFootprints():
        lcsc = fp.GetFieldText('LCSC') if fp.HasField('LCSC') else ''
        if not lcsc or fp.IsDNP(): continue
        key = '%s|%s' % (fp.GetFPIDAsString().split(':')[-1], lcsc)
        polar = fp.GetFPIDAsString().split(':')[0] in ('Diode_SMD', 'LED_SMD')
        if key in seen and (not polar or 'cathode' in seen[key]): res[fp.GetReference()] = seen[key]; continue
        o = fp.GetOrientationDegrees(); c = fp.GetPosition()
        kp = {}; ka = {}
        for p in fp.Pads():   # back to the footprint's own frame, at 0 degrees; of pads sharing a number the biggest soldered one counts (not exposed pad vias, not a feed strip)
            x, y = pcbnew.ToMM(p.GetPosition().x - c.x), pcbnew.ToMM(p.GetPosition().y - c.y)
            a = pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).x) * pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).y) + (1000 if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD else 0)
            if a > ka.get(p.GetNumber(), -1): ka[p.GetNumber()] = a; kp[p.GetNumber()] = rot(x, y, -o)
        e = easyeda_pads(lcsc, cache)
        jp = {}; ja = {}
        for n, x, y, a in e['pads']:
            if a > ja.get(n, -1): ja[n] = a; jp[n] = (x, y)
        r = {'fp': fp.GetFPIDAsString().split(':')[-1], 'lcsc': lcsc, 'jlc_package': e['package']}
        if polar and len(jp) == 2:
            k = [n for n, nm in e['pins'] if nm.upper() in ('K', 'C', 'CATHODE', '-')]; a = [n for n, nm in e['pins'] if nm.upper() in ('A', 'ANODE', '+')]
            if len(k) == 1 and len(a) == 1: jp = {'1': jp[k[0]], '2': jp[a[0]]}; r['cathode'] = 'JLC pin %s' % k[0]
            else: r['cathode'] = 'no pin names (%s)' % ', '.join('%s=%s' % q for q in e['pins'])
        f = fit(kp, jp)
        if f is None: r['error'] = 'pad numbers differ: kicad %s, jlc %s' % (sorted(kp)[:6], sorted(jp)[:6])
        else:
            d, err, (ox, oy), n = f
            r.update(delta=d, fit_mm=round(err, 3), origin_mm=(round(ox, 3), round(oy, 3)), pads=n)
        seen[key] = r; res[fp.GetReference()] = r
    json.dump(cache, open(CACHE, 'w'), indent=1)
    json.dump(res, open(out, 'w'), indent=1, sort_keys=True)
    return res

if __name__ == '__main__':
    res = main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'kicad', 'main', 'saabdiag.kicad_pcb'), *sys.argv[2:3])
    for ref, r in sorted(res.items(), key=lambda kv: (kv[1].get('delta', -1) == 0 and not kv[1].get('error'), kv[0])):
        if 'error' in r: print('%-5s %-38s %s' % (ref, r['fp'][:38], r['error']))
        else: print('%-5s %-38s turn %3d  fit %.2f mm  origin %s  (%s)%s' % (ref, r['fp'][:38], r['delta'], r['fit_mm'], r['origin_mm'], r['jlc_package'], '  cathode: ' + r['cathode'] if 'cathode' in r else ''))
