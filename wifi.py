"""
wifi.py - Simple Wi-Fi setup for Pico 2 W (AP mode by default, or single Wi-Fi).

If secrets.py is present with WIFI_SSID and WIFI_PASSWORD, joins that 2.4 GHz
WPA2 network. Otherwise (or if joining fails), starts the Pico's own
'IECE-Monitor' access point (password 'iece1234', dashboard at http://192.168.4.1).
"""
import network

import clock

# ---- 1. CONSTANTS ---------------------------------------------------
AP_SSID = "IECE-Monitor"
AP_PASSWORD = "iece1234"
AP_CHANNEL = 6
CONNECT_TIMEOUT_S = 20


# ---- 2. HELPERS -----------------------------------------------------
def _load_single_secrets():
    try:
        import secrets
        return secrets.WIFI_SSID, secrets.WIFI_PASSWORD
    except (ImportError, AttributeError):
        return None


def _sync_ntp_clock():
    try:
        import ntptime
        ntptime.settime()
        clock.sync_from_rtc()
        print("Clock synchronized via NTP.")
    except Exception:
        print("NTP unavailable; first browser visit will sync clock.")


def _start_access_point():
    station = network.WLAN(network.STA_IF)
    try:
        station.disconnect()
    except Exception:
        pass
    station.active(False)
    clock.sleep_ms(500)

    ap = network.WLAN(network.AP_IF)
    ap.active(False)
    if AP_PASSWORD:
        ap.config(essid=AP_SSID, password=AP_PASSWORD, channel=AP_CHANNEL)
    else:
        ap.config(essid=AP_SSID, security=0, channel=AP_CHANNEL)
    ap.active(True)
    while not ap.active():
        clock.sleep_ms(100)
    try:
        ap.config(pm=0xA11140)
    except Exception:
        pass

    ap_ip = ap.ifconfig()[0]
    print("Access point '%s' active -> http://%s" % (AP_SSID, ap_ip))
    return ap_ip


# ---- 3. PUBLIC CONNECT FUNCTION -------------------------------------
def connect():
    """Join single Wi-Fi from secrets.py, or start standalone AP 'IECE-Monitor'."""
    creds = _load_single_secrets()
    if creds is None:
        print("No secrets.py; starting standalone access point.")
        return _start_access_point()

    ssid, password = creds
    station = network.WLAN(network.STA_IF)
    station.active(True)
    try:
        station.config(pm=0xA11140)
    except Exception:
        pass

    print("Wi-Fi: joining %r..." % ssid)
    station.connect(ssid, password)
    for _ in range(CONNECT_TIMEOUT_S * 2):
        if station.isconnected() or station.status() < 0:
            break
        clock.sleep_ms(500)

    if station.isconnected():
        ip_addr = station.ifconfig()[0]
        print("Connected to %r -> http://%s" % (ssid, ip_addr))
        _sync_ntp_clock()
        return ip_addr

    print("Could not join %r; starting access point instead." % ssid)
    station.disconnect()
    station.active(False)
    return _start_access_point()
