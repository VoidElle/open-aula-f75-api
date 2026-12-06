"""Save the settings block to a JSON file, or write it back.

Usage: python backup_restore.py backup|restore [file]   (default file: backup.json)
Restore a backup over the same connection (USB or Bluetooth) it was made on.
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aula

if len(sys.argv) < 2 or sys.argv[1] not in ("backup", "restore"):
    sys.exit(__doc__)
path = sys.argv[2] if len(sys.argv) > 2 else "backup.json"

with aula.connect() as kb:
    if sys.argv[1] == "backup":
        data = kb.get_basic()  # slow over Bluetooth
        if data is None:
            sys.exit("could not read settings")
        with open(path, "w") as f:
            json.dump({"connection": kb.name, "basic": data}, f)
        print("saved", path)
    else:
        with open(path) as f:
            saved = json.load(f)
        if saved.get("connection", kb.name) != kb.name:
            sys.exit(f"backup was made over {saved['connection']}, keyboard is on {kb.name}")
        kb.restore(saved["basic"])
        print("restored", path)
