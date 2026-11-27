#!/usr/bin/env python3
"""Grid router for the handful of connections freerouting gives up on.

finish(pcb_path, board) loads the routed board, asks kicad-cli DRC what is still unconnected and routes each of
those with A* on a 0.05 mm grid over the board's signal layers (through vias between them), keeping the net class
clearance to everything that is not the same net. A pad on a plane net only needs a via.

A pad that is boxed in by a small signal net gets one more chance: at most once per round the path may run through
that net, which is then taken out whole (never single segments: that leaves stubs and crossings) and comes back as
open in the next round. A net is ripped once at most and a net that was routed this way is never ripped, so it
cannot ping-pong. The board with the fewest open connections is the one that is kept.
Zones are ignored and refilled afterwards.
"""
import heapq, json, math, os, re, shutil, subprocess
from array import array

GRID = 0.05
MULTI = 65535
RIP = 150          # cost of running through a net that can be ripped up, in cells

def finish(path, b, rounds=10, log=print):
    import pcbnew
    mm = pcbnew.ToMM
    taboo = set(); best_n = 10 ** 9; keep = path + '.best'
    for rnd in range(rounds + 1):
        rep = path.replace('.kicad_pcb', '-open.json')
        subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm', '-o', rep, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        todo = json.load(open(rep)).get('unconnected_items', []); os.remove(rep)
        if len(todo) < best_n: best_n = len(todo); shutil.copyfile(path, keep)
        if not todo or rnd == rounds: break
        brd = pcbnew.LoadBoard(path)
        names = ['F.Cu'] + b.inner_signal + ['B.Cu']
        lid = {'F.Cu': pcbnew.F_Cu, 'In1.Cu': pcbnew.In1_Cu, 'In2.Cu': pcbnew.In2_Cu, 'In3.Cu': pcbnew.In3_Cu, 'In4.Cu': pcbnew.In4_Cu, 'B.Cu': pcbnew.B_Cu}
        L = len(names); lay_of = {lid[n]: i for i, n in enumerate(names)}
        nx, ny = int(round((b.x1 - b.x0) / GRID)), int(round((b.y1 - b.y0) / GRID))
        w = b.track; cl, vd, vdrill = b.tight or (b.clear, b.via, b.via_drill); vr = vd / 2
        rt, rv = w / 2 + cl + 0.04, vr + cl + 0.04
        tg = [array('H', bytes(2 * nx * ny)) for _ in range(L)]      # who blocks a track centre here: 0, a net code, or MULTI
        kg = [array('H', bytes(2 * nx * ny)) for _ in range(L)]      # the same for the tracks and vias of nets that may be ripped up
        planes = {n for _, n, _ in b.planes}
        vg = array('H', bytes(2 * nx * ny))                           # same for a via centre, over all layers
        def cell(x, y): return int((x - b.x0) / GRID), int((y - b.y0) / GRID)
        def mark(g, code, dist, x0, y0, x1, y1, r):
            i0, j0 = cell(x0 - r, y0 - r); i1, j1 = cell(x1 + r, y1 + r)
            for j in range(max(j0, 0), min(j1, ny - 1) + 1):
                cy = b.y0 + (j + 0.5) * GRID; row = j * nx
                for i in range(max(i0, 0), min(i1, nx - 1) + 1):
                    if dist(b.x0 + (i + 0.5) * GRID, cy) < r:
                        k = row + i; o = g[k]
                        if o == 0: g[k] = code
                        elif o != code: g[k] = MULTI
        def box(cx, cy, hx, hy, c, s):
            def d(x, y):
                dx, dy = x - cx, y - cy; lx, ly = dx * c - dy * s, dx * s + dy * c
                return math.hypot(max(abs(lx) - hx, 0), max(abs(ly) - hy, 0))
            e = math.hypot(hx, hy); return d, cx - e, cy - e, cx + e, cy + e
        def seg(ax, ay, bx, by, hw):
            dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
            def d(x, y):
                t = 0 if L2 == 0 else max(0, min(1, ((x - ax) * dx + (y - ay) * dy) / L2))
                return math.hypot(x - ax - t * dx, y - ay - t * dy) - hw
            return d, min(ax, bx) - hw, min(ay, by) - hw, max(ax, bx) + hw, max(ay, by) + hw
        def add(code, layers, shape, g=None):
            d, x0, y0, x1, y1 = shape
            for l in layers: mark((g or tg)[l], code, d, x0, y0, x1, y1, rt)
            mark(vg, code, d, x0, y0, x1, y1, rv)
        allL = range(L)
        codes = {brd.FindNet(c).GetNetname(): c for c in range(brd.GetNetCount()) if brd.FindNet(c)}
        npads = {}
        for fp in brd.GetFootprints():
            for pad in fp.Pads(): npads[pad.GetNetCode()] = npads.get(pad.GetNetCode(), 0) + 1
        fixed = planes | set(b.power_class) | {'/' + n for n in b.power_class} | {x for n, w, pts in b.pre for x in (n, '/' + n)} | taboo      # hand-wired nets are never taken out
        soft = {c for n, c in codes.items() if c and npads.get(c, 9) <= 3 and n not in fixed and not n.startswith('/OBD')}      # two and three pad signal nets: rippable
        wires = []; own_via = {}      # cell -> net code of a via that is already there
        segs = {}; viaat = {}         # net code -> track segments / via centres, to see whether a plane pad already reaches a via
        smd = set()                   # cells inside an SMD pad: a new via there would take the solder
        for fp in brd.GetFootprints():
            for pad in fp.Pads():
                bb = pad.GetBoundingBox(); px, py = mm(bb.GetCenter().x), mm(bb.GetCenter().y)
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                    add(MULTI, allL, box(px, py, mm(pad.GetDrillSize().x) / 2 + 0.1, mm(pad.GetDrillSize().y) / 2 + 0.1, 1, 0)); continue
                code = pad.GetNetCode() or MULTI
                sh = box(px, py, mm(bb.GetWidth()) / 2, mm(bb.GetHeight()) / 2, 1, 0)
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH: add(code, allL, sh)
                else:
                    l = lay_of[pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu]; add(code, [l], sh)
                    if mm(bb.GetWidth()) * mm(bb.GetHeight()) >= 8.0: continue   # a big pad (QFN exposed pad) may take a via of its own net
                    km = vdrill / 2 + 0.15   # the via hole stays out of the pad's solder mask opening
                    (i0, j0), (i1, j1) = cell(mm(bb.GetLeft()) - km, mm(bb.GetTop()) - km), cell(mm(bb.GetRight()) + km, mm(bb.GetBottom()) + km)
                    smd.update((i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1))
        for t in brd.Tracks():
            g = kg if t.GetNetCode() in soft and not t.IsLocked() else tg
            if g is kg: wires.append(t)
            if t.GetClass() == 'PCB_VIA':
                vx, vy = mm(t.GetPosition().x), mm(t.GetPosition().y); add(t.GetNetCode(), allL, seg(vx, vy, vx, vy, mm(t.GetWidth(pcbnew.F_Cu)) / 2), g)
                if g is tg: own_via[cell(vx, vy)] = (t.GetNetCode(), vx, vy)
                viaat.setdefault(t.GetNetCode(), []).append((vx, vy))
            elif t.GetLayer() in lay_of:
                add(t.GetNetCode(), [lay_of[t.GetLayer()]], seg(mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y), mm(t.GetWidth()) / 2), g)
                segs.setdefault(t.GetNetCode(), []).append((mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)))
        for (i, j), (c, vx, vy) in own_via.items():      # a new via never lands on or beside an existing one; a layer change at one reuses it
            mark(vg, MULTI, lambda px, py, vx=vx, vy=vy: math.hypot(px - vx, py - vy), vx, vy, vx, vy, 2 * vr + 0.25)
        e = 0.4 - cl    # tracks and vias stay 0.4 mm off the board edge and out of the keepouts
        for x0, y0, x1, y1 in [(b.x0 - 1, b.y0 - 1, b.x1 + 1, b.y0), (b.x0 - 1, b.y1, b.x1 + 1, b.y1 + 1), (b.x0 - 1, b.y0, b.x0, b.y1), (b.x1, b.y0, b.x1 + 1, b.y1)]:
            add(MULTI, allL, box((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 + e, (y1 - y0) / 2 + e, 1, 0))
        for x0, y0, x1, y1 in b.keepouts: add(MULTI, allL, box((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, 1, 0))
        for layer, (x0, y0, x1, y1) in b.no_tracks: add(MULTI, [lay_of[brd.GetLayerID(layer)]], box((x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2, 1, 0))
        def item(it):
            d = it['description']; m = re.search(r'\[([^\]]+)\]', d)
            if not m or d.startswith('Zone'): return None
            ls = [names.index(n) for n in re.findall(r'(\w+\.Cu)', d) if n in names]
            if d.startswith('PTH') or d.startswith('Via') or not ls: ls = list(allL)
            return m.group(1), ls, cell(it['pos']['x'], it['pos']['y'])
        xy = lambda n: (b.x0 + (n[1] + 0.5) * GRID, b.y0 + (n[2] + 0.5) * GRID)
        V = lambda x, y: pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y))
        kill = []
        def route(net, code, A, goal_cell, goal_layers, to_plane, posA, posB, rip=False):
            """A* from item A to item B, or to the nearest spot a via fits when the net has a plane. Returns True when copper was added."""
            def cost(l, k):      # None = blocked
                o = tg[l][k]
                if o and o != code: return None
                o = kg[l][k]
                if o == 0 or o == code: return 0
                return RIP if rip and o != MULTI else None
            goal = set() if to_plane else {(l, goal_cell[0], goal_cell[1]) for l in goal_layers}
            gx, gy = goal_cell if not to_plane else A[2]
            h = (lambda i, j: 0.0) if to_plane else (lambda i, j: math.hypot(i - gx, j - gy))
            start = [(l, A[2][0], A[2][1]) for l in A[1]]
            best = {q: 0.0 for q in start}; prev = {}; heap = [(h(q[1], q[2]), 0.0, q) for q in start]; heapq.heapify(heap); end = None
            while heap:
                f, g, n = heapq.heappop(heap)
                l, i, j = n; k = j * nx + i
                if g > best.get(n, 1e18): continue
                if n in goal or (to_plane and vg[k] in (0, code) and g > 14 and (i, j) not in smd): end = n; break      # the via lands clear of the pad it serves
                for di, dj, c in ((1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)):
                    a, c2 = i + di, j + dj
                    if not (0 <= a < nx and 0 <= c2 < ny): continue
                    q = (l, a, c2); e = 0 if q in goal else cost(l, c2 * nx + a)
                    if e is None: continue
                    ng = g + c + e
                    if ng < best.get(q, 1e18): best[q] = ng; prev[q] = n; heapq.heappush(heap, (ng + h(a, c2), ng, q))
                if not to_plane and ((vg[k] in (0, code) and (i, j) not in smd) or own_via.get((i, j), (0,))[0] == code):
                    for l2 in allL:
                        q = (l2, i, j)
                        if l2 != l and (q in goal or cost(l2, k) == 0):
                            ng = g + 30
                            if ng < best.get(q, 1e18): best[q] = ng; prev[q] = n; heapq.heappush(heap, (ng + h(i, j), ng, q))
            if end is None:
                if rip or not soft: log('  finish: no path for %s (searched %d cells)' % (net, len(best)))
                return False
            pts = [end]
            while pts[-1] in prev: pts.append(prev[pts[-1]])
            pts.reverse(); ni = brd.FindNet(code)
            out = {kg[q[0]][q[2] * nx + q[1]] for q in pts} - {0, code}
            if out:      # the whole of each net in the way goes, and neither it nor this net is touched again
                kill.extend(t for t in wires if t.GetNetCode() in out)
                names_out = [n for n, c in codes.items() if c in out]; taboo.update(names_out); taboo.add(net)
                log('  finish: %s goes through %s, which will be routed again' % (net, ', '.join(names_out)))
            def track(x0, y0, x1, y1, l):
                if math.hypot(x1 - x0, y1 - y0) < 0.002: return
                t = pcbnew.PCB_TRACK(brd); t.SetStart(V(x0, y0)); t.SetEnd(V(x1, y1)); t.SetWidth(pcbnew.FromMM(w)); t.SetLayer(lid[names[l]]); t.SetNet(ni); brd.Add(t)
                add(code, [l], seg(x0, y0, x1, y1, w / 2)); segs.setdefault(code, []).append((x0, y0, x1, y1))
            def via(n):
                if own_via.get((n[1], n[2]), (0,))[0] == code:      # tie both layers to the via that is there
                    _, vx, vy = own_via[(n[1], n[2])]
                    for l in allL:
                        if any(q[0] == l and q[1:] == n[1:] for q in pts): track(*xy(n), vx, vy, l)
                    return
                x, y = xy(n); v = pcbnew.PCB_VIA(brd); v.SetPosition(V(x, y)); v.SetDrill(pcbnew.FromMM(vdrill)); v.SetWidth(pcbnew.F_Cu, pcbnew.FromMM(vd))
                v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu); v.SetNet(ni); brd.Add(v); add(code, allL, seg(x, y, x, y, vr)); viaat.setdefault(code, []).append((x, y))
                mark(vg, MULTI, lambda px, py: math.hypot(px - x, py - y), x, y, x, y, 2 * vr + 0.25)      # no second via on top of this one
            def flush(run):      # one layer, collinear cells merged into segments
                s0 = 0
                for k in range(1, len(run)):
                    if k == len(run) - 1 or (run[k + 1][1] - run[k][1], run[k + 1][2] - run[k][2]) != (run[k][1] - run[k - 1][1], run[k][2] - run[k - 1][2]):
                        track(*xy(run[s0]), *xy(run[k]), run[k][0]); s0 = k
            run = [pts[0]]
            for n in pts[1:]:
                if n[0] != run[-1][0]: flush(run); via(n); run = [n]
                else: run.append(n)
            flush(run)
            track(*xy(pts[0]), posA['x'], posA['y'], pts[0][0])      # the grid sits on cell centres: tie the ends to the exact item positions
            if to_plane: via(pts[-1])
            else: track(*xy(pts[-1]), posB['x'], posB['y'], pts[-1][0])
            log('  finish: %s %s, %.1f mm, %d vias' % (net, 'tied to its plane' if to_plane else 'routed', len(pts) * GRID, sum(1 for k in range(1, len(pts)) if pts[k][0] != pts[k - 1][0]) + to_plane))
            return True
        done = 0; failed = []
        def tied(code, pos):      # follow the tracks from the pad: does it reach a via already?
            at = lambda p, q: abs(p[0] - q[0]) < 0.02 and abs(p[1] - q[1]) < 0.02
            walk = [(pos['x'], pos['y'])]; left = list(segs.get(code, ()))
            while walk:
                p = walk.pop()
                if any(at(p, v) for v in viaat.get(code, ())): return True
                walk += [g[2:] if at(p, g[:2]) else g[:2] for g in left if at(p, g[:2]) or at(p, g[2:])]
                left = [g for g in left if not (at(p, g[:2]) or at(p, g[2:]))]
            return False
        for u in todo:
            A, B = item(u['items'][0]), item(u['items'][1])
            net = (A or B or [None])[0]
            if net not in codes or (A and B and A[0] != B[0]): continue
            if net in planes:
                for it, d in ((A, u['items'][0]), (B, u['items'][1])):
                    if it and len(it[1]) == 1 and not tied(codes[net], d['pos']):
                        ok = route(net, codes[net], it, None, None, True, d['pos'], None); done += ok
                        if not ok: failed.append((net, it, None, None, True, d['pos'], None))
            elif A and B:
                ok = route(net, codes[net], A, B[2], B[1], False, u['items'][0]['pos'], u['items'][1]['pos']); done += ok
                if not ok: failed.append((net, A, B[2], B[1], False, u['items'][0]['pos'], u['items'][1]['pos']))
        for net, it, gc, gl, tp, pa, pb in failed:      # one rip-up per round, the grids are stale after it
            if route(net, codes[net], it, gc, gl, tp, pa, pb, rip=True): done += 1; break
        for t in kill: brd.Remove(t)      # last: pcbnew returns untyped pointers once something was removed
        pcbnew.ZONE_FILLER(brd).Fill(brd.Zones()); pcbnew.SaveBoard(path, brd)
        if not done: break
    shutil.move(keep, path)
    if best_n: log('  finish: %d connections left open' % best_n)
    return best_n

def merge_close_vias(path, min_gap=0.25, log=print):
    """Two vias of one net closer than the hole-to-hole minimum: keep the first, move the track ends of the second onto it.
    A through via joins every layer, so one is enough. The leftover router can drop a via right beside one of the autorouter's."""
    import pcbnew
    brd = pcbnew.LoadBoard(path); mm = pcbnew.ToMM
    vias = [t for t in brd.Tracks() if t.GetClass() == 'PCB_VIA']
    tracks = [t for t in brd.Tracks() if t.GetClass() == 'PCB_TRACK']
    gone = []
    for i, a in enumerate(vias):
        if a in gone: continue
        for c in vias[i + 1:]:
            if c in gone or c.GetNetCode() != a.GetNetCode() or c.IsLocked(): continue
            pa, pc = a.GetPosition(), c.GetPosition()
            if math.hypot(mm(pa.x - pc.x), mm(pa.y - pc.y)) - mm(a.GetDrill() + c.GetDrill()) / 2 >= min_gap: continue
            for t in tracks:
                if t.GetNetCode() != c.GetNetCode(): continue
                if t.GetStart() == pc: t.SetStart(pa)
                if t.GetEnd() == pc: t.SetEnd(pa)
            gone.append(c); log('  merged a %s via into the one %.2f mm away' % (c.GetNetname(), math.hypot(mm(pa.x - pc.x), mm(pa.y - pc.y))))
    for t in tracks:
        if t.GetStart() == t.GetEnd(): brd.Remove(t)
    for c in gone: brd.Remove(c)
    if gone: pcbnew.SaveBoard(path, brd)
    return len(gone)

def drop_dangling(path, log=print):
    """One pass: takes off the unlocked track pieces DRC reports as ending in mid air and returns how many. A stub of several pieces
    takes several passes, each in a new process (pcbnew hands back untyped objects after a removal)."""
    import pcbnew
    rep = path.replace('.kicad_pcb', '-open.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json', '--severity-all', '--units', 'mm', '-o', rep, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ids = {i.get('uuid') for v in json.load(open(rep)).get('violations', []) if v['type'] == 'track_dangling' for i in v['items']}; os.remove(rep)
    if not ids: return 0
    brd = pcbnew.LoadBoard(path)
    dead = [t for t in brd.Tracks() if t.GetClass() == 'PCB_TRACK' and not t.IsLocked() and t.m_Uuid.AsString() in ids]
    for t in dead: brd.Remove(t)
    if dead: pcbnew.SaveBoard(path, brd)
    log('  %d dangling track pieces removed' % len(dead)); return len(dead)

if __name__ == '__main__':      # finish.py drop_dangling <board>, exit code 3 when something was removed
    import sys
    sys.exit(3 if globals()[sys.argv[1]](sys.argv[2]) else 0)
