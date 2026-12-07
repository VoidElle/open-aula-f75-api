"""Turn the macOS key layout on or off. Usage: python mac_mode.py on|off"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

if len(sys.argv) != 2 or sys.argv[1] not in ("on", "off"):
    sys.exit(__doc__)

try:
    with aula.connect() as kb:
        kb.set_mac_mode(sys.argv[1] == "on")
        print("mac mode:", kb.info()["mac_mode"])
except aula.AulaError as e:
    sys.exit(f"error: {e}")
