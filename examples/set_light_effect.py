"""Set a light effect. Usage: python set_light_effect.py [code]  (no code: list the effects)"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

if len(sys.argv) < 2:
    for code, name in aula.EFFECTS.items():
        print(f"{code:4d}  {name}")
    sys.exit()

try:
    with aula.connect() as kb:
        kb.set_light_effect(int(sys.argv[1]))
        print("light effect:", kb.info()["light_effect"])
except aula.AulaError as e:
    sys.exit(f"error: {e}")
