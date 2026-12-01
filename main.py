"""Scheduler: runs each task when its period has passed. No sleeps."""
import json
import time
import config
import Occupancy as occupancy
import Current as current
import net

tasks = []
last_people = 0


def run_due(now):
    for task in tasks:
        if time.ticks_diff(now, task[2]) >= task[0]:
            task[2] = now
            task[1](now)


def task_occupancy(now):
    global last_people
    alert_fired = occupancy.update(now)

    if occupancy.people_count != last_people:
        last_people = occupancy.people_count
        net.queue({"type": "occupancy", "people": occupancy.people_count})

    if alert_fired:
        print("\aALERT: Room has been empty for 30 seconds")
        net.queue({"type": "alert", "people": occupancy.people_count})


def task_calibrate(now):
    if current.ready:
        return
    if current.calibrate_step():
        print("Calibrated | zero:", current.adc_zero, "| threshold:", current.threshold)
        header = {
            "type": "header",
            "start": list(time.localtime()[:6]),
            "interval_ms": config.CURRENT_PERIOD_MS,
        }
        print(json.dumps(header))
        net.queue(header)


def task_current(now):
    if not current.ready:
        return
    payload = current.read_current()
    print("Vsense: {:.4f} V | Current: {:.1f} mA".format(
        payload["voltage_v"], payload["current_ma"]))
    print(json.dumps(payload))
    net.queue(payload)


def task_net(now):
    net.update(now)


def main():
    net.init()
    now = time.ticks_ms()
    occupancy.start(now)
    print("Door Monitor Started... keep the load OFF while calibrating")

    tasks.append([config.OCCUPANCY_PERIOD_MS, task_occupancy, now])
    tasks.append([config.CAL_PERIOD_MS, task_calibrate, now])
    tasks.append([config.CURRENT_PERIOD_MS, task_current, now])
    tasks.append([config.NET_PERIOD_MS, task_net, now])

    while True:
        run_due(time.ticks_ms())


if __name__ == "__main__":
    main()
    