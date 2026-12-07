<div align="center">
  <img src="./assets/banner.png" alt="Open AULA F75 API: Python API for lighting and settings, over USB, 2.4G and Bluetooth" width="100%">
  <br><br>
  <a href="#compatibility"><img src="https://img.shields.io/badge/macOS-tested-000000?style=flat-square&logo=apple&logoColor=white" alt="macOS"></a>
  <a href="#compatibility"><img src="https://img.shields.io/badge/Windows%20%7C%20Linux-untested-lightgrey?style=flat-square" alt="Windows and Linux untested"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python"></a>
  <a href="docs/protocol.md"><img src="https://img.shields.io/badge/link-USB%20%7C%202.4G%20%7C%20Bluetooth%20LE-0082FC?style=flat-square&logo=bluetooth&logoColor=white" alt="USB, 2.4G and Bluetooth LE"></a>
  <a href="#why"><img src="https://img.shields.io/badge/official%20driver-not%20required-2ea44f?style=flat-square" alt="No official driver"></a>
  <br>
  <a href="https://github.com/VoidElle/open-aula-f75-api/stargazers"><img src="https://img.shields.io/github/stars/VoidElle/open-aula-f75-api?style=flat-square" alt="stars"></a>
  <a href="https://github.com/VoidElle/open-aula-f75-api/commits/main"><img src="https://img.shields.io/github/last-commit/VoidElle/open-aula-f75-api?style=flat-square" alt="last commit"></a>
</div>

> **Disclaimer:** this is an unofficial, community-developed project. It is not affiliated with, endorsed by, or supported by AULA or Epomaker. All product names and trademarks are the property of their respective owners. Use at your own risk, especially when writing settings.

Python API library to read and change the settings of the **AULA F75** keyboard over USB, the 2.4G dongle or Bluetooth. It was built for macOS, where no official software exists, and it uses [hidapi](https://github.com/libusb/hidapi), so it should also run on Windows and Linux.

> [!WARNING]
> **Take a backup before changing anything.** [`examples/backup_restore.py`](examples/backup_restore.py) saves the settings block, the color table, the per-key colors and the 3 keymap layers and the macro table, and saves nothing if any part cannot be read. Back up and restore over any connection (over Bluetooth it takes many minutes). The high-level methods change only the requested field and verify the result by reading it back.

## Why

The official AULA software only runs on Windows, and its manual says it needs a wired connection. AULA also has a browser-based driver, but it only works in Chrome or Edge and was not tested on macOS. On a Mac you would need a Windows PC or VM just to change the lighting.

The keyboard exposes a vendor HID interface on USB, 2.4G and Bluetooth. The protocol was reconstructed from the official web driver, so this library sends the same commands the vendor software sends.

## What works

- **Info:** connection type, battery level and status byte, whether the USB cable is plugged in, macOS mode, polling rate, low latency, current light effect.
- **Notifications:** the unsolicited frames the 2.4G dongle and Bluetooth send (keyboard online or offline, battery), read one at a time with a timeout.
- **Factory reset:** the driver's reset command, refused unless called with `confirm=True` (never tested on a keyboard).
- **Light effect:** the 14 effects the official driver offers, plus off and custom (`aula.EFFECTS`).
- **macOS mode:** the macOS key layout, on or off.
- **Effect colors:** the own color of each effect that has one (`aula.COLOR_EFFECTS`), read and written in the 512-byte color table.
- **Per-key RGB:** the color of each of the 80 keys in the custom effect (`277`), by key name (`aula.KEYS`), or one color for all.
- **Keymap:** what each of the 80 keys sends on the default, Fn1 and Fn2 layers, by name: basic keys, combinations with modifiers (`LCTRL+C`), media keys, mouse buttons, Fn, macro slots and raw values. Remap one key or reset a layer to the factory keymap.
- **Macros:** recorded sequences of key, modifier and mouse button presses with delays, written as one table and read back, and assigned to keys with a playback mode: a number of times, while held, or until any key is pressed.
- **Settings:** polling rate, low latency, Win key lock, sleep timer, and brightness, speed and built-in colors of each effect, with the values the official driver allows. `settings()` returns them all as a typed `Settings` object.
- **Backup and restore:** the settings block, color table, per-key colors, keymap layers and macros, saved as JSON ([`examples/backup_restore.py`](examples/backup_restore.py)).

**Same API on every connection.** Every method works over USB, the 2.4G dongle and Bluetooth, except `notification()`, which raises `AulaError` over USB (USB sends no notifications). Settings, colors, per-key colors, keymap and macro writes are read back in full and compared. Bluetooth is much slower: see [Limitations](#limitations-read-this-first). `connect()` picks USB first, then the 2.4G dongle, then Bluetooth.

## Compatibility

**Confirmed working on an AULA F75** (device UUID `3298534883533`), macOS 27.2, Python 3.13:

| Connection | VID:PID | Name | Status |
|---|---|---|---|
| USB | `0x258A:0x010C` | Gaming Keyboard | Settings, color table, per-key colors, keymap and macro table read and written, verified, about 20 ms per transfer |
| Bluetooth LE | `0x3554:0xFA07` | AULA-F75 5.0 KB | The whole API, verified on the keyboard: `info()`, `settings()`, the settings setters (`set_polling_rate()` and `set_win_lock()` not yet verified with the current code), effect colors, per-key colors and `fill()`, `keymap()`, `remap()`, `assign_macro()` (`reset_layer()` not yet verified with the current code), `macros()`, `set_macros()` and `backup_restore.py` backup and restore, each change restored and checked byte for byte. Much slower: seconds to minutes per read (see [Limitations](#limitations-read-this-first)) |
| 2.4G dongle | `0x3554:0xFA09` | 2.4G Wireless Receiver | Reads and writes OK, about 50 ms for a full read (same protocol as Bluetooth, no frame loss) |

**Windows and Linux: untested.** The library only uses hidapi, which supports both, and the macOS-only call is skipped elsewhere. On Linux, a udev rule is needed to access `/dev/hidraw*` without root (see [Installation](#installation)). If you try it, please open an issue.

The F75 Max, the ISO versions and other AULA keyboards (F87, F99) appear in the same driver, but some use a different protocol or settings layout. If you try another one, please open an issue with the model, the output of [`examples/info.py`](examples/info.py) and what worked.

## Limitations (read this first)

- **Bluetooth is slow.** The API is the same as over USB and 2.4G, but the keyboard sends long replies faster than it can push them over BLE, so most frames are lost and every full read repeats the request until each frame has arrived. On the test keyboard (macOS), full reads took 3–65 s for the settings block, 60–141 s for the color table, 10–29 s for the per-key colors, 21–304 s for a keymap layer and 28–243 s for the macro table; the time varies widely from one read to the next. Every write is read back in full, and setters, `remap()`, `set_key_color()` and the like read the block first, so one call took 13–72 s for a settings setter and up to about 3 min for the others (`fill()` 7 s, `set_effect_color()` 183 s). With `examples/backup_restore.py`, a backup of everything took 11 min and a restore 7 min. `info()`, `head()` and `battery()` stay fast. A read that has not got every frame after `TIMEOUT` seconds (600 over Bluetooth, 5 over 2.4G) returns `None`, and the high-level methods raise `AulaError`: nothing partial is returned or written. The macro table is read page by page, and the timeout applies to each page. See [docs/protocol.md](docs/protocol.md#frame-loss-on-long-replies).
- **Writes check the device UUID first.** Before the first write of a session the library reads the device UUID (one short request) and refuses every write, `factory_reset()` included, with `AulaError` unless it is `3298534883533` (`F75_UUID`), the F75's UUID in the driver. The driver lists an `AULA_F75_D` with the same USB IDs and another UUID (`3298534884188`): it is refused too. `connect(check_model=False)` skips the check, at your own risk. Reads are never checked. Verified on the keyboard over 2.4G and USB: `uuid()` returned `3298534883533` and a write passed the check. Over Bluetooth the check is not yet verified with the current code.
- **Layer 0 always keeps a Fn key.** A keymap write (`set_keymap()`, so also `remap()`, `assign_macro()` and `reset_layer()`) that would leave layer 0 without any Fn key (type `0x0D`, `"FN"` or `"FN1"`, on one of the 80 keys of `aula.KEYS`) raises `AulaError` before anything is sent, because layers 1 and 2 would become unreachable. Layers 1 and 2 are not checked. To move Fn, first put it on another key, then remap the old one. Tested only against fake devices.
- **`reset_layer()` overwrites the whole layer with `DEFAULT_KEYMAP`**, captured from one ANSI F75 (the test keyboard). Other variants or firmware may have a different factory keymap; back up the layer first.
- **Some key values are not decoded.** The Fn1 layer holds keyboard functions (types `7` and `8`, such as lighting and connection controls) that `key_name()` shows as hex, for example `0x08030200`. They can be read and written back as raw values.
- **`set_macros()` replaces every macro on the keyboard.** The table is written as a whole, like the driver does; macro k of the list plays from slot k. A table of more than one page is written as an empty page 0 first, then pages 1 and up, then the real page 0, so a write that fails partway leaves the old table or an empty one, never a mix (the extra page write was tested only against fake devices). A table whose header is invalid (for example all `0xFF`) is read as page 0 only, and `macros()` raises `AulaError` for it. What a key does when it points to a slot past the end of the new list was not tested.
- **The macro read commands are not in the driver.** The driver never reads macros; the read commands (wireless `43`, USB `85`) were found by testing on one keyboard.
- **Macro playback was not verified.** The writes, the read-back and the macro keys were checked, but no macro was played, so the playback modes and delays come from the driver only.
- **The F75 knob has no entry in `aula.KEYS`.** It has no light; its keymap position is 344 (value `0x0700001D`), which `get_keymap()` and `set_keymap()` can change as raw bytes.
- **The battery status byte is only partly decoded.** Bit 4 (`0x10`) is set while the USB cable is plugged in, over USB and Bluetooth, and clear without it (`info()["cable"]`). The other bits are not known: bit 0 was set at 100 % without the cable, and once with it. Over USB the level reads `0`.
- **`factory_reset()` was never run.** The bytes come from the driver and were checked against a fake device only; the driver only uses mode `0` and does not say what the reset clears. Expect to lose the whole configuration, and take a backup first.
- **The online/offline notification was not observed.** It comes from the driver; on the dongle only a battery notification was seen (after the first request of a session). Notifications that arrive during another read are queued, not lost. USB has none.
- **Effect codes outside the list stay dark.** The firmware accepts all 34 slots, but the F75 only lights up the ones in `aula.EFFECTS`. `set_light_effect()` refuses the other codes.
- **Some stored values cannot be written back by their setter.** The test keyboard held low latency `2` and an effect color flag `6`; `set_low_latency()` writes only `3`/`1` and `set_effect_multicolor()` only `7`/`0`, like the driver. `restore()` writes any saved block back as it was.
- **Speed uses the driver's 1–4 scale.** Brightness goes from 0 to 9, the range the keyboard's own Fn shortcuts step through (verified over USB: 0 at the minimum, 9 at the maximum); the official driver offers only 1–4. The meaning of the other color flags the shortcuts store (`4`, `6`) is not known.

## Installation

### 1. What you need

- Python 3.10 or later, on macOS (tested), Windows or Linux (untested).
- The AULA F75, connected with a USB **data** cable, the 2.4G dongle, or paired over Bluetooth.

### 2. Get the code

```bash
git clone https://github.com/VoidElle/open-aula-f75-api.git
cd open-aula-f75-api
```

### 3. Create the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

This installs the `open_aula_f75_api` package (the `open-aula-f75-api` project, not on PyPI) and its only dependency, [hidapi](https://pypi.org/project/hidapi/). On Windows, use `py -m venv .venv` and `.venv\Scripts\pip install -e .`, then use `.venv\Scripts\python` wherever this guide says `.venv/bin/python`.

On Linux, give your user access to the keyboard's hidraw nodes, then unplug and replug it:

```bash
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", TAG+="uaccess"
KERNEL=="hidraw*", KERNELS=="*3554:FA07*", TAG+="uaccess"
KERNEL=="hidraw*", KERNELS=="*3554:FA09*", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-aula-f75.rules
sudo udevadm control --reload-rules
```

### 4. Check the connection

```bash
.venv/bin/python examples/info.py
```

```
connection     2.4G
battery        100
battery_status 1
cable          False
mac_mode       False
polling_rate   1000
low_latency    False
light_effect   1
effect name    always on
```

### 5. Take a backup

```bash
.venv/bin/python examples/backup_restore.py backup backup.json
```

Over Bluetooth a backup takes many minutes. The file can be restored over any connection with `backup_restore.py restore backup.json`.

## Usage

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

### API reference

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

Every setter raises `ValueError` for a value outside its list, before anything is written.

The settings block layout is in [docs/protocol.md](docs/protocol.md#settings-block). With `settings()` you can change several fields in one write:

```python
import open_aula_f75_api as aula

with aula.connect() as kb:
    s = kb.settings()
    s.win_lock = True
    s.effects[1].speed = 2
    kb.set_settings(s)
```

## Examples

| Example | What it does |
|---|---|
| [`examples/info.py`](examples/info.py) | Prints connection, battery level and status, macOS mode, polling rate, low latency and current light effect |
| [`examples/settings.py`](examples/settings.py) | Prints every setting, or changes one: `settings.py sleep 600`, `settings.py brightness 1 9` |
| [`examples/effect_colors.py`](examples/effect_colors.py) | Prints the own color of each effect, or sets one: `effect_colors.py 1 255 0 0` |
| [`examples/key_colors.py`](examples/key_colors.py) | Prints the color of every key in the custom effect, or sets one or all and shows it: `key_colors.py ESC 255 0 0`, `key_colors.py fill 0 0 255` |
| [`examples/keymap.py`](examples/keymap.py) | Prints what every key sends on a layer, remaps a key or resets a layer: `keymap.py 1`, `keymap.py 2 CAPS LCTRL+C`, `keymap.py reset 2` |
| [`examples/macros.py`](examples/macros.py) | Prints the macros, writes one that types a text, clears them or assigns one to a key: `macros.py`, `macros.py write hello`, `macros.py clear`, `macros.py assign 2 CAPS 0 circle 3` |
| [`examples/set_light_effect.py`](examples/set_light_effect.py) | Lists the light effects, or sets one: `set_light_effect.py 3` |
| [`examples/mac_mode.py`](examples/mac_mode.py) | Turns the macOS key layout on or off: `mac_mode.py on` |
| [`examples/device.py`](examples/device.py) | Prints the battery level and status, or listens for notifications: `device.py`, `device.py listen 60`. Its factory reset needs an explicit flag |
| [`examples/backup_restore.py`](examples/backup_restore.py) | Saves the settings, color table, per-key colors, keymap layers and macro table to JSON (nothing if any read fails), and writes them back over any connection, printing which parts were written if a write fails. Over Bluetooth each takes many minutes |
| [`examples/cycle_effects.py`](examples/cycle_effects.py) | Shows every light effect for a few seconds, then restores the original settings. Over Bluetooth each step takes minutes |

Run them from the repository root, for example `.venv/bin/python examples/info.py`. They work with or without `pip install -e .`.

### Tests

The tests run without a keyboard, against fake HID devices that answer like the keyboard over USB and wireless ([`tests/fakehid.py`](tests/fakehid.py)). CI runs the same commands on Python 3.10 and 3.13:

```bash
.venv/bin/pip install pytest ruff==0.17.6
.venv/bin/ruff check .
.venv/bin/python -m pytest
```

### Troubleshooting

| Symptom | Fix |
|---|---|
| `AulaError: AULA F75 not found (USB, 2.4G or Bluetooth)` | Check the cable is a data cable and the keyboard is in wired mode, that the switch is on 2.4G with the dongle plugged in, or that it is paired and connected over Bluetooth |
| `AulaError: could not read settings` (also the color table, per-key colors, keymap, macro table) | Over Bluetooth a read gives up after `TIMEOUT` (600 s) without every frame; over 2.4G after 5 s. Retry. Nothing partial is returned or written |
| `AulaError: notifications are only sent over the 2.4G dongle and Bluetooth` | `notification()` has nothing to read over USB |
| `AulaError: factory_reset() erases the keyboard's configuration` / `ValueError: invalid reset mode` | Pass `confirm=True`, and only mode `0`. Take a backup first |
| `AulaError: device UUID ... is not an AULA F75` | The keyboard is another model with the same USB IDs, or (wireless) it did not answer the UUID request (`None`). Nothing was written. If it is an F75 variant you want to try, use `connect(check_model=False)` and take a backup first |
| `AulaError: refusing to write layer 0 without a Fn key` | Layer 0 must keep a Fn key: put `"FN"` on another key first, then remap the old one |
| `AulaError: USB transfer of command 0x.. failed` | hidapi could not reach the keyboard (unplugged, or held by another program). Reconnect the cable and retry. A read that gets no valid reply gives `could not read ...` instead |

## Roadmap

- [ROADMAP.md](ROADMAP.md): what is done and what is planned, feature by feature, toward an API that covers everything the official software can change.

## Protocol

- [docs/protocol.md](docs/protocol.md): HID interfaces, USB and wireless (2.4G, Bluetooth) framing, the command list, the settings block, color table, per-key color, keymap and macro table layouts, the key table, the light effect codes, and the Bluetooth frame-loss behavior.
