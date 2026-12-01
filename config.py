"""All tunable settings in one place."""
from micropython import const

TIMEOUT_MS = const(1000)
DEBOUNCE_MS = const(50)
COOLDOWN_MS = const(500)
EMPTY_ALERT_MS = const(30000)

ADC_PIN = const(28)
LOAD_OHMS = 10
VOLTS_PER_COUNT = 3.3 / 65535
SAMPLE_COUNT = const(16)
CAL_SAMPLES = const(500)
CAL_MARGIN = const(100)
MIN_THRESHOLD = const(2000)

CAL_PERIOD_MS = const(6)
CURRENT_PERIOD_MS = const(1000)
OCCUPANCY_PERIOD_MS = const(5)
NET_PERIOD_MS = const(50)