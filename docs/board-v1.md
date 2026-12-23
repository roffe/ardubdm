# v1 board, a hat for the Nano

`kicad/` holds a KiCad 10 project hat with a shrouded 2x05 IDC box
header for the BDM cable. No other components: the target supplies the
pull-ups on RESET/BKPT/BERR and everything runs at 5 V.

Board: 58 x 22.5 mm, two layers, 0.4 mm tracks. The header stands with its
pin rows vertical: with the USB connector on the left, pin 1 is the top-left
pin (marked with a triangle) and the shroud key faces the Nano. Signals run on
the back and wrap over the top of the header to its outer pin column, RESET and
VDD enter the inner column directly, DS and GND run on the front.
The Nano's USB end overhangs the left edge.

Pin assignment lives in `src/bdm.h`. Keep the six BDM signals on the same port
if you move them: one register write clocks a bit. All ten header pins are
wired so the board can serve other BDM flavours later. The order was picked so
the PCB routes to the header without crossings.
