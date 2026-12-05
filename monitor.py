"""
monitor.py - Load classification, energy integration, alerts, and 7-day logs.

Plain function-based state module (no classes or asyncio) that combines doorway
counts from occupancy.py with current measurements from Current.py to:
  - Identify active DC loads (Green LEDs, 12V Motor, or Motor + LEDs),
  - Integrate power over time (Wh) and empty-room wasted energy/cost,
  - Trigger alerts after 30 s when the room is empty with a load ON, and
  - Format JSON status and CSV reports for web.py.
"""
import json

import clock
import config
import occupancy
import Current as current_sensor

# ---- 1. SETUP & STATE -----------------------------------------------
ip_address = None
people_inside = 0
recorded_entries = 0

empty_with_load_since_ms = None
alert_active = False
alert_logged_for_spell = False
alert_sequence_id = 0

latest_reading = None
power_w = 0.0
total_wh = 0.0
wasted_wh = 0.0
waste_duration_s = 0.0

history = []
alerts = []
weekly_report = {}
weekly_dirty = False

last_cal_step_ms = 0
last_sample_ms = 0
last_flash_save_ms = 0


# ---- 2. LOAD HELPER FUNCTIONS ---------------------------------------


def is_load_on():
    """Return True when calibrated current is above ALERT_CURRENT_MA."""
    return bool(
        current_sensor.is_calibrated
        and latest_reading is not None
        and latest_reading["current_ma"] > config.ALERT_CURRENT_MA
    )


def classify_load(current_ma):
    """Estimate how many Green LEDs and/or 12V Motor are active from current_ma."""
    if current_ma is None:
        return "Calibrating..."
    if current_ma <= config.ALERT_CURRENT_MA:
        return "All Off"
    if current_ma < config.MOTOR_DETECT_MIN_MA:
        led_count = max(1, int(round(current_ma / config.SINGLE_LED_MA)))
        return "%d Green LED%s" % (led_count, "" if led_count == 1 else "s")
    extra_ma = current_ma - config.MOTOR_NOMINAL_MA
    if extra_ma >= config.SINGLE_LED_MA * 0.6:
        led_count = max(1, int(round(extra_ma / config.SINGLE_LED_MA)))
        return "12V Motor + %d Green LED%s" % (led_count, "" if led_count == 1 else "s")
    return "12V Motor (@10V)"


# ---- 3. WEEKLY FLASH LOGGING ----------------------------------------
def load_weekly_report():
    """Load saved 7-day totals from flash on boot."""
    global weekly_report, last_cal_step_ms, last_sample_ms, last_flash_save_ms
    now_ms = clock.ticks_ms()
    last_cal_step_ms = now_ms
    last_sample_ms = now_ms
    last_flash_save_ms = now_ms
    try:
        with open(config.WEEKLY_LOG_FILE, "r") as log_file:
            loaded = json.load(log_file)
        if isinstance(loaded, dict):
            weekly_report = loaded
            return
    except Exception:
        pass
    weekly_report = {}


def _today_bucket():
    """Return today's dictionary inside weekly_report, migrating unsynced data on sync."""
    global weekly_dirty
    date_key = clock.today_iso()
    if date_key != "unsynced" and "unsynced" in weekly_report:
        pending = weekly_report.pop("unsynced")
        existing = weekly_report.get(date_key)
        if existing is None:
            weekly_report[date_key] = pending
        else:
            for key in ("total_wh", "wasted_wh", "waste_s", "alerts", "entries"):
                existing[key] = existing.get(key, 0) + pending.get(key, 0)
            existing["peak_ma"] = max(existing.get("peak_ma", 0.0), pending.get("peak_ma", 0.0))
        weekly_dirty = True

    bucket = weekly_report.get(date_key)
    if bucket is None:
        bucket = {
            "total_wh": 0.0,
            "wasted_wh": 0.0,
            "waste_s": 0.0,
            "alerts": 0,
            "entries": 0,
            "peak_ma": 0.0,
        }
        weekly_report[date_key] = bucket
        all_dates = sorted(weekly_report.keys())
        while len(all_dates) > config.MAX_WEEKLY_DAYS:
            del weekly_report[all_dates.pop(0)]
        weekly_dirty = True
    return bucket


def save_weekly_report(force=False):
    """Save 7-day totals to flash at most once per minute (or when forced)."""
    global weekly_dirty, last_flash_save_ms
    now_ms = clock.ticks_ms()
    if not weekly_dirty and not force:
        return
    if not force and clock.elapsed_ms(last_flash_save_ms, now_ms) < config.WEEKLY_SAVE_INTERVAL_MS:
        return
    try:
        with open(config.WEEKLY_LOG_FILE, "w") as log_file:
            json.dump(weekly_report, log_file)
        weekly_dirty = False
        last_flash_save_ms = now_ms
    except Exception as err:
        print("Weekly report save failed:", err)


# ---- 4. ALERTS, OCCUPANCY & CURRENT STEPS ---------------------------
def _record_alert(message):
    global alert_sequence_id, weekly_dirty
    print("\aALERT:", message)
    alert_sequence_id += 1
    alerts.append([alert_sequence_id, clock.ticks_ms(), message])
    if len(alerts) > config.MAX_ALERTS:
        del alerts[0]
    _today_bucket()["alerts"] += 1
    weekly_dirty = True
    save_weekly_report(force=True)


def evaluate_empty_alert(now_ms=None):
    """Check whether the room has been empty with a load ON for 30 seconds."""
    global empty_with_load_since_ms, alert_active, alert_logged_for_spell
    if now_ms is None:
        now_ms = clock.ticks_ms()

    if people_inside == 0 and is_load_on():
        if empty_with_load_since_ms is None:
            empty_with_load_since_ms = now_ms
        if clock.elapsed_ms(empty_with_load_since_ms, now_ms) >= config.EMPTY_ALERT_DELAY_MS:
            alert_active = True
            if not alert_logged_for_spell:
                alert_logged_for_spell = True
                ma = latest_reading["current_ma"]
                _record_alert(
                    "Room empty for %d s - %s left ON (%.2f mA)"
                    % (config.EMPTY_ALERT_DELAY_MS // 1000, classify_load(ma), ma)
                )
    else:
        empty_with_load_since_ms = None
        alert_logged_for_spell = False
        alert_active = False


def on_doorway_change():
    """Sync occupancy counts after a doorway crossing and re-evaluate alerts."""
    global people_inside, recorded_entries, weekly_dirty
    people_inside = occupancy.get_count()
    entered_now = occupancy.get_entered()
    if entered_now > recorded_entries:
        _today_bucket()["entries"] += entered_now - recorded_entries
        recorded_entries = entered_now
        weekly_dirty = True
    print(
        "People inside:", people_inside,
        "| entered:", entered_now,
        "|", "OCCUPIED" if people_inside else "EMPTY",
    )
    evaluate_empty_alert()


def reset_count(new_count):
    """Force the room count from the dashboard and reset active alert timers."""
    global people_inside, empty_with_load_since_ms, alert_active, alert_logged_for_spell
    occupancy.reset(new_count)
    people_inside = new_count
    empty_with_load_since_ms = None
    alert_logged_for_spell = False
    alert_active = False
    evaluate_empty_alert()


def step_current_if_due():
    """Non-blocking calibration and 1 Hz current/energy sampling step."""
    global last_cal_step_ms, last_sample_ms, latest_reading
    global power_w, total_wh, wasted_wh, waste_duration_s, weekly_dirty

    now_ms = clock.ticks_ms()

    if not current_sensor.is_calibrated:
        if clock.elapsed_ms(last_cal_step_ms, now_ms) >= config.CALIBRATION_PERIOD_MS:
            last_cal_step_ms = now_ms
            if current_sensor.calibrate_step():
                last_sample_ms = clock.ticks_ms()
                print(
                    "Calibrated | zero:", current_sensor.zero_offset_counts,
                    "| threshold:", current_sensor.noise_threshold_counts,
                )
        return

    if clock.elapsed_ms(last_sample_ms, now_ms) < config.CURRENT_SAMPLE_PERIOD_MS:
        return

    dt_seconds = max(0.0, clock.elapsed_s(last_sample_ms, now_ms))
    last_sample_ms = now_ms

    latest_reading = current_sensor.read_current()
    current_ma = latest_reading["current_ma"]
    voltage_v = latest_reading["voltage_v"]
    power_w = config.SUPPLY_VOLTAGE_V * (current_ma / 1000.0)
    delta_wh = (power_w * dt_seconds) / 3600.0

    bucket = _today_bucket()
    if delta_wh > 0.0:
        total_wh += delta_wh
        bucket["total_wh"] += delta_wh
        weekly_dirty = True
    if current_ma > bucket["peak_ma"]:
        bucket["peak_ma"] = current_ma
        weekly_dirty = True
    if people_inside == 0 and current_ma > config.ALERT_CURRENT_MA:
        wasted_wh += delta_wh
        waste_duration_s += dt_seconds
        bucket["wasted_wh"] += delta_wh
        bucket["waste_s"] += dt_seconds
        weekly_dirty = True

    evaluate_empty_alert(now_ms)
    save_weekly_report()

    print(
        "Vsense: {:.4f} V | Current: {:.2f} mA | Load: {} | Wasted: {:.4f} Wh".format(
            voltage_v, current_ma, classify_load(current_ma), wasted_wh
        )
    )
    history.append([now_ms, current_ma, voltage_v, people_inside])
    if len(history) > config.HISTORY_CAPACITY:
        del history[0]


# ---- 5. DASHBOARD JSON & CSV BUILDERS -------------------------------
def build_weekly_csv():
    """Return 7-day energy & alert summary formatted as CSV."""
    currency_col = config.CURRENCY_SYMBOL.replace(",", "")
    rows = ["date,total_wh,wasted_wh,wasted_cost_%s,waste_seconds,alerts,entries,peak_ma" % currency_col]
    for date_key in sorted(weekly_report.keys(), reverse=True):
        day = weekly_report[date_key]
        cost = (day["wasted_wh"] / 1000.0) * config.TARIFF_PER_KWH
        rows.append("%s,%.4f,%.4f,%.4f,%d,%d,%d,%.2f" % (
            date_key, day["total_wh"], day["wasted_wh"], cost,
            int(day["waste_s"]), day["alerts"], day["entries"], day["peak_ma"],
        ))
    return "\n".join(rows) + "\n"


def build_history_csv():
    """Return rolling 2-minute current history formatted as CSV."""
    ref_ticks_ms = clock.ticks_ms()
    ref_unix_s = clock.unix_now()
    rows = ["unix_time,current_ma,voltage_v,power_w,people,detected_load"]
    for sample_ms, sample_ma, sample_v, sample_people in history:
        unix_ts = clock.ticks_to_unix(sample_ms, ref_ticks_ms, ref_unix_s)
        sample_power = config.SUPPLY_VOLTAGE_V * (sample_ma / 1000.0)
        rows.append('%d,%.2f,%.4f,%.3f,%d,"%s"' % (
            int(unix_ts), sample_ma, sample_v, sample_power,
            sample_people, classify_load(sample_ma),
        ))
    return "\n".join(rows) + "\n"


def build_status():
    """Return status dictionary consumed by /api/status in web.py."""
    ref_ticks_ms = clock.ticks_ms()
    ref_unix_s = clock.unix_now()
    reading = latest_reading or {}

    weekly_rows = []
    for date_key in sorted(weekly_report.keys(), reverse=True):
        day = weekly_report[date_key]
        weekly_rows.append({
            "date": date_key,
            "total_wh": round(day["total_wh"], 4),
            "wasted_wh": round(day["wasted_wh"], 4),
            "cost": round((day["wasted_wh"] / 1000.0) * config.TARIFF_PER_KWH, 4),
            "waste_s": int(day["waste_s"]),
            "alerts": day["alerts"],
            "entries": day["entries"],
            "peak_ma": round(day["peak_ma"], 1),
        })

    empty_elapsed_s = None
    if people_inside == 0 and empty_with_load_since_ms is not None:
        empty_elapsed_s = clock.elapsed_ms(empty_with_load_since_ms, ref_ticks_ms) // 1000

    cal_ma = reading.get("current_ma") if current_sensor.is_calibrated else None
    return {
        "ok": True,
        "now": ref_unix_s,
        "clock_synced": clock.is_synced,
        "people": people_inside,
        "entered": occupancy.get_entered(),
        "empty_for_s": empty_elapsed_s,
        "empty_alert_s": config.EMPTY_ALERT_DELAY_MS // 1000,
        "load_on": is_load_on(),
        "detected_load": classify_load(cal_ma),
        "alert_active": alert_active,
        "alert_current_ma": config.ALERT_CURRENT_MA,
        "calibrated": current_sensor.is_calibrated,
        "current_ma": reading.get("current_ma"),
        "voltage_v": reading.get("voltage_v"),
        "power_w": round(power_w, 3),
        "total_wh": round(total_wh, 4),
        "wasted_wh": round(wasted_wh, 4),
        "wasted_cost": round((wasted_wh / 1000.0) * config.TARIFF_PER_KWH, 4),
        "waste_s": int(waste_duration_s),
        "supply_volts": config.SUPPLY_VOLTAGE_V,
        "tariff_per_kwh": config.TARIFF_PER_KWH,
        "currency": config.CURRENCY_SYMBOL,
        "weekly": weekly_rows,
        "interval_ms": config.CURRENT_SAMPLE_PERIOD_MS,
        "history": [
            [clock.ticks_to_unix(t_ms, ref_ticks_ms, ref_unix_s), ma]
            for t_ms, ma, _, _ in history
        ],
        "alerts": [
            {
                "id": aid,
                "t": clock.ticks_to_unix(a_ms, ref_ticks_ms, ref_unix_s),
                "text": text,
            }
            for aid, a_ms, text in alerts
        ],
    }
