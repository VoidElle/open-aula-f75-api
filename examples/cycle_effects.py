"""Show every supported light effect for a few seconds, then put the original settings back.

Usage: python cycle_effects.py [seconds]   (over Bluetooth each step takes minutes: it writes
                                           and reads back the whole settings block)
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

delay = float(sys.argv[1]) if len(sys.argv) > 1 else 3

with aula.connect() as kb:
    try:
        original = kb.get_basic()
    except aula.AulaError as e:
        sys.exit(f"error: {e}")
    if not aula.valid(original):
        sys.exit("could not read settings")
    try:
        for code, name in aula.EFFECTS.items():
            data = list(original)
            data[9:11] = [code >> 8, code & 0xFF]
            ok = kb.set_basic(data)
            print(f"{code:4d}  {name:18} {'ok' if ok else 'FAILED'}", flush=True)
            time.sleep(delay)
    finally:
        kb.restore(original)
        print("original settings restored")
