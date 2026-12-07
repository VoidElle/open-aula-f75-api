"""Print connection, battery level and status, macOS mode, polling rate, low latency and current light effect."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

try:
    with aula.connect() as kb:
        info = kb.info()
except aula.AulaError as e:
    sys.exit(f"error: {e}")

for key, value in info.items():
    print(f"{key:14} {value}")
print(f"{'effect name':14} {aula.EFFECTS.get(info['light_effect'], 'unknown')}")
