"""Print the own color of every effect that has one, or set one.

Usage: python effect_colors.py               print the colors (2.4G)
       python effect_colors.py 1 255 0 0     set effect 1 to red and switch it to its own color (2.4G)
Over USB the color table is refused (its read offset is not confirmed), over Bluetooth it cannot be read.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

args = sys.argv[1:]
if args and len(args) != 4:
    sys.exit(__doc__)

try:
    with aula.connect() as kb:
        if args:
            effect, *rgb = map(int, args)
            kb.set_effect_color(effect, rgb)
            kb.set_effect_multicolor(effect, False)  # the own color shows only with the built-in colors off
            print("ok")
            sys.exit()
        effects = kb.settings().effects
        for code in aula.COLOR_EFFECTS:
            r, g, b = kb.get_effect_color(code)
            mode = "built-in colors" if effects[code].color_flag == 7 else f"flag {effects[code].color_flag}"
            print(f"{code:3d} {aula.EFFECTS[code]:18} #{r:02x}{g:02x}{b:02x}  {mode}")
except aula.AulaError as e:
    sys.exit(f"error: {e}")
