# IECE room monitor - Raspberry Pi Pico 2 W, MicroPython.
#
# Counts people through the door (two IR sensors), measures the current drawn
# by a load, and alerts when the room has been empty for 30 s. Everything is
# shown on a live dashboard the Pico serves over Wi-Fi (same design as the
# Smart Garage): open http://<Pico IP> on a phone or laptop on the same Wi-Fi.
# If the Pico can't join the hotspot it starts its own "IECE-Monitor" network
# (password iece1234, page at http://192.168.4.1).
#
# Upload to the Pico:
#   main.py config.py clock.py wifi.py web.py occupancy.py Current.py www/index.html
#   and secrets.py (Wi-Fi name and password, see secrets_example.py)

try:
    import asyncio
except ImportError:
    import uasyncio as asyncio
import time

import config
import clock
import occupancy
import Current as current


def _ticks_to_unix(t, tnow, unow):
    """A ticks_ms stamp -> Unix seconds, worked out back from now. Because it is
    computed when asked, readings taken before the clock was set get the right
    time as soon as it is set."""
    return unow - time.ticks_diff(tnow, t) // 1000


class Monitor:
    def __init__(self):
        self.ip = None
        self.people = 0
        self._last_people = -1
        self.empty_since = time.ticks_ms()   # the room counts as empty at start-up
        self.reading = None                  # latest {"voltage_v", "current_ma"}
        self.history = []                    # [[ticks_ms, current_ma], ...]
        self.alerts = []                     # [[ticks_ms, text], ...]

    # ---------- events ----------
    def _alert(self, text):
        print("\aALERT:", text)
        self.alerts.append([time.ticks_ms(), text])
        if len(self.alerts) > config.MAX_ALERTS:
            del self.alerts[0]

    def reset_count(self, n):
        occupancy.reset(n)

    # ---------- tasks ----------
    async def run_occupancy(self):
        # Counting happens in the background (pin interrupts + timer in occupancy.py);
        # here we only report changes and the empty-room alert.
        while True:
            now = time.ticks_ms()
            people = occupancy.get_count()
            if people != self._last_people:
                if people == 0:
                    self.empty_since = now
                print("People inside:", people, "| entered:", occupancy.get_entered(),
                      "|", "OCCUPIED" if people else "EMPTY")
                self._last_people = people
            self.people = people
            if occupancy.check_empty_alert(now):
                self._alert("Room has been empty for %d seconds" % (config.EMPTY_ALERT_MS // 1000))
            await asyncio.sleep_ms(config.OCCUPANCY_PERIOD_MS)

    async def run_current(self):
        print("Calibrating current sensor: keep the load OFF for ~3 seconds...")
        while not current.calibrate_step():
            await asyncio.sleep_ms(config.CAL_PERIOD_MS)
        print("Calibrated | zero:", current.adc_zero, "| threshold:", current.threshold)

        while True:
            self.reading = current.read_current()
            print("Vsense: {:.4f} V | Current: {:.1f} mA".format(
                self.reading["voltage_v"], self.reading["current_ma"]))
            self.history.append([time.ticks_ms(), self.reading["current_ma"]])
            if len(self.history) > config.HISTORY_LEN:
                del self.history[0]
            await asyncio.sleep_ms(config.CURRENT_PERIOD_MS)

    # ---------- dashboard data ----------
    def status(self):
        tnow, unow = time.ticks_ms(), clock.now()
        r = self.reading or {}
        return {
            "ok": True,
            "now": unow,
            "clock_synced": clock.synced,
            "people": self.people,
            "entered": occupancy.get_entered(),
            "empty_for_s": (time.ticks_diff(tnow, self.empty_since) // 1000
                            if self.people == 0 else None),
            "empty_alert_s": config.EMPTY_ALERT_MS // 1000,
            "calibrated": current.ready,
            "current_ma": r.get("current_ma"),
            "voltage_v": r.get("voltage_v"),
            "interval_ms": config.CURRENT_PERIOD_MS,
            "history": [[_ticks_to_unix(t, tnow, unow), ma] for t, ma in self.history],
            "alerts": [{"t": _ticks_to_unix(t, tnow, unow), "text": s} for t, s in self.alerts],
        }


async def main():
    mon = Monitor()
    occupancy.start(pin_a=config.PIN_A, pin_b=config.PIN_B)
    print("IECE Monitor started.")

    if config.WEB_ENABLED:
        try:
            import wifi
            from web import WebApp
            mon.ip = wifi.connect()
            await WebApp(mon, config.WEB_PORT).start()
            print("Dashboard: http://%s" % mon.ip)
            asyncio.create_task(wifi.retry_station(mon))   # rejoins the hotspot if it appears later
        except Exception as e:
            print("Dashboard disabled:", e)
            mon.ip = None

    asyncio.create_task(mon.run_occupancy())
    await mon.run_current()


def shutdown():
    occupancy.stop()
    print("Stopped.")


try:
    asyncio.run(main())
except KeyboardInterrupt:
    shutdown()
finally:
    asyncio.new_event_loop()
