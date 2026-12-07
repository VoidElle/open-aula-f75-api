# Usage

```python
import open_aula_f75_api as aula

with aula.connect() as kb:          # USB, then 2.4G dongle, then Bluetooth
    print(kb.info())                # {'connection': '2.4G', 'battery': 100, 'battery_status': 1, 'cable': False, ...}
    kb.set_light_effect(aula.Effect.RAINBOW)  # or its code, 3: see aula.EFFECTS
    kb.set_mac_mode(True)
    kb.set_sleep_timer(600)         # seconds, see aula.SLEEP_TIMES
    kb.set_effect_brightness(3, 9)  # rainbow at full brightness (0-9)
    kb.set_effect_color(1, (0, 128, 255))  # "always on" in light blue...
    kb.set_effect_multicolor(1, False)     # ...instead of its built-in colors
    kb.set_light_effect(277)               # show the custom effect
    kb.fill((0, 0, 40))                    # custom effect: every key dim blue...
    kb.set_key_colors({"W": (255, 0, 0), "A": (255, 0, 0), "S": (255, 0, 0), "D": (255, 0, 0)})  # ...WASD red
    kb.remap(2, "CAPS", "LCTRL+C")         # Caps sends Ctrl+C on the Fn2 layer
    print(kb.keymap(1)["F10"])             # MUTE
    kb.reset_layer(2)                      # back to the factory keymap
    kb.set_macros([("copy", [("LCTRL", "down", 20), ("C", "down", 20), ("C", "up", 20), ("LCTRL", "up", 0)])])
    kb.assign_macro(2, "CAPS", 0)          # Caps plays macro 0 once on the Fn2 layer
    print(kb.macros())                     # [("copy", [("LCTRL", "down", 20), ...])]
```

Every write raises `aula.AulaError` if the block cannot be read or is malformed, or if it does not read back as written (every connection reads it back).
