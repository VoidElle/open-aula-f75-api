"""Print connection, battery, macOS mode, polling level and current light effect."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aula

with aula.connect() as kb:
    info = kb.info()

for key, value in info.items():
    print(f"{key:13} {value}")
print(f"{'effect name':13} {aula.EFFECTS.get(info['light_effect'], 'unknown')}")
