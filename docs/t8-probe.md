# T8 pogo probe

The Trionic 8 has no BDM header, only bare pads, one set for the main CPU
and one for the MCP. Both are 2x5 at 1.27 mm pitch with the rows 4.1 mm apart.
Pins 3 and 5 (GND) are one big pad on the main CPU and joined by a thin bridge
on the MCP, which gives away pin 1. The main CPU runs its BDM at 3.3 V and the
MCP at 5 V, and v2/v3 follow header pin 9 on their own. Drawings of both pad
sets are on the [BDM Tool page](https://roffe.nu/bdmtool/).

## Tip PCB

`kicad_t8probe/` is the tip PCB of a pen-style probe that holds on those pads:
16 x 16 mm, ten P50-E2 pogo pins (0.68 mm barrel in 0.77 mm holes, 0.9 mm
cone head) in the pad grid and a 2x5 2.54 mm pin header on the back for the
standard BDM ribbon, pin for pin. The head is wider than the hole, so the pins
go in tail first from the front and get soldered there (jig below). Trim the
header's solder tails on the front so only the pogo heads reach the ECU.
Renders in `kicad_t8probe/t8probe-renders.png`. Four are built, and all four
read the same main CPU flash from a T8, checksums valid. The MCP pads work too,
one good read so far.

A 2x5 IDC box header fits the same holes: notch towards the board edge, away
from the pogo pins, pin 1 on the square pad. The box is about 20.4 x 8.9 mm, so
it hangs over the 16 mm board by 2.2 mm on each side and 0.7 mm at the notch,
and it does not fit the pen body below, which is made for a bare pin header.

## Pen body

The pen body is `3d/t8probe-pen.sc` (SolidCraft, parametric), split lengthwise
into two halves: `t8probe-pen-a.stl` and `t8probe-pen-b.stl`, already laid on
the cut face for printing, no supports (both in `t8probe-pen.step`). 90 mm long,
a 21.4 x 19.9 mm head with rounded corners and an 18 x 10 mm rounded grip,
which is as slim as the 12.7 mm ribbon allows. The PCB sits in a pocket at the
tip on a 1.2 mm ledge that takes the push of the pogo pins, the IDC plug
(17.3 x 7 mm) sits in the cavity behind it and the ribbon runs out the back
through a 14.5 x 3.5 mm channel. A normal ready-made BDM cable drops in,
nothing to thread or crimp. Its ribbon has to leave the plug towards the pogo
pins, the other wall is only 0.4 mm away; if it leaves the other way, fold it
back over the top of the plug (that's what the strain relief clip is for).
Four 6 mm bits of 1.75 mm filament in the holes line the halves up, and two
zip ties between the ribs hold them together, one on the head and one at the
back end, away from your fingers. `3d/t8probe-assembly.png` has the opened
pen, the print layout, a cut through the assembled probe, the jig and the
steps; `3d/t8probe-assembly.sc` is that assembly.

## Soldering jig

`3d/t8probe-jig.sc` (`.stl`, `.step`), a 22.3 mm block that holds
the probe PCB front up in a top pocket and a spare PCB from the same order in
a side slot below it. The pins drop in tail first through both boards and
stand on the floor, so they come out straight and with the heads 8 mm in
front of the board (set for 16.55 mm PA50-E2 pins: `pin_len` and `protr` in the
design). Solder them on the front, lift the board out, then fit the header.

## Regenerating

```
python3 tools/gen_t8probe.py                  # schematic + board with the stored routing, DRC
env REROUTE=1 python3 tools/gen_t8probe.py    # autoroute again
python3 tools/gen_t8probe.py --fab            # gerbers, drill, BOM, CPL in kicad_t8probe/fab/
python3 tools/gen_t8probe.py --render         # kicad_t8probe/t8probe-renders.png
```
