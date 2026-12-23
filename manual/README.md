# Printed manual

A two-sided A6 sheet for the box: getting started, the LED's, the header
pinout, Trionic 8 pads and a few fixes. `manual/manual.html` is the text and
layout; `make manual` (`SIZE=a5` for A5) prints it with headless Chrome to
`manual/build/ardubdm-manual-a6.pdf`, trim size plus 2 mm bleed on every
side, with `page-1.png` and `page-2.png` previews. The build fails if the text
runs past two pages. The board picture is cropped from `kicad_v3/ardubdm-top.png`
and the QR code points at roffe.nu/bdmtool. The sheet sells the board as the
BDM Tool adapter; only BDM Tool's own menus still say ArduBDM.
