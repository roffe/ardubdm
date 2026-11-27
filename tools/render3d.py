#!/usr/bin/env python3
"""render3d.py [kicad_dir]: 3D renders of a board with every part on it, into that folder (kicad_v2/ by default, the README shows them).

The board file is left alone: the models its footprints lack are added to a temporary copy. The PJ-320A jack is JLCPCB's
own model from the EasyEDA library (fetched once into kicad_v2/ardubdm.3dshapes), everything else comes from KiCad's library."""
import os, subprocess, sys, tempfile, urllib.request
import pcbnew

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHAPES = os.path.join(ROOT, 'kicad_v2/ardubdm.3dshapes')

JLC = {'C2884926.step': 'e6c15fdc88f14d029d0a504af5c1cbf5'}      # EasyEDA 3D model uuid of that LCSC part
MODELS = {'J2': os.path.join(SHAPES, 'C2884926.step')}
LIB = '${KICAD10_3DMODEL_DIR}/'
USB_MODELS = {'J2': LIB + 'Connector_USB.3dshapes/USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal.step',    # KiCad has no HRO TYPE-C-31-M-12 or WCH QFN model:
              'U6': LIB + 'Package_DFN_QFN.3dshapes/QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm.step'}                     # parts with the same land pattern stand in
FIT = {'J2': ((-1.25, 0, 2.5), (0, 0, 90))}     # offset mm, rotation deg: the jack model has its mouth at -y and its middle at z = 0
NOT_FITTED = ('J3',)
VIEWS = {'jack': ['--perspective', '--rotate', '-55,0,-30', '--zoom', '1.1', '-w', '1800', '-h', '1300'],
         'bdm': ['--perspective', '--rotate', '-55,0,150', '--zoom', '1.1', '-w', '1800', '-h', '1300'],
         'top': ['--zoom', '1.6', '-w', '2000', '-h', '1000'],
         'bottom': ['--side', 'bottom', '--zoom', '1.6', '-w', '2000', '-h', '1000']}


def main(out):
    board = pcbnew.LoadBoard(os.path.join(out, 'ardubdm.kicad_pcb'))
    jack = board.FindFootprintByReference('J2').GetValue() == 'PJ-320A'
    views = {('jack' if jack else 'usb') if k == 'jack' else k: v for k, v in VIEWS.items()}
    os.makedirs(SHAPES, exist_ok=True); os.makedirs(out, exist_ok=True)
    for name, uuid in JLC.items():
        path = os.path.join(SHAPES, name)
        if not os.path.exists(path):
            req = urllib.request.Request('https://modules.easyeda.com/qAxj6KHrDKw4blvCG8QJPs7Y/' + uuid, headers={'User-Agent': 'curl/8.0'})
            open(path, 'wb').write(urllib.request.urlopen(req, timeout=60).read())

    for ref in NOT_FITTED:
        board.FindFootprintByReference(ref).Models().clear()
    for ref, path in (MODELS if jack else USB_MODELS).items():
        m = pcbnew.FP_3DMODEL()
        m.m_Filename = path
        if jack and ref in FIT:
            m.m_Offset, m.m_Rotation = (pcbnew.VECTOR3D(*v) for v in FIT[ref])
        models = board.FindFootprintByReference(ref).Models()
        models.clear(); models.push_back(m)

    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    with tempfile.TemporaryDirectory() as tmp:
        pcb = os.path.join(tmp, 'ardubdm.kicad_pcb')
        pcbnew.SaveBoard(pcb, board)
        for view, args in views.items():
            png = os.path.join(out, 'ardubdm-%s.png' % view)
            subprocess.run(['kicad-cli', 'pcb', 'render', '--quality', 'high', '--floor', '--background', 'opaque', *args, '-o', png, pcb],
                           env=env, check=True, stdout=subprocess.DEVNULL)
            print(png)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'kicad_v2'))
