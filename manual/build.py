#!/usr/bin/env python3
"""Print-ready PDF of manual.html: python3 manual/build.py [--size a6|a5|a7] [--bleed MM]

Writes manual/build/ardubdm-manual-<size>.pdf (trim size plus bleed on every side, two pages
for front and back) and page-1.png / page-2.png previews. Fails if the content runs past two pages."""
import argparse, os, re, shutil, subprocess, sys
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'build')
SIZES = {'a7': (74, 105), 'a6': (105, 148), 'a5': (148, 210)}
URL = 'https://roffe.nu/bdmtool'
RENDER = os.path.join(HERE, '..', 'kicad_v3', 'ardubdm-top.png')
BOARD_PX = (178, 226, 1767, 758)    # board edge in the top render, plus 2 mm on the left for the USB-C overhang


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--size', default='a6', choices=SIZES)
    ap.add_argument('--bleed', type=float, default=2.0, help='mm added on every side')
    a = ap.parse_args()
    w, h = SIZES[a.size]
    pw, ph = w + 2 * a.bleed, h + 2 * a.bleed
    os.makedirs(OUT, exist_ok=True)

    Image.open(RENDER).crop(BOARD_PX).save(os.path.join(OUT, 'board.png'))
    subprocess.run(['qrencode', '-t', 'SVG', '-m', '0', '-l', 'M', '-o', os.path.join(OUT, 'qr.svg'), URL], check=True)
    html = open(os.path.join(HERE, 'manual.html')).read()
    for k, v in {'@PAGE_W@': '%gmm' % pw, '@PAGE_H@': '%gmm' % ph, '@BLEED@': '%gmm' % a.bleed}.items():
        html = html.replace(k, v)
    page = os.path.join(OUT, 'manual.html')
    open(page, 'w').write(html)

    pdf = os.path.join(OUT, 'ardubdm-manual-%s.pdf' % a.size)
    chrome = shutil.which('google-chrome-stable') or shutil.which('chromium') or shutil.which('google-chrome')
    env = {k: v for k, v in os.environ.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}
    subprocess.run([chrome, '--headless=new', '--disable-gpu', '--no-pdf-header-footer', '--allow-file-access-from-files',
                    '--print-to-pdf=' + pdf, 'file://' + page], check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    info = subprocess.run(['pdfinfo', pdf], check=True, capture_output=True, text=True).stdout
    pages = int(re.search(r'Pages:\s+(\d+)', info).group(1))
    size = [float(x) * 25.4 / 72 for x in re.search(r'Page size:\s+([\d.]+) x ([\d.]+)', info).groups()]
    for f in os.listdir(OUT):
        if f.startswith('page-') and f.endswith('.png'):
            os.remove(os.path.join(OUT, f))
    subprocess.run(['pdftoppm', '-r', '200', '-png', pdf, os.path.join(OUT, 'page')], check=True)
    print('%s: %d pages, %.1f x %.1f mm (%s %g x %g mm trim + %g mm bleed)' % (pdf, pages, size[0], size[1], a.size.upper(), w, h, a.bleed))
    if pages != 2 or abs(size[0] - pw) > 0.3 or abs(size[1] - ph) > 0.3:
        sys.exit('expected 2 pages of %g x %g mm: shorten the text or pick a bigger size' % (pw, ph))


main()
