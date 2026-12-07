"""Save everything readable to a JSON file, or write it back.

Usage: python backup_restore.py backup|restore [file]   (default file: backup.json)
A backup saves the settings block, and what the connection can read of the color table (2.4G), the per-key colors,
the 3 keymap layers and the macro table (2.4G). Back up over USB or the 2.4G dongle: Bluetooth cannot read them.
A restore writes back every part the file holds, over any connection (USB, 2.4G or Bluetooth), the settings block
last; parts the connection cannot write are skipped with a message. Backups made by older versions (settings only)
restore too.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

if len(sys.argv) not in (2, 3) or sys.argv[1] not in ("backup", "restore"):
    sys.exit(__doc__)
path = sys.argv[2] if len(sys.argv) > 2 else "backup.json"
# part -> (read, write); the settings block is handled on its own
PARTS = {
    "colors": (lambda kb: kb.get_color_table(), lambda kb, d: kb.set_color_table(d)),
    "planes": (lambda kb: kb.get_key_planes(), lambda kb, d: kb.set_key_planes(d)),
    **{f"keymap{n}": (lambda kb, n=n: kb.get_keymap(n), lambda kb, d, n=n: kb.set_keymap(n, d)) for n in aula.LAYERS},
    "macros": (lambda kb: kb.get_macro_table(), lambda kb, d: kb.set_macro_table(d)),
}

try:
    with aula.connect() as kb:
        if sys.argv[1] == "backup":
            data = kb.get_basic()
            if not aula.valid(data):
                sys.exit("could not read settings")
            saved = {"format": 2, "connection": kb.name, "basic": data}
            for name, (read, _) in PARTS.items():
                try:
                    part = read(kb)
                except aula.AulaError as e:
                    print(f"skipped {name}: {e}")
                    continue
                if not part:
                    sys.exit(f"could not read {name}")
                saved[name] = part
            with open(path, "w") as f:
                json.dump(saved, f)
            print("saved", path, "with", ", ".join(k for k in saved if k in PARTS or k == "basic"))
        else:
            with open(path) as f:
                saved = json.load(f)
            if not aula.valid(saved.get("basic")):
                sys.exit(f"{path} holds no valid settings block")
            for name, (_, write) in PARTS.items():
                if name in saved:
                    try:
                        ok = write(kb, saved[name])
                    except aula.AulaError as e:
                        print(f"skipped {name}: {e}")
                        continue
                    if not ok:
                        sys.exit(f"writing {name} failed or read-back differs")
                    print("restored", name)
            kb.restore(saved["basic"])  # last: over Bluetooth, one-frame settings writes need a settings write last
            print("restored settings from", path)
except aula.AulaError as e:
    sys.exit(f"error: {e}")
