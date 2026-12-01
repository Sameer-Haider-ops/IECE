"""Wi-Fi & HTTP telemetry sender for Pico 2 W."""
import network
import urequests
import json
import time
from machine import Pin

WIFI_SSID = "Umar"
WIFI_PASS = "12345678"
LAPTOP_IP = "10.179.176.99"

START_URL = f"http://{LAPTOP_IP}:5000/api/start-file"
JSON_URL = f"http://{LAPTOP_IP}:5000/upload-json"
DOOR_URL = f"http://{LAPTOP_IP}:5000/api/door"
SEND_INTERVAL_MS = 3000

led = Pin("LED", Pin.OUT)
wlan = network.WLAN(network.STA_IF)

header_queue = []
door_queue = []
power_samples = []
last_send_ms = 0


def init():
    global last_send_ms
    wlan.active(True)
    if not wlan.isconnected():
        print("Connecting to Wi-Fi:", WIFI_SSID)
        wlan.connect(WIFI_SSID, WIFI_PASS)
        while not wlan.isconnected():
            led.toggle()
            time.sleep_ms(300)
    led.value(0)
    print("Wi-Fi Connected! Pico IP:", wlan.ifconfig()[0])
    last_send_ms = time.ticks_ms()


def _post(url, data):
    res = None
    try:
        res = urequests.post(
            url,
            data=json.dumps(data).encode('utf-8'),
            headers={"Content-Type": "application/json"}
        )
        print("Sent ->", url.split("/")[-1], "| Status:", res.status_code)
    except Exception as e:
        print("Send error:", e)
    finally:
        if res is not None:
            res.close()


def queue(item):
    msg_type = item.get("type")

    if msg_type == "header":
        header_queue.append(item)

    elif msg_type in ("alert", "occupancy"):
        door_queue.append({
            "people_inside": item.get("people", 0),
            "total_entered": 0,
            "alert": (msg_type == "alert")
        })

    elif "voltage_v" in item and "current_ma" in item:
        power_samples.append({
            "voltage": item["voltage_v"],
            "current": round(item["current_ma"] / 1000.0, 5)
        })


def update(now):
    global last_send_ms

    if not wlan.isconnected():
        return

    while header_queue:
        hdr = header_queue.pop(0)
        with open("start_time.json", "w") as f:
            json.dump(hdr, f)
        _post(START_URL, hdr)

    while door_queue:
        d = door_queue.pop(0)
        _post(DOOR_URL, d)

    if power_samples and time.ticks_diff(now, last_send_ms) >= SEND_INTERVAL_MS:
        batch = power_samples[:]
        power_samples.clear()
        with open("data.json", "w") as f:
            json.dump(batch, f)
        _post(JSON_URL, batch)
        last_send_ms = time.ticks_ms()
        