# Roadmap

Goal: a complete Python API for every feature of the AULA F75 that the official software can change, on every connection the keyboard supports.

The feature list comes from the official AULA web driver (see [docs/protocol.md](docs/protocol.md)). Each item is checked once it works and was verified on a real keyboard over at least one connection; the parts not verified yet are listed as open items under [Verification](#verification).

**Connections:** 2.4G can read and write everything the library supports. USB reads and writes the settings, color table, per-key colors and keymap (verified on the keyboard), and writes macros without a read-back. Bluetooth loses most frames of long replies, so over Bluetooth a full settings read is not practical; single 14-byte frames can be read (some only after many requests) and written. The *BLE* notes say what each feature can do over Bluetooth.

## Done

- [x] Connect over USB, 2.4G dongle and Bluetooth, preferring them in this order
- [x] Battery level
- [x] Settings block: read, write, verify, backup and restore across connections
- [x] Light effect (14 effects, off, custom)
- [x] macOS mode
- [x] Partial writes of the first 14 bytes, so the settings above work over Bluetooth without a full read
- [x] Examples for every feature
- [x] Settings block, every field with a named, validated method (verified over 2.4G; over Bluetooth, where they use single-frame writes, polling rate, effect brightness and Win lock were verified on the keyboard and the others use the same path):

  | Feature | Offset | Values (from the driver) | Method | BLE |
  |---|---|---|---|---|
  | Polling rate | 1 | `1` 250 Hz, `2` 500 Hz, `3` 1000 Hz | `set_polling_rate(hz)` | Read and write |
  | Low latency | 3 | `3` on, `1` off | `set_low_latency(on)` | Read and write |
  | Win key lock | 15 | `1` locked | `set_win_lock(on)` | Write (frame 1 read can take a minute) |
  | Sleep timer | 24 | `1` 30 s, `2` 1 min, `3` 90 s, `4` 2 min, `6` 3 min, `10` 5 min, `20` 10 min, `30` 15 min, `40` 20 min, `60` 30 min, `120` 60 min, `0` never | `set_sleep_timer(seconds)` | Write (frame 1) |
  | Effect brightness | 58 + 2k | 1–4 per effect | `set_effect_brightness(effect, level)` | Write |
  | Effect speed | 59 + 2k | 1–4 per effect (high nibble), color flag (low nibble: `7` built-in colors, `0` own color) | `set_effect_speed(effect, level)`, `set_effect_multicolor(effect, on)` | Write |
  | Typed model | — | `Settings` dataclass, parsed from and written back to the block | `settings()`, `set_settings(s)` | No (needs a full read) |

  Finding: a write transfer can target a later frame on its own. Frame k sent alone as the last frame of a (k+1)-frame transfer (`04 (k+1) k 0E` + 14 bytes) updates only bytes 14k–14k+13, but only while the last transfer the keyboard received was a settings write (see the effect colors finding below). Over Bluetooth each setter reads and writes only the frame that holds its field (verified on the keyboard for frames 0, 1 and 4, with full reads before and after); frames 1–3 and 6 arrive rarely, so some may take a minute. It refuses after any non-settings write of the same session and checks the end marker of the stored block afterwards; a non-settings write left by an earlier session cannot be detected beforehand. Over 2.4G the setters now write the whole block.
- [x] Effect colors (verified over 2.4G and USB):

  | Feature | Command | Method | BLE |
  |---|---|---|---|
  | Read the color table | USB `8A 00 00 01 00 80 02`, wireless `49 01 00 10` (35 frames, bytes 0–489) | `get_color_table()` | No |
  | Write the color table | USB `0A 00 00 01 00 00 02` + 512 bytes, wireless cmd `09`, 512 bytes (37 frames) | `set_color_table(data)` | Write only |
  | Own color of effects 1, 2, 4, 5, 7, 8, 10, 11, 12, 13 | table offset 21k | `get_effect_color(effect)`, `set_effect_color(effect, rgb)` | No (needs a full read) |
  | Own color vs. built-in colors | low nibble of the speed byte: `0` own color, `7` built-in | `set_effect_multicolor(effect, on)` | Write |

  Findings: the table holds 7 RGB presets per effect (red, green, blue, yellow, magenta, cyan, white), effect k at bytes 21k–21k+20. The driver's own color is the first preset, and it writes flag `0` to show it. The keyboard's own shortcuts stored flags `4` and `6`, so flags 0–6 probably pick one of the 7 presets (not checked visually). A one-frame cmd `09` write does **not** keep the other bytes: the keyboard stored a table made of the settings block, zeros and the frame sent, so color writes always send the whole table. After a color table write, a one-frame settings write stored a stale settings block (the same one each time) instead of patching the current one. A settings read in between did not help; a full settings write did. So the 2.4G setters now write whole blocks, and over Bluetooth the setters should not follow a color table write until a full settings write (`restore()`).
- [x] Per-key RGB (verified over 2.4G and USB):

  | Feature | Command | Method | BLE |
  |---|---|---|---|
  | Read the per-key colors | USB `86 00 00 01 00 80 01`, wireless `42 01 00 00` (27 frames, 378 bytes) | `get_key_planes()`, `get_key_colors()` | No |
  | Write the per-key colors | USB `06 00 00 01 00 80 01` + 378 bytes, wireless cmd `02`, 512 bytes (37 frames) | `set_key_planes(data)`, `set_key_color(name, rgb)`, `set_key_colors({...})` | Write only (`set_key_planes`) |
  | One color for every key | same write, no read | `fill(rgb)` | Write |
  | F75 key table: name, keymap position, light position of the 80 keys | from the driver's `AULA_F75` layout | `KEYS` | — |

  Findings: the colors are three 126-byte planes R, G, B; the key with light position p sits at p − 8 in each. For every key, keymap position = 4 × light position − 24. The driver's layout has two wrong entries (`0` and `' "`), corrected from the keyboard's own keymap. A one-frame cmd `02` write keeps the other bytes only when the last write was also a per-key write: after a settings or color table write, the keyboard stored that data around the frame. So the firmware keeps the last write transfer in one buffer and patches one-frame writes into it, which also explains the stale settings block: a one-frame settings write right after a per-key write changed 12 bytes of the settings block, as after a color table write. Full settings writes after a per-key write keep the block intact, so the 2.4G setters are safe; over Bluetooth, write the whole block with `restore()` first. The knob (light position 92, no light) is not in `KEYS`.

- [x] Keymap (verified over 2.4G and USB):

  | Feature | Command | Method | BLE |
  |---|---|---|---|
  | Read a layer | USB `83 <layer> 00 01 00 F8 01`, wireless `41 01 00 (layer<<4)` (36 frames, 504 bytes) | `get_keymap(layer)`, `keymap(layer)` | No |
  | Write a layer | USB `03 <layer> 00 01 00 F8 01` + 512 bytes, wireless cmd `01`, 512 bytes (37 frames), layer in the high nibble of each frame's `len` byte | `set_keymap(layer, data)` | Write only |
  | Key value encoding: basic keys, combinations, mouse buttons, media keys, Fn, macro slots | `[type, modifiers, 0, usage]`, type `0` key, `1` mouse, `2` media, `3` macro, `0D` Fn | `key_name(value)`, `key_value(name)`, `macro_key(slot, mode, count)` | — |
  | Remap one key, reset a layer | read, change 4 bytes, write the whole layer; reset writes the factory table | `remap(layer, key, value)`, `reset_layer(layer)` | `reset_layer` only |
  | Key names | `KEYCODES` (HID usages, modifiers, media, mouse, Fn), combinations as `"LCTRL+C"` | — | — |

  Findings: layers are 0 default, 1 Fn1, 2 Fn2, and the key with keymap position p sits at p − 8. Writes end with `5A A5` at bytes 510–511. The driver has no keymap reset command: it writes its own default table, which for Fn1 differs from the test keyboard's (no PrtSc, ScrLk, Pause, Insert, Home), so `reset_layer()` writes the keymap read from the keyboard (`DEFAULT_KEYMAP`), byte-identical to it on all three layers. Fn2 is empty and unreachable on the factory keymap. Combinations put the key in byte 3 on the keyboard and in byte 2 in the driver's presets; `key_name()` reads both. The Fn1 layer holds keyboard functions of types `7` and `8` (probably lighting and connection controls), not decoded. Keymap writes leave the settings block, color table, per-key colors and the other layers intact, and full settings writes after them work. The knob (position 344, `0x0700001D`) is not in `KEYS`.

- [x] Macros (verified over 2.4G, except playback; the Bluetooth write verified with a slow full read; USB implemented from the driver, not verified):

  | Feature | Command | Method | BLE |
  |---|---|---|---|
  | Macro encoding: name, key, modifier and mouse button down/up events with delays (4 bytes per event) | header of `[offset, length]` per macro, then `[name length, UTF-8 name, events]` | `encode_macros(macros)`, `decode_macros(data)` | — |
  | Write the macro table | wireless cmd `03`, 512-byte pages (37 frames), page in the high nibble of each frame's `len` byte; USB `05 00 00 <pages> <page> <length LE>` + page | `set_macros(macros)`, `set_macro_table(data)` | Write only |
  | Read the macro table | wireless `43 01 00 (page<<4)` (37 frames per page; not used by the driver) | `macros()`, `get_macro_table()` | No |
  | Playback modes | key value `03 mm cc ss`: `1` circle (`cc` times), `4` repeat (while held), `2` button (until any key is pressed) | `macro_key(slot, mode, count)` | — |
  | Assign a macro to a key | keymap value type `3` | `assign_macro(layer, key, slot, mode, count)` | No (needs a keymap read) |

  Findings: the driver never reads macros, but `43` (the read counterpart of `03`, like `41`/`01` for the keymap) returns the stored table page by page, also after other writes, so it is not the last write buffer. The test keyboard had an empty (zeroed) table. Each event is `[kind | up flag | delay bits 16–19, delay bits 8–15, delay bits 0–7, code]`, the delay being the pause after the event in ms; kinds are key (HID usage), modifier (`E0`–`E7`) and mouse button (bit mask). The driver's mode names are misleading: "circle" is "loop times", "repeat" loops until the key is released and "button" until any key is pressed; `macro_key()` now defaults to circle once, like the driver. The driver allows 150 events per macro; wireless writes allow 16 pages (8192 bytes). It writes the whole table after every keymap write when it has macros; the library pads every page to 512 bytes and writes the whole table. Macro writes leave the settings block, color table, per-key colors and keymap layers intact. Not verified: playback (no macro was played: modes and delays come from the driver) and the USB write (no USB read is known, so it cannot be checked).

- [x] Device: factory reset, notifications, battery status (notifications and battery status verified over 2.4G; factory reset never run):

  | Feature | Command | Method | BLE |
  |---|---|---|---|
  | Factory reset, behind `confirm=True` | wireless `06 01 00 <mode>` (answer: one cmd `06` frame); USB `11 <mode> 00 01 00 01 00`, no answer read | `factory_reset(mode=0, confirm=False)` | Same as 2.4G (untested) |
  | Notifications (unsolicited cmd `0A`) | type in data byte 0: `02` keyboard online (`01`) or offline on the dongle; `05` battery level, status | `notification(timeout)` | Same frames expected (none arrived in 15 s of listening) |
  | Battery level and status | wireless `4A 00 00 00` → level, status; USB `87 00 00 01 00 02 00` → bytes 7, 8 | `battery_status()`, `info()["battery_status"]`, `info()["cable"]` | Read (100 %, status `0x10`, later `0x11`, with the cable; `1` without) |

  Findings: the driver's `reset_factory(mode)` defaults to mode `0` and its only caller (the generic Device page) passes nothing, so `0` is the only mode it uses; no other value appears in the driver, and it says nothing about what is reset beyond "restore the device to the factory settings". The F75's own settings page does not use it: its "restore" rewrites the default keymap layer, the colors, the macros and the sleep timer from the computer. Over USB the driver sends `11 <mode> 00 01 00 01 00` and reads no answer (cmd `11`, not `06`). Never executed on the keyboard, in any mode: tested only against a fake HID device in `tests/test_device.py` (refusal without `confirm=True`, exact bytes). The driver handles one notification type, `0A .. .. .. 02 <state>` (data byte 1 = `01` online, else offline), and re-identifies the keyboard when it comes online; it ignores the others. On the dongle a type `05` notification, `0A 01 00 04 05 64 01 00`, arrived once after the first request of a session, carrying the same level and status as the battery reply; nothing else came in 5 minutes of listening (the keyboard was not turned off, so the online/offline frames were not seen). Every reply reader filters frames by cmd, so `0A` frames never confused them; the reads now queue them for `notification()`. The battery status is stored but never decoded or shown by the driver for this keyboard; the test keyboard reported status `1` at 100 % over 2.4G (USB cable not connected to the computer), so the values are left undecoded (charging or full is likely, not verified).

- [x] Package and quality:

  | Item | Where |
  |---|---|
  | Package layout: `import open_aula_f75_api as aula`, `pip install -e .` | `pyproject.toml` (project `open-aula-f75-api`, Python 3.10+, `hidapi>=0.14` the only dependency), `open_aula_f75_api/__init__.py` (the former `aula.py`, one module: splitting it added nothing), `py.typed` |
  | Typed public API | Type hints on every public function and method; `Settings`, `EffectSettings` dataclasses; `Effect` (`IntEnum`) names the effect codes, and ints keep working |
  | Tests without a keyboard | `tests/fakehid.py`: fake 2.4G/Bluetooth and USB keyboards that answer reads from their memory, store writes and check every checksum. `tests/test_protocol.py`: framing and checksum, report id prefix, connection order, settings parse and apply, the bytes each setter changes (USB, 2.4G, and the one-frame Bluetooth writes), restore, color table layout, per-key planes, keymap encode/decode and layer frames, macro encode/decode and paged writes. `tests/test_device.py`: factory reset refusal and bytes, notification queueing, battery status |
  | GitHub Actions | `.github/workflows/ci.yml`: `ruff check .` and `pytest` on Python 3.10 and 3.13, Ubuntu (hidapi installs from its manylinux wheel) |

  Notes: the top-level `aula.py` was removed, not kept as a shim (the repository is private and pre-release); examples, tests and docs import the package. `requirements.txt` was replaced by `pyproject.toml`. Polling rate and sleep timer have no enums: their values are already plain Hz and seconds (`set_polling_rate(1000)`, `set_sleep_timer(300)`), so names would add nothing. `Settings` still reports ints.

## Verification

- [x] USB: reply format (a read echoes the 7-byte header, then only the bytes asked for; writes get no echo), settings, per-key colors, keymap and color table reads match the 2.4G reads byte for byte; settings, per-key, keymap (Fn2) and effect color writes read back and restored; `backup_restore.py` backup and restore
- [x] USB: the color table sits at offset 7 of the read reply and of the write (the driver's USB read is 7 bytes off)
- [ ] USB: macro writes (a macro was written and cleared without error, but no USB read is known, so not read back)
- [x] Bluetooth: info, battery, `restore()`, `set_polling_rate()`, `set_effect_brightness()` (20 one-frame writes, all stored), `set_win_lock()`, `set_key_planes()`, `set_color_table()`, `set_keymap()` (Fn2), `set_macro_table()` and `backup_restore.py restore`, each restored and checked byte for byte with full reads (the 2.4G read commands repeated until every frame arrived: 22 s to 5 min per block, data identical to the 2.4G and USB backups). The guard refused a one-frame setter after a per-key write without sending a write, and `restore()` made setters work again. The end-marker check got frame 9 within its 3 s in 13 of 14 writes; it now waits 10 s
- [ ] Bluetooth: the other setters (low latency, sleep timer, speed, multicolor, mac mode, light effect), `fill()`, `reset_layer()`, notifications (none arrived) and the cross-session case (a non-settings write left by an earlier session)
- [ ] Macro playback: modes and delays (writes and read-back verified over 2.4G, no macro played)
- [ ] Battery status byte: meaning of the bits other than bit 4 (cable plugged in)
- [ ] Fn1 key types `7` and `8`: decode the keyboard functions
- [ ] Knob: name it in `KEYS` or a separate table (position 344, `0x0700001D`)

## Safety

- [ ] Check the device model (UUID `3298534883533` or the HID product) before writes, so a different keyboard with the same IDs is not written
- [ ] Refuse a keymap write that removes the last Fn key from layer 0 (Fn1 and Fn2 would become unreachable)

## Release

- [ ] Release on PyPI: ready, not published. `pyproject.toml` builds the package; there is no release workflow, and the repository has no license file yet, so the license must be chosen before a release.
- Optional async API: not planned for now. Every transfer is a short blocking hidapi call (about 50 ms for a full read over 2.4G), so callers that need async can wrap the methods with `asyncio.to_thread()`.

## Compatibility

- [ ] Windows: USB, 2.4G and Bluetooth
- [ ] Linux: USB, 2.4G and Bluetooth (udev rules verified)
- [ ] Other F75 variants that use the same protocol (F75 Max, ISO layouts): to be confirmed by users
