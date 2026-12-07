"""Print the per-key colors of the custom effect, or change them and switch to it.

Usage: python key_colors.py                 print the color of every key (USB or 2.4G)
       python key_colors.py ESC 255 0 0     show the custom effect and set one key (names in aula.KEYS)
       python key_colors.py fill 0 0 255    show the custom effect and set every key (also over Bluetooth)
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
            name, *rgb = args
            rgb = list(map(int, rgb))
            # the per-key colors show only in the custom effect; set it first: over Bluetooth a settings change
            # right after a per-key write is refused
            kb.set_light_effect(277)
            if name == "fill":
                kb.fill(rgb)
            else:
                kb.set_key_color(name.upper(), rgb)
            print("ok")
            sys.exit()
        for name, (r, g, b) in kb.get_key_colors().items():
            print(f"{name:10} #{r:02x}{g:02x}{b:02x}")
except aula.AulaError as e:
    sys.exit(f"error: {e}")
