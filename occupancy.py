"""
occupancy.py - Directional doorway occupancy counter (interrupt + superloop style).

Uses two active-low IR sensors on the outside and inside of the doorway:
  - Outside beam breaks first, then Inside -> Person ENTERED (+1)
  - Inside beam breaks first, then Outside -> Person LEFT    (-1, never below 0)

Pin falling-edge interrupts record the exact millisecond each beam breaks, and
update_occupancy() resolves crossings non-blockingly from the main while-True loop.
"""
import machine
from machine import Pin

import clock
import config

# ---- 1. STATE -------------------------------------------------------
outside_sensor = None
inside_sensor = None

people_inside = 0
total_entered = 0

outside_fall_ms = None
inside_fall_ms = None
waiting_for_clear = False
clear_since_ms = None


# ---- 2. INTERRUPT HANDLERS (record WHEN, nothing else) --------------
def _on_outside_edge(pin):
    """Hardware interrupt handler: stamp first outside beam break."""
    global outside_fall_ms
    if outside_fall_ms is None:
        outside_fall_ms = clock.ticks_ms()


def _on_inside_edge(pin):
    """Hardware interrupt handler: stamp first inside beam break."""
    global inside_fall_ms
    if inside_fall_ms is None:
        inside_fall_ms = clock.ticks_ms()


# ---- 3. HELPER FUNCTIONS --------------------------------------------
def _read_trigger_times():
    """Copy both interrupt timestamps safely with interrupts paused."""
    irq_state = machine.disable_irq()
    out_ms = outside_fall_ms
    in_ms = inside_fall_ms
    machine.enable_irq(irq_state)
    return out_ms, in_ms


def _clear_trigger_times():
    """Reset both interrupt timestamps once the doorway is clear again."""
    global outside_fall_ms, inside_fall_ms
    irq_state = machine.disable_irq()
    outside_fall_ms = None
    inside_fall_ms = None
    machine.enable_irq(irq_state)


def _beams_are_clear(now_ms):
    """Return True once both beams stay unblocked (1) for BEAM_CLEAR_MS."""
    global clear_since_ms
    if outside_sensor.value() == 1 and inside_sensor.value() == 1:
        if clear_since_ms is None:
            clear_since_ms = now_ms
        if clock.elapsed_ms(clear_since_ms, now_ms) >= config.BEAM_CLEAR_MS:
            clear_since_ms = None
            return True
    else:
        clear_since_ms = None
    return False


def _resolve_direction(out_ms, in_ms):
    """Update count from a valid two-beam crossing; return True if count changed."""
    global people_inside, total_entered
    gap_ms = clock.elapsed_ms(out_ms, in_ms)
    if gap_ms == 0 or abs(gap_ms) > config.CROSSING_WINDOW_MS:
        return False
    if gap_ms > 0:
        people_inside += 1
        total_entered += 1
        return True
    if people_inside > 0:
        people_inside -= 1
        return True
    return False


# ---- 4. PUBLIC FUNCTIONS --------------------------------------------
def start(outside_pin=config.OUTSIDE_IR_PIN, inside_pin=config.INSIDE_IR_PIN):
    """Set up both doorway IR sensor pins and attach falling-edge interrupts."""
    global outside_sensor, inside_sensor, people_inside, total_entered
    global waiting_for_clear, clear_since_ms
    stop()

    people_inside = 0
    total_entered = 0
    waiting_for_clear = False
    clear_since_ms = None
    _clear_trigger_times()

    outside_sensor = Pin(outside_pin, Pin.IN, Pin.PULL_UP)
    inside_sensor = Pin(inside_pin, Pin.IN, Pin.PULL_UP)
    outside_sensor.irq(trigger=Pin.IRQ_FALLING, handler=_on_outside_edge)
    inside_sensor.irq(trigger=Pin.IRQ_FALLING, handler=_on_inside_edge)


def stop():
    """Detach doorway pin interrupts."""
    if outside_sensor is not None:
        outside_sensor.irq(handler=None)
    if inside_sensor is not None:
        inside_sensor.irq(handler=None)


def update_occupancy():
    """Run one non-blocking step of the doorway state machine; return True on count change."""
    global outside_fall_ms, inside_fall_ms, waiting_for_clear
    now_ms = clock.ticks_ms()

    if waiting_for_clear:
        if _beams_are_clear(now_ms):
            _clear_trigger_times()
            waiting_for_clear = False
        return False

    out_ms, in_ms = _read_trigger_times()
    if out_ms is not None and in_ms is not None:
        changed = _resolve_direction(out_ms, in_ms)
        waiting_for_clear = True
        return changed

    if out_ms is not None and clock.elapsed_ms(out_ms, now_ms) > config.CROSSING_WINDOW_MS:
        outside_fall_ms = None
    if in_ms is not None and clock.elapsed_ms(in_ms, now_ms) > config.CROSSING_WINDOW_MS:
        inside_fall_ms = None
    return False


def get_count():
    """Return current number of people inside the room."""
    return people_inside


def get_entered():
    """Return total number of entries since start()."""
    return total_entered


def reset(new_count=0):
    """Manually set people_inside to fix drift from the dashboard."""
    global people_inside
    people_inside = new_count
