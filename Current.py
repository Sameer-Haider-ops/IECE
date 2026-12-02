"""
Current.py - current sensing on the Pico ADC (MicroPython).

Measures the voltage across a sense resistor and converts it to mA.
At start-up it calibrates with the load OFF: the median reading becomes "zero"
and the typical noise sets a threshold below which current is reported as 0.

Calibration is non-blocking so it can run inside a scheduler:

    import Current as current
    while not current.calibrate_step():   # call every config.CAL_PERIOD_MS
        ...
    payload = current.read_current()      # {"voltage_v": ..., "current_ma": ...}

All settings are in config.py.
"""
from machine import ADC
import time
import json
import config

adc = ADC(config.ADC_PIN)   # no pull resistor: a pull-down would skew the reading

adc_zero = 0       # ADC reading with no current flowing
threshold = 0      # readings within this many counts of zero are treated as 0
ready = False      # True once calibration has finished

_cal_samples = []


def _read_average():
    total = 0
    for _ in range(config.SAMPLE_COUNT):
        total += adc.read_u16()
    return total // config.SAMPLE_COUNT


def calibrate_step():
    """
    Take one calibration sample. Returns True once calibration is complete.
    Keep the load OFF while this runs (CAL_SAMPLES x CAL_PERIOD_MS = ~3 s).
    """
    global adc_zero, threshold, ready, _cal_samples
    if ready:
        return True

    _cal_samples.append(adc.read_u16())
    if len(_cal_samples) < config.CAL_SAMPLES:
        return False

    samples = _cal_samples
    _cal_samples = []                           # free the memory
    samples.sort()
    adc_zero = samples[len(samples) // 2]       # median = zero point

    deviations = sorted(abs(s - adc_zero) for s in samples)
    noise = deviations[len(deviations) // 2] + config.CAL_MARGIN
    threshold = max(noise, config.MIN_THRESHOLD)
    ready = True
    return True


def read_current():
    """Return {"voltage_v": float, "current_ma": float}. Call after calibration."""
    if not ready:
        raise RuntimeError("Calibrate first (calibrate_step() until it returns True)")

    counts = _read_average() - adc_zero
    if counts <= threshold:
        counts = 0

    voltage_v = counts * config.VOLTS_PER_COUNT
    current_ma = voltage_v / config.LOAD_OHMS * 1000.0
    return {
        "voltage_v": round(voltage_v, 4),
        "current_ma": round(current_ma, 1),
    }


def main():
    """Standalone test: calibrate, then print a reading every second."""
    print("Calibrating: keep the load OFF for ~3 seconds...")
    while not calibrate_step():
        time.sleep_ms(config.CAL_PERIOD_MS)
    print("Calibrated | zero:", adc_zero, "| threshold:", threshold)

    while True:
        payload = read_current()
        print("Vsense: {:.4f} V | Current: {:.1f} mA".format(
            payload["voltage_v"], payload["current_ma"]))
        print(json.dumps(payload))
        time.sleep_ms(config.CURRENT_PERIOD_MS)


if __name__ == "__main__":
    main()
