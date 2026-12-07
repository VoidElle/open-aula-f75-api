"""Print the typed settings, or change one of them.

Usage: python settings.py                       print every setting (USB or 2.4G)
       python settings.py polling 250|500|1000  polling rate in Hz
       python settings.py low_latency on|off
       python settings.py win_lock on|off
       python settings.py sleep 300             seconds before sleep, see aula.SLEEP_TIMES (0 = never)
       python settings.py brightness 1 4        effect code, level 1-4
       python settings.py speed 1 4             effect code, level 1-4
       python settings.py multicolor 1 on|off   built-in colors or the effect's own color
Changes also work over Bluetooth (untested there); Win lock, sleep timer and the brightness and speed of effects
15-17 sit in frames that arrive rarely there, so changing them can take a minute.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

args = sys.argv[1:]
on = args[-1] == "on" if args else None
setters = {
    "polling": lambda kb: kb.set_polling_rate(int(args[1])),
    "low_latency": lambda kb: kb.set_low_latency(on),
    "win_lock": lambda kb: kb.set_win_lock(on),
    "sleep": lambda kb: kb.set_sleep_timer(int(args[1])),
    "brightness": lambda kb: kb.set_effect_brightness(int(args[1]), int(args[2])),
    "speed": lambda kb: kb.set_effect_speed(int(args[1]), int(args[2])),
    "multicolor": lambda kb: kb.set_effect_multicolor(int(args[1]), on),
}
if args and (args[0] not in setters or len(args) < 2):
    sys.exit(__doc__)

try:
    with aula.connect() as kb:
        if args:
            setters[args[0]](kb)
            print("ok")
            sys.exit()
        s = kb.settings()
except aula.AulaError as e:
    sys.exit(f"error: {e}")

for key in ("mac_mode", "polling_rate", "low_latency", "light_effect", "win_lock", "sleep_timer"):
    print(f"{key:13} {getattr(s, key)}")
print("effect             brightness speed color_flag")
for code, e in s.effects.items():
    print(f"{code:3d} {aula.EFFECTS[code]:18} {e.brightness:6d} {e.speed:5d} {e.color_flag:6d}")
