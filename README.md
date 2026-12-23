# ArduBDM

![ArduBDM](ardubdm.jpg)

A small adapter that reads and writes ECU's over BDM: Trionic 5, Trionic 7, the
Trionic 8 MCP, and Saab modules with an HCS12. The Trionic 8 main CPU answers
too, but reading and writing its flash isn't tested yet. It's an ATmega328P
driven over the serial port.

Most people want [BDM Tool](https://github.com/roffe/bdmtool), the program that
runs it. This repo is the firmware, the boards and the serial protocol.

## Boards

| Board | What it is |
|-------|------------|
| [v1](docs/board-v1.md) | a hat for an Arduino Nano, just the BDM header |
| [v2](docs/board-v2.md) | addon for the saabdiag, no USB. Not built or tested yet |
| [v3](docs/board-v3.md) | everything on one board with USB-C, protected against a powered off ECU |
| [T8 pogo probe](docs/t8-probe.md) | pen for the bare BDM pads on a Trionic 8. Not built or tested yet |

A bare Nano wired as below works too.

## Firmware

BDM Tool can update the adapter from its Firmware menu. To build and flash it
yourself (needs PlatformIO):

```
make
make flash                      # v3, found by its USB name
make flash PORT=/dev/ttyUSB0    # Nano
```

Built hex files are in the [releases](https://github.com/roffe/ArduBDM/releases);
`nightly` follows master:

```
avrdude -c arduino -p m328p -P /dev/ttyUSB0 -b 115200 -U flash:w:ardubdm-vX.hex
```

First order v3 boards need `-c stk500v1 -F` instead of `-c arduino`,
[here's why](docs/board-v3.md#dtr-reset-and-flashing-over-usb).

## Wiring

| BDM pin | Signal | Arduino | AVR | Direction |
|---------|--------|---------|-----|-----------|
| 1 | DS | D8 | PB0 | in, not used by CPU32 |
| 2 | BERR | D6 | PD6 | in, driven only by `a5`/`a6` |
| 3 | GND | GND | | |
| 4 | BKPT/DSCLK | D5 | PD5 | out, serial clock while in BDM |
| 5 | GND | GND | | |
| 6 | FREEZE | D4 | PD4 | in, high = target is in BDM |
| 7 | RESET | D7 | PD7 | out low or released, never driven high |
| 8 | IFETCH/DSI | D3 | PD3 | out, data to target (only driven while clocking) |
| 9 | VDD | A0 | PC0 | analog in, target voltage. Not tied to the Nano's 5 V |
| 10 | IPIPE/DSO | D2 | PD2 | in, data from target |

The header seen from above:

```
 1 DS      2 BERR
 3 GND     4 BKPT/DSCLK
 5 GND     6 FREEZE
 7 RESET   8 DSI
 9 VDD    10 DSO
```

The ECU's come without a header, so solder one in.

- **Trionic 7:** the plug goes on pin for pin, red stripe at pin 1.
- **Trionic 5:** has no pins 1 and 2. Plug holes 1 and 2, at the red stripe, stay empty.

The two ECU's have the header turned different ways. See it in the
[3D guide](https://roffe.nu/bdmtool/3d/). The HCS12 modules need
[another cable](docs/hcs12.md#cable).

## Quick start

`tools/bdmcmd.py` (needs pyserial) sends commands and decodes the replies:

```
tools/bdmcmd.py -p /dev/ttyUSB0 cs rd ml00000000    # reset into BDM, show registers, read a long
tools/bdmcmd.py -p /dev/ttyUSB0 cr00000000          # let the ECU run again
tools/bdmcmd.py -p /dev/ttyUSB0                     # interactive
```

## Documentation

| | |
|---|---|
| [Serial protocol](docs/protocol.md) | every command and reply, for writing your own software |
| [HCS12](docs/hcs12.md) | cable and commands for the Saab SID, SIU and SRS |
| [Troubleshooting](docs/troubleshooting.md) | when it doesn't connect or misreads |
| [Flash drivers](docs/flash-drivers.md) | the code that runs on the target to program flash |
| [T7 RAM test](docs/t7-ram-test.md) | checks the soldering on a T7 with the 256 KB SRAM mod |
| [Bench tests](docs/bench-tests.md) | what has been tested on which ECU, with times |
| [Printed manual](manual/README.md) | the A6 sheet that goes in the box |

## Not implemented

- Trionic flash dump / erase / program groups (`f`, `T`), BDM Tool does that from the PC side.
- VDD only explains a failed command, commands don't check it first. It's
  measured against the board's 5 V rail, `VREF_MV` in `src/main.cpp` calibrates it.
- DS is wired on v1 but not used.
- HCS12: the ACK handshake (fixed delays are used), and finding the speed of a
  target that doesn't answer SYNC (give it with `hf`).
