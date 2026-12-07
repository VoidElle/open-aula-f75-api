"""Print a keymap layer, remap a key, or reset a layer to the factory keymap.

Usage: python keymap.py [layer]               print what every key sends on a layer (0 default, 1 Fn1, 2 Fn2;
                                              default 0; USB or 2.4G)
       python keymap.py 2 ESC LCTRL+C         remap a key (names in aula.KEYS) to a value: a name from
                                              aula.KEYCODES, a combination such as LCTRL+C, "MACRO 0 repeat 1"
                                              or a raw value such as 0x0004002B
       python keymap.py reset 2               write the factory keymap of a layer (also over Bluetooth)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

args = sys.argv[1:]
if len(args) > 3 or len(args) == 2 and args[0] != "reset":
    sys.exit(__doc__)

with aula.connect() as kb:
    if len(args) == 2:
        kb.reset_layer(int(args[1]))
        print("ok")
    elif len(args) == 3:
        layer, key, value = args
        kb.remap(int(layer), key.upper(), value)
        print("ok")
    else:
        for name, value in kb.keymap(int(args[0]) if args else 0).items():
            print(f"{name:10} {value}")
