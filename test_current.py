# Current sensor test - checks Current.py on the real Pico.
#
# 1. Prints raw ADC readings from GP28 (before any calibration), so you can see
#    whether the pin is wired and what it reads with no current.
# 2. Runs the calibration: keep the load OFF for these ~3 seconds.
# 3. Prints 15 readings, one per second: switch the load ON part-way through.
#
# What to expect:
#   load OFF : raw avg a few hundred counts, readings 0.0 mA
#   load ON  : "+N from zero" jumps up and current_ma shows a real value
#              (with the 1 ohm resistor, 1 V across it = 1000 mA)
#   raw stuck near 65535 : GP28 is connected to 3.3 V, check the wiring
#
# Needs config.py and Current.py on the Pico. Run with MicroPico.
import time
import config
from machine import ADC

raw = ADC(config.ADC_PIN)
s = [raw.read_u16() for _ in range(200)]
avg = sum(s) // len(s)
print("=== Raw ADC on GP%d (load should be OFF) ===" % config.ADC_PIN)
print("min %d  max %d  avg %d  = %.3f V" % (min(s), max(s), avg, avg * config.VOLTS_PER_COUNT))
if avg > 60000:
    print("  ! Reads almost 3.3 V: GP28 may be tied to 3V3 instead of the sense resistor")
elif max(s) - min(s) > 4000:
    print("  ! Very noisy: check the ground connection between the load and the Pico")

import Current

print("\n=== Calibrating: keep the load OFF ===")
t0 = time.ticks_ms()
while not Current.calibrate_step():
    time.sleep_ms(config.CAL_PERIOD_MS)
print("Done in %d ms | zero %d | threshold %d counts (anything under %.0f mA reads as 0)" % (
    time.ticks_diff(time.ticks_ms(), t0), Current.adc_zero, Current.threshold,
    Current.threshold * config.VOLTS_PER_COUNT / config.LOAD_OHMS * 1000))

print("\n=== Readings: switch the load ON now ===")
for i in range(15):
    p = Current.read_current()
    a = Current._read_average()
    print("%2d  %7.1f mA  %.4f V   (raw %5d, %+6d from zero)" % (
        i + 1, p["current_ma"], p["voltage_v"], a, a - Current.adc_zero))
    time.sleep_ms(1000)
print("\nDone.")
