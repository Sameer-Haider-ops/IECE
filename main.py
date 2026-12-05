"""
main.py - IECE Smart Room Monitor (Clean Superloop Edition, Pico 2 W).

Follows the 5-section lab structure (Imports -> Constants -> Setup -> Functions
-> Main Loop) using hardware pin interrupts, ticks_diff timers, and non-blocking
sockets.
"""

# ---- 1. IMPORTS -----------------------------------------------------
import clock
import config
import monitor
import occupancy
import web
import wifi

# ---- 2. CONSTANTS ---------------------------------------------------
LOOP_REST_MS = 2

# ---- 3. SETUP -------------------------------------------------------
monitor.load_weekly_report()
occupancy.start(config.OUTSIDE_IR_PIN, config.INSIDE_IR_PIN)
print("IECE Smart Room Monitor started.")

if config.WEB_ENABLED:
    try:
        monitor.ip_address = wifi.connect()
        web.start_server(config.WEB_PORT)
        print("Dashboard ready at http://%s" % monitor.ip_address)
    except Exception as err:
        print("Web dashboard disabled:", err)
        monitor.ip_address = None


# ---- 4. FUNCTIONS ---------------------------------------------------
def shutdown():
    """Stop hardware interrupts, close sockets, and save weekly log on exit."""
    occupancy.stop()
    web.stop_server()
    monitor.save_weekly_report(force=True)
    print("Monitor stopped cleanly.")


# ---- 5. MAIN LOOP ---------------------------------------------------
try:
    while True:
        if occupancy.update_occupancy():
            monitor.on_doorway_change()

        monitor.step_current_if_due()

        if monitor.ip_address is not None:
            web.serve_http_once()

        clock.sleep_ms(LOOP_REST_MS)
except KeyboardInterrupt:
    shutdown()
