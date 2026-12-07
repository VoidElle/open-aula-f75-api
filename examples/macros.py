"""Print the macro table, write a macro, clear the table, or assign a macro to a key.

Usage: python macros.py                          print every macro and its events (2.4G or Bluetooth)
       python macros.py write hello world        WRITES the macro table: one macro in slot 0 that types the text
                                                 (letters, digits, spaces); every other macro is erased
       python macros.py clear                    WRITES an empty macro table, erasing every macro
       python macros.py assign 2 CAPS 0 [MODE [COUNT]]
                                                 WRITES a keymap layer: the key plays a macro slot; MODE from
                                                 aula.MACRO_MODES (circle: COUNT times, the default once;
                                                 repeat: while held; button: until any key is pressed)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

args = sys.argv[1:]
if not (not args or args[0] == "write" and len(args) > 1 or args == ["clear"]
        or args[0] == "assign" and 4 <= len(args) <= 6 and all(a.isdigit() for a in args[1:2] + args[3:4] + args[5:])):
    sys.exit(__doc__)

try:
    with aula.connect() as kb:
        if not args:
            for slot, (name, events) in enumerate(kb.macros()):
                print(slot, name, " ".join(f"{key} {action} {delay}ms" for key, action, delay in events))
        elif args[0] == "write":
            text = " ".join(args[1:])
            keys = ["SPACE" if c == " " else c.upper() for c in text]
            kb.set_macros([(text, [(k, a, 20) for k in keys for a in ("down", "up")])])
            print("ok")
        elif args == ["clear"]:
            kb.set_macros([])
            print("ok")
        else:
            layer, key, slot = int(args[1]), args[2].upper(), int(args[3])
            kb.assign_macro(layer, key, slot, *args[4:5], *map(int, args[5:6]))
            print("ok")
except aula.AulaError as e:
    sys.exit(f"error: {e}")
