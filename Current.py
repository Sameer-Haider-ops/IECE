"""
Current.py - Low-side DC sense resistor current measurement (MicroPython, Pico 2 W).

Measures voltage drop across SENSE_RESISTOR_OHMS on ADC_PIN and converts to mA
using Ohm's law (I = V / R). Filters out Wi-Fi radio power-supply spikes by
taking the median of BURSTS_PER_READING averaged bursts, and calibrates the
zero-current baseline with the load OFF at startup.
"""
import json
from machine import ADC

import clock
import config

# ---- 1. SETUP & STATE -----------------------------------------------
sense_adc = ADC(config.ADC_PIN)

zero_offset_counts = 0
noise_threshold_counts = 0
is_calibrated = False

calibration_samples = []


# ---- 2. FUNCTIONS ---------------------------------------------------
def read_filtered_counts():
    """Return the median of averaged ADC bursts to reject Wi-Fi SMPS spikes."""
    burst_list = []
    for _ in range(config.BURSTS_PER_READING):
        burst_sum = 0
        for _ in range(config.SAMPLES_PER_BURST):
            burst_sum += sense_adc.read_u16()
        burst_list.append(burst_sum // config.SAMPLES_PER_BURST)
    burst_list.sort()
    return burst_list[len(burst_list) // 2]


def calibrate_step():
    """Record one idle sample; return True once startup calibration completes."""
    global zero_offset_counts, noise_threshold_counts, is_calibrated, calibration_samples
    if is_calibrated:
        return True

    calibration_samples.append(read_filtered_counts())
    if len(calibration_samples) < config.CALIBRATION_SAMPLES:
        return False

    samples = calibration_samples
    calibration_samples = []
    samples.sort()
    zero_offset_counts = samples[len(samples) // 2]

    deviations = sorted(abs(s - zero_offset_counts) for s in samples)
    percentile_98 = deviations[int(len(deviations) * 0.98)]
    noise_threshold_counts = max(
        percentile_98 + config.CALIBRATION_NOISE_MARGIN,
        config.MIN_ZERO_THRESHOLD,
    )
    is_calibrated = True
    return True


def read_current():
    """Return {'voltage_v': float, 'current_ma': float} after calibration."""
    if not is_calibrated:
        raise RuntimeError("Calibrate first using calibrate_step().")

    net_counts = read_filtered_counts() - zero_offset_counts
    if net_counts <= noise_threshold_counts:
        net_counts = 0

    sense_voltage_v = net_counts * config.ADC_VOLTS_PER_COUNT
    current_ma = (sense_voltage_v / config.SENSE_RESISTOR_OHMS) * 1000.0
    return {
        "voltage_v": round(sense_voltage_v, 4),
        "current_ma": round(current_ma, 2),
    }


# ---- 3. STANDALONE TEST ---------------------------------------------
if __name__ == "__main__":
    print("Calibrating current sensor: keep load OFF for ~3 seconds...")
    while not calibrate_step():
        clock.sleep_ms(config.CALIBRATION_PERIOD_MS)
    print("Calibrated | zero:", zero_offset_counts, "| threshold:", noise_threshold_counts)

    while True:
        reading = read_current()
        print("Vsense: {:.4f} V | Current: {:.2f} mA".format(
            reading["voltage_v"], reading["current_ma"]))
        print(json.dumps(reading))
        clock.sleep_ms(config.CURRENT_SAMPLE_PERIOD_MS)
