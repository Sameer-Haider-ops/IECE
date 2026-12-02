"""All tunable settings in one place. Wi-Fi details live in secrets.py (not in git)."""
from micropython import const

# ---------------- door / occupancy ----------------
PIN_A = const(14)             # IR sensor on the OUTSIDE of the door
PIN_B = const(15)             # IR sensor on the INSIDE of the door
WINDOW_MS = const(600)        # max gap between the two sensors for one crossing
CLEAR_MS = const(100)         # both beams must be clear this long before re-arming
OCC_TICK_MS = const(5)        # occupancy state-machine tick
EMPTY_ALERT_MS = const(30000) # alert when the room has been empty this long

# ---------------- current sensor ----------------
ADC_PIN = const(28)
LOAD_OHMS = 1                 # sense resistor value in ohms
VOLTS_PER_COUNT = 3.3 / 65535
SAMPLE_COUNT = const(16)      # ADC reads averaged per measurement
CAL_SAMPLES = const(500)      # readings taken with the load OFF at start-up
CAL_MARGIN = const(100)       # extra counts added to the measured noise
MIN_THRESHOLD = const(2000)   # never treat less than this many counts as real current

# ---------------- task periods ----------------
CAL_PERIOD_MS = const(6)      # 500 samples x 6 ms = 3 s calibration
CURRENT_PERIOD_MS = const(1000)
OCCUPANCY_PERIOD_MS = const(20)

# ---------------- dashboard ----------------
WEB_ENABLED = True            # False = no Wi-Fi, serial output only
WEB_PORT = const(80)
HISTORY_LEN = const(120)      # current readings kept for the chart (120 x 1 s = 2 min)
MAX_ALERTS = const(10)
