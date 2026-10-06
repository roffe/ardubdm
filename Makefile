.PHONY: firmware clean

PIO ?= pio

# Builds .pio/build/ATmega328PB/firmware.hex (bdmtool's Makefile copies it from there).
firmware:
	$(PIO) run

clean:
	$(PIO) run -t clean
