# API reference

Members of the `open_aula_f75_api` package, imported as `aula` in these examples. Public functions and methods have type hints (the package ships `py.typed`).

| Member | Description |
|---|---|
| `connect(check_model=True)` | Opens the keyboard over USB, the 2.4G dongle or Bluetooth, in this order. Raises `AulaError` if none is found. Use it as a context manager, or call `close()`. Before the first write, the device UUID must be `F75_UUID`, or every write raises `AulaError`; `check_model=False` skips that check |
| `kb.uuid(timeout)` | The device UUID (6 bytes, big endian, as an int): `3298534883533` (`F75_UUID`) on the F75. `None` if the keyboard does not answer |
| `kb.name` | `"USB"`, `"2.4G"` or `"Bluetooth"` |
| `kb.info()` | Connection, battery, battery status, macOS mode, polling rate in Hz, low latency and light effect. Fast on every connection |
| `kb.set_light_effect(code)` | Sets a light effect from `EFFECTS`. Raises `ValueError` for codes the F75 does not support |
| `kb.set_mac_mode(on)` | Turns the macOS key layout on or off |
| `kb.set_polling_rate(hz)` | 250, 500 or 1000 Hz (`POLLING_RATES`) |
| `kb.set_low_latency(on)` | Turns low latency mode on or off |
| `kb.set_win_lock(on)` | Locks or unlocks the Win key |
| `kb.set_sleep_timer(seconds)` | Idle time before the keyboard sleeps, from `SLEEP_TIMES` (30 s to 60 min, `0` = never) |
| `kb.set_effect_brightness(effect, level)`, `kb.set_effect_speed(effect, level)` | Brightness (0–9, `BRIGHTNESS_LEVELS`) or speed (1–4, `LEVELS`) of one effect. Each effect keeps its own values |
| `kb.set_effect_multicolor(effect, on)` | Built-in colors (`True`) or the effect's own single color (`False`) |
| `kb.get_effect_color(effect)`, `kb.set_effect_color(effect, rgb)` | Own color of an effect from `COLOR_EFFECTS`, as `(r, g, b)` with 0–255 values. It shows when `set_effect_multicolor(effect, False)` |
| `kb.set_color(rgb, brightness=None)`, `kb.color()` | Lights the whole keyboard in one color: the "always on" effect (`1`) with its own color, as the driver does. `brightness` 0–9, unchanged if `None`; the per-key colors are not touched. Two verified writes (color table, then settings block). `color()` returns that `(r, g, b)`, or `None` when another effect or "always on" in built-in colors is shown |
| `kb.get_color_table()`, `kb.set_color_table(data)` | Whole color table: 512 bytes over USB, the first 490 over the dongle and Bluetooth (`set_color_table` takes both). `get_color_table` returns `None` if it could not be read; `set_color_table` returns `True` if the read-back matches |
| `kb.get_key_colors()` | `{key name: (r, g, b)}` for the 80 keys of the custom effect (`277`) |
| `kb.set_key_color(name, rgb)`, `kb.set_key_colors({name: rgb})` | Changes the custom effect's color of some keys; the others keep theirs. Names from `KEYS`, for example `"ESC"`, `"F1"`, `"A"`, `"SPACE"`. The colors show with `set_light_effect(277)` |
| `kb.fill(rgb)` | Sets every key of the custom effect to one color (writes without reading first, then reads back) |
| `kb.get_key_planes()`, `kb.set_key_planes(data)` | Raw per-key colors: 378 bytes, planes R, G, B of 126 bytes, indexed by light position − 8. `get_key_planes` returns `None` if it could not be read; `set_key_planes` returns `True` if the read-back matches |
| `kb.keymap(layer)` | `{key name: value name}` of a layer (`0` default, `1` Fn1, `2` Fn2) for the 80 keys in `KEYS`, for example `{"ESC": "ESC", "F10": "MUTE", ...}` |
| `kb.remap(layer, key, value)` | Makes a key send `value` on a layer: a name from `KEYCODES` (`"B"`, `"MUTE"`, `"MOUSE_LEFT"`, `"FN"`, `"NONE"`), a combination (`"LCTRL+LSHIFT+ESC"`), `macro_key(...)` or a raw 4-byte value. Writes the whole layer and verifies it. Raises `AulaError` if layer 0 would have no Fn key left |
| `kb.reset_layer(layer)` | Overwrites a layer with `DEFAULT_KEYMAP`, captured from one ANSI F75 (it may not match other variants or firmware), and reads it back |
| `kb.get_keymap(layer)`, `kb.set_keymap(layer, data)` | Raw layer: 504 bytes, 4 per key, big endian, the key with keymap position p at p − 8. `get_keymap` returns `None` if it could not be read; `set_keymap` returns `True` if the read-back matches, and raises `AulaError` for a layer 0 without a Fn key (type `0x0D`) |
| `key_name(value)`, `key_value(name)` | Convert a 4-byte key value to a name (`"LALT+TAB"`, `"MACRO 0 repeat 1"`, or hex when not decoded) and back |
| `macro_key(slot, mode, count)` | Value of a key that plays a macro slot; `mode` from `MACRO_MODES`, the driver's names: `"circle"` plays it `count` (1–255) times (the default, once), `"repeat"` while the key is held, `"button"` until any key is pressed |
| `kb.set_macros(macros)` | Writes the whole macro table, replacing every macro: a list of `(name, events)`, item k in slot k; each event is `(key, "down" or "up", delay_ms)`, the delay being the pause after it (0–1048575 ms). Keys: names from `KEYCODES` (keys and modifiers) and the `MOUSE_*` buttons; at most 150 events per macro and 8192 bytes in all. `set_macros([])` clears the table (it writes one zeroed page). Verified by reading it back |
| `kb.macros()` | The macro table as written by `set_macros()` |
| `kb.assign_macro(layer, key, slot, mode, count)` | Makes a key play a macro slot (see `macro_key()`). Writes the whole layer |
| `encode_macros(macros)`, `decode_macros(data)` | Convert a macro list to the raw table and back, without a keyboard. `decode_macros` raises `AulaError` for an invalid header (more than 256 macros, a first offset that is not 4 × their number, a macro outside the table) |
| `kb.get_macro_table()`, `kb.set_macro_table(data)` | Raw macro table, in 512-byte pages (`MACRO_PAGES` at most), read up to the end of the macros its header lists (page 0 only for an invalid header). `get_macro_table` returns `None` if it could not be read; over Bluetooth `timeout` applies to each page; `set_macro_table` returns `True` if the read-back matches |
| `MACRO_MODES`, `MACRO_MAX_EVENTS`, `MACRO_PAGES` | Playback modes for `macro_key()` (`circle`, `button`, `repeat`); 150 events per macro, the driver's limit; 16 pages of 512 bytes |
| `Macro`, `MacroEvent`, `Rgb` | Type aliases: `(name, [MacroEvent, ...])`, `(key, "down" or "up", delay_ms)`, `(r, g, b)` |
| `kb.settings()` | The whole block as a `Settings` dataclass: `mac_mode`, `polling_rate`, `low_latency`, `light_effect`, `win_lock`, `sleep_timer` and `effects` (`{code: EffectSettings(brightness, speed, color_flag)}`) |
| `kb.set_settings(settings)` | Writes a changed `Settings` back. Only the changed fields are validated; the whole block is written and verified |
| `kb.update(change)` | Reads the settings block, calls `change(data)` to edit it in place, writes it back and verifies it |
| `kb.update_head(change)` | Same, limited to the first 14 bytes (macOS mode, polling, light effect) |
| `kb.get_basic()` | Full 128-byte settings block, or `None` if it could not be read |
| `kb.restore(data)` | Writes back a block returned by `get_basic()`, also one saved over another connection, and verifies it |
| `kb.set_basic(data)` | Low-level write; raises `AulaError` for a block that fails `valid()`; returns `True` if the read-back of the whole block matches |
| `kb.battery()`, `kb.head()` | Battery level in %, first 14 bytes of the settings block |
| `kb.battery_status()` | `(level, status)`: battery level in % and the raw status byte (bit 4 `0x10` = USB cable plugged in; the rest not decoded). `(None, None)` if the keyboard does not answer |
| `kb.notification(timeout=1.0)` | Next unsolicited notification over 2.4G or Bluetooth: `{"type": "online", "online": bool}`, `{"type": "battery", "level": 100, "status": 1}` or `{"type": n, "data": [...]}`; `None` after `timeout` seconds. Raises `AulaError` over USB |
| `kb.factory_reset(mode=0, confirm=False)` | **Factory reset.** Raises `AulaError` unless `confirm=True`. `mode` must be `0`, the only value the driver sends (`ValueError` otherwise). Never tested on a keyboard; returns `True` when the keyboard answers (USB: always, no answer is read) |
| `EFFECTS` | Light effect codes supported by the F75, with names |
| `Effect` | The same codes as an `IntEnum` (`Effect.RAINBOW == 3`), accepted wherever an effect code is |
| `KEYS` | The 80 keys of the F75, row by row: `{name: (keymap position, light position)}` |
| `KEYCODES`, `MODIFIERS` | Key names for `remap()` and their 4-byte values; modifier bits for combinations |
| `LAYERS`, `DEFAULT_KEYMAP` | `(0, 1, 2)`; the factory keymap of each layer, as `{keymap position: value}`, captured from one ANSI F75 |
| `COLOR_TABLE_TAIL`, `KEYMAP_TAIL` | Bytes the driver writes after what wireless reads return: color table bytes 490–511, keymap bytes 504–511 |
| `COLOR_EFFECTS` | Effects with their own color: 1, 2, 4, 5, 7, 8, 10, 11, 12, 13 |
| `POLLING_RATES`, `SLEEP_TIMES`, `LEVELS`, `BRIGHTNESS_LEVELS` | Values the setters accept: as in the official driver, except brightness, which takes the keyboard's 0–9 |
| `Settings.from_block(data)`, `settings.apply(data)` | Parse a block returned by `get_basic()`, and write a `Settings` into one |
| `EffectSettings` | One effect's `brightness`, `speed` and `color_flag`, as in `Settings.effects` |
| `valid(data)` | Checks a settings block: a list or tuple of 128 ints 0–255 ending with `5A A5` |
| `Usb`, `Dongle`, `Ble` | The classes `connect()` returns, one per connection; each takes an open `hid.device` and `check_model=True` |
| `F75_UUID` | `3298534883533`, the UUID that writes require |
| `AulaError` | Raised when the keyboard is missing or a read or write fails |

**Low-level reads and writes, the same on every connection.** The data getters (`get_basic()`, `get_color_table()`, `get_key_planes()`, `get_keymap()`, `get_macro_table()`, `uuid()`) take an optional `timeout` in seconds (`None` means `TIMEOUT`; USB answers at once and ignores it). They, `head()` and `battery_status()` return `None` (`(None, None)` for `battery_status()`) when the keyboard gives no complete, valid reply, over USB too. The raw setters (`set_basic()`, `set_color_table()`, `set_key_planes()`, `set_keymap()`, `set_macro_table()`) raise `ValueError` for data of the wrong size or with a value that is not an int 0–255, before anything is sent; they return `False` when the read-back differs (or a wireless frame is not acknowledged), and raise `AulaError` when a USB transfer fails (hidapi errors are wrapped). The high-level methods turn every `None` and `False` into `AulaError`.

Every setter raises `ValueError` for a value outside its list, before anything is written. Every write stops the keyboard for about a second, so the setters that read first write nothing when the value is already set; `fill()`, `reset_layer()`, `set_macros()`, `restore()` and the raw setters always write (see [Limitations](limitations.md)).

The settings block layout is in [docs/protocol.md](protocol.md#settings-block). With `settings()` you can change several fields in one write:

```python
import open_aula_f75_api as aula

with aula.connect() as kb:
    s = kb.settings()
    s.win_lock = True
    s.effects[1].speed = 2
    kb.set_settings(s)
```
