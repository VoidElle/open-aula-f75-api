"""Print the battery level and status, listen for connection notifications, or factory reset the keyboard.

Usage: python device.py                       print battery level and status byte
       python device.py listen [SECONDS]      print the notifications the 2.4G dongle or Bluetooth sends (default 60 s)
       python device.py factory-reset --i-understand-this-erases-everything
                                              FACTORY RESET (untested): expect to lose the whole configuration
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import open_aula_f75_api as aula

FLAG = "--i-understand-this-erases-everything"
WARNING = """WARNING: a factory reset restores the keyboard to its factory settings. Expect to lose the whole configuration:
settings, light effects, effect colors, per-key colors, keymap layers and macros (the driver does not say which parts
it resets). It cannot be undone, and it was never tested by this library. Take a backup first
(examples/backup_restore.py)."""  # noqa: E501

args = sys.argv[1:]
if args[:1] == ["factory-reset"]:
    print(WARNING)
    if args[1:] != [FLAG]:
        sys.exit(f"Not reset. To do it, run: python device.py factory-reset {FLAG}")
if args and not (args[0] == "listen" and len(args) <= 2 or args[0] == "factory-reset"):
    sys.exit(__doc__)
try:
    with aula.connect() as kb:
        if not args:
            level, status = kb.battery_status()
            print(f"connection {kb.name}\nbattery    {level}%\nstatus     {status}")
        elif args[0] == "listen":
            seconds = float(args[1]) if len(args) == 2 else 60
            print(f"listening {seconds:g} s on {kb.name}...")
            end = time.time() + seconds
            while time.time() < end:
                note = kb.notification(end - time.time())
                if note:
                    print(time.strftime("%X"), note)
        else:
            print("ok" if kb.factory_reset(0, confirm=True) else "no answer")
except aula.AulaError as e:
    sys.exit(f"error: {e}")
