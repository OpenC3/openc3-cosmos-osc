"""Hear a telemetry item: higher value, higher note. Limits changes play an alert.

Set up Sonic Pi as described in sonic_pi_demo.py, edit the settings below, then
start this script. Stop it to stop the sound. The defaults use the COSMOS demo.
"""

TARGET = "<%= target_name %>"
ITEM = "INST__HEALTH_STATUS__TEMP1__CONVERTED"
LOW, HIGH = -100, 100  # Values that play the lowest and highest notes
SECONDS = 0.5  # Time between notes
SCALE = [48, 50, 52, 55, 57, 60, 62, 64, 67, 69, 72, 74, 76, 79, 81, 84]  # C major pentatonic

set_line_delay(0)
last_level = None

while True:
    value, limits = get_tlm_values([ITEM])[0]
    if value is not None:
        position = min(max((value - LOW) / (HIGH - LOW), 0), 1)
        note = SCALE[round(position * (len(SCALE) - 1))]
        cmd(TARGET, "PLAY", {"NOTE": note, "AMP": 0.6, "RELEASE": SECONDS}, log_message=False)

        # Limits states are like RED_LOW, YELLOW_HIGH, GREEN or BLUE
        color = str(limits or "").split("_")[0]
        level = {"RED": "RED", "YELLOW": "YELLOW", "GREEN": "GREEN", "BLUE": "GREEN"}.get(color)
        if level and level != last_level:
            if last_level or level != "GREEN":  # Don't announce a normal start
                print(f"{ITEM} is {limits}: {value}")
                cmd(TARGET, "ALERT", {"LEVEL": level})
            last_level = level
    wait(SECONDS)
