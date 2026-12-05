"""
clock.py - Unified dual-clock time system for the Pico 2 W.

Separates timekeeping into two distinct clocks so network clock updates never
corrupt sensor or alert durations:
  1. Monotonic Stopwatch (ticks_ms / elapsed_ms / elapsed_s):
     Wrap-safe millisecond counter since boot for all hardware intervals,
     debounce windows, alert timers, and energy integration (dt).
  2. Wall-Clock UTC (unix_now / ticks_to_unix / today_iso):
     Synchronized once via NTP (station mode) or from the first browser request
     (offline AP mode), and used to retroactively stamp telemetry and logs.
"""
import time

_EPOCH_2000_OFFSET = 946684800 if time.gmtime(0)[0] == 2000 else 0
_wall_offset_s = 0
is_synced = time.localtime()[0] >= 2025


def ticks_ms():
    """Return monotonic milliseconds since boot."""
    if hasattr(time, "ticks_ms"):
        return time.ticks_ms()
    return int(time.monotonic() * 1000)


def elapsed_ms(start_ms, end_ms=None):
    """Return wrap-safe elapsed milliseconds from start_ms to end_ms (or now)."""
    if end_ms is None:
        end_ms = ticks_ms()
    if hasattr(time, "ticks_diff"):
        return time.ticks_diff(end_ms, start_ms)
    return end_ms - start_ms


def elapsed_s(start_ms, end_ms=None):
    """Return wrap-safe elapsed seconds as a float."""
    return elapsed_ms(start_ms, end_ms) / 1000.0


def sleep_ms(duration_ms):
    """Blocking millisecond delay for hardware startup and standalone tests."""
    if hasattr(time, "sleep_ms"):
        time.sleep_ms(duration_ms)
    else:
        time.sleep(duration_ms / 1000.0)


def unix_now():
    """Return current wall-clock time in UTC Unix seconds."""
    return int(time.time()) + _EPOCH_2000_OFFSET + _wall_offset_s


def sync_from_unix(browser_unix_s):
    """Synchronize wall-clock offset using a Unix timestamp from a browser."""
    global _wall_offset_s, is_synced
    _wall_offset_s = int(browser_unix_s) - (int(time.time()) + _EPOCH_2000_OFFSET)
    is_synced = True


def sync_from_rtc():
    """Mark wall-clock as synchronized after hardware RTC is set via NTP."""
    global _wall_offset_s, is_synced
    _wall_offset_s = 0
    is_synced = True


def ticks_to_unix(event_ticks_ms, ref_ticks_ms=None, ref_unix_s=None):
    """Convert a monotonic ticks_ms timestamp into exact integer UTC Unix seconds."""
    if ref_ticks_ms is None:
        ref_ticks_ms = ticks_ms()
    if ref_unix_s is None:
        ref_unix_s = unix_now()
    return int(ref_unix_s) - (elapsed_ms(event_ticks_ms, ref_ticks_ms) // 1000)


def today_iso():
    """Return 'YYYY-MM-DD' in UTC once synced, or 'unsynced' prior to sync."""
    if not is_synced:
        return "unsynced"
    rtc_seconds = unix_now() - _EPOCH_2000_OFFSET
    year, month, day = time.gmtime(rtc_seconds)[:3]
    return "%04d-%02d-%02d" % (year, month, day)
