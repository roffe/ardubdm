.PHONY: firmware flash clean manual

PIO ?= pio
# A v3 board by its CH343P name; a Nano needs PORT=. Never let PlatformIO guess:
# on a bench full of serial adapters it picked the CANUSB.
PORT ?= $(firstword $(wildcard /dev/serial/by-id/usb-roffe.nu_ArduBDM_*))

# Builds .pio/build/ATmega328PB/firmware.hex (bdmtool's Makefile copies it from there).
firmware:
	$(PIO) run

flash:
	@test -n "$(PORT)" || { echo "no ArduBDM found, give PORT=/dev/ttyXXX"; exit 1; }
	stty -F $(PORT) hupcl  # bdmcmd.py clears it; without it DTR never drops and avrdude's open does not reset
	$(PIO) run -t upload --upload-port $(PORT)

clean:
	$(PIO) run -t clean

# Print-ready PDF of manual/manual.html in manual/build/ (SIZE=a5 for A5).
manual:
	python3 manual/build.py --size $(or $(SIZE),a6)
