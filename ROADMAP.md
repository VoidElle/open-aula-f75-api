# Roadmap

Goal: a complete Python API for every feature of the AULA F75 that the official software can change, on every connection the keyboard supports.

The feature list comes from the official AULA web driver (see [docs/protocol.md](docs/protocol.md)). Each item is checked once it works and was verified on a real keyboard over at least one connection; the parts not verified yet are listed as open items under [Verification](#verification).

**Connections:** every method works over USB, 2.4G and Bluetooth, and every write is read back in full. Bluetooth loses most frames of long replies, so every Bluetooth read repeats the request until each frame has arrived: the same API, much slower (see [Verification](#verification) for timings).

## Done

- [x] Connect over USB, 2.4G dongle and Bluetooth, preferring them in this order
- [x] Battery level
- [x] Settings block: read, write, verify, backup and restore across connections
- [x] Light effect (14 effects, off, custom)
- [x] macOS mode
- [x] Full reads over Bluetooth (repeated requests merged until every frame has arrived), so the whole API works there
- [x] Examples for every feature
- [x] Settings block, every field with a named, validated method (verified over 2.4G and Bluetooth; every setter reads, writes and reads back the whole block on every connection):

  | Feature | Offset | Values (from the driver) | Method |
  |---|---|---|---|
  | Polling rate | 1 | `1` 250 Hz, `2` 500 Hz, `3` 1000 Hz | `set_polling_rate(hz)` |
  | Low latency | 3 | `3` on, `1` off | `set_low_latency(on)` |
  | Win key lock | 15 | `1` locked | `set_win_lock(on)` |
  | Sleep timer | 24 | `1` 30 s, `2` 1 min, `3` 90 s, `4` 2 min, `6` 3 min, `10` 5 min, `20` 10 min, `30` 15 min, `40` 20 min, `60` 30 min, `120` 60 min, `0` never | `set_sleep_timer(seconds)` |
  | Effect brightness | 58 + 2k | 0–9 per effect (driver: 1–4; 0–9 seen with the keyboard's Fn shortcuts, verified over USB) | `set_effect_brightness(effect, level)` |
  | Effect speed | 59 + 2k | 1–4 per effect (high nibble), color flag (low nibble: `7` built-in colors, `0` own color) | `set_effect_speed(effect, level)`, `set_effect_multicolor(effect, on)` |
  | Typed model | — | `Settings` dataclass, parsed from and written back to the block | `settings()`, `set_settings(s)` |

  Finding: a write transfer can target a later frame on its own. Frame k sent alone as the last frame of a (k+1)-frame transfer (`04 (k+1) k 0E` + 14 bytes) updates only bytes 14k–14k+13, but only while the last transfer the keyboard received was a settings write (see the effect colors finding below). One-frame writes were verified over Bluetooth for frames 0, 1 and 4, but the library no longer uses them: a non-settings write left in the buffer by an earlier session cannot be detected beforehand, so every setter writes the whole block, on every connection.
- [x] Effect colors (verified over 2.4G and USB):

  | Feature | Command | Method |
  |---|---|---|
  | Read the color table | USB `8A 00 00 01 00 80 02`, wireless `49 01 00 10` (35 frames, bytes 0–489) | `get_color_table()` |
  | Write the color table | USB `0A 00 00 01 00 00 02` + 512 bytes, wireless cmd `09`, 512 bytes (37 frames) | `set_color_table(data)` |
  | Own color of effects 1, 2, 4, 5, 7, 8, 10, 11, 12, 13 | table offset 21k | `get_effect_color(effect)`, `set_effect_color(effect, rgb)` |
  | Own color vs. built-in colors | low nibble of the speed byte: `0` own color, `7` built-in | `set_effect_multicolor(effect, on)` |

  Findings: the table holds 7 RGB presets per effect (red, green, blue, yellow, magenta, cyan, white), effect k at bytes 21k–21k+20. The driver's own color is the first preset, and it writes flag `0` to show it. The keyboard's own shortcuts stored flags `4` and `6`, so flags 0–6 probably pick one of the 7 presets (not checked visually). A one-frame cmd `09` write does **not** keep the other bytes: the keyboard stored a table made of the settings block, zeros and the frame sent, so color writes always send the whole table. After a color table write, a one-frame settings write stored a stale settings block (the same one each time) instead of patching the current one. A settings read in between did not help; a full settings write did. So the setters write whole blocks, on every connection.
- [x] Per-key RGB (verified over 2.4G and USB):

  | Feature | Command | Method |
  |---|---|---|
  | Read the per-key colors | USB `86 00 00 01 00 80 01`, wireless `42 01 00 00` (27 frames, 378 bytes) | `get_key_planes()`, `get_key_colors()` |
  | Write the per-key colors | USB `06 00 00 01 00 80 01` + 378 bytes, wireless cmd `02`, 512 bytes (37 frames) | `set_key_planes(data)`, `set_key_color(name, rgb)`, `set_key_colors({...})` |
  | One color for every key | same write, no read | `fill(rgb)` |
  | F75 key table: name, keymap position, light position of the 80 keys | from the driver's `AULA_F75` layout | `KEYS` |

  Findings: the colors are three 126-byte planes R, G, B; the key with light position p sits at p − 8 in each. For every key, keymap position = 4 × light position − 24. The driver's layout has two wrong entries (`0` and `' "`), corrected from the keyboard's own keymap. A one-frame cmd `02` write keeps the other bytes only when the last write was also a per-key write: after a settings or color table write, the keyboard stored that data around the frame. So the firmware keeps the last write transfer in one buffer and patches one-frame writes into it, which also explains the stale settings block: a one-frame settings write right after a per-key write changed 12 bytes of the settings block, as after a color table write. Full settings writes after a per-key write keep the block intact, so the setters, which write the whole block on every connection, are safe. The knob (light position 92, no light) is not in `KEYS`.

- [x] Keymap (verified over 2.4G and USB):

  | Feature | Command | Method |
  |---|---|---|
  | Read a layer | USB `83 <layer> 00 01 00 F8 01`, wireless `41 01 00 (layer<<4)` (36 frames, 504 bytes) | `get_keymap(layer)`, `keymap(layer)` |
  | Write a layer | USB `03 <layer> 00 01 00 F8 01` + 512 bytes (the header declares 504, `F8 01`; the report carries 512 ending with `5A A5`, verified), wireless cmd `01`, 512 bytes (37 frames), layer in the high nibble of each frame's `len` byte | `set_keymap(layer, data)` |
  | Key value encoding: basic keys, combinations, mouse buttons, media keys, Fn, macro slots | `[type, modifiers, 0, usage]`, type `0` key, `1` mouse, `2` media, `3` macro, `0D` Fn | `key_name(value)`, `key_value(name)`, `macro_key(slot, mode, count)` |
  | Remap one key, reset a layer | read, change 4 bytes, write the whole layer; reset writes the factory table | `remap(layer, key, value)`, `reset_layer(layer)` |
  | Key names | `KEYCODES` (HID usages, modifiers, media, mouse, Fn), combinations as `"LCTRL+C"` | — |

  Findings: layers are 0 default, 1 Fn1, 2 Fn2, and the key with keymap position p sits at p − 8. Writes end with `5A A5` at bytes 510–511. The driver has no keymap reset command: it writes its own default table, which for Fn1 differs from the test keyboard's (no PrtSc, ScrLk, Pause, Insert, Home), so `reset_layer()` writes the keymap read from the keyboard (`DEFAULT_KEYMAP`), byte-identical to it on all three layers. Fn2 is empty and unreachable on the factory keymap. Combinations put the key in byte 3 on the keyboard and in byte 2 in the driver's presets; `key_name()` reads both. The Fn1 layer holds keyboard functions of types `7` and `8` (probably lighting and connection controls), not decoded. Keymap writes leave the settings block, color table, per-key colors and the other layers intact, and full settings writes after them work. The knob (position 344, `0x0700001D`) is not in `KEYS`.

- [x] Macros (verified over USB, 2.4G and Bluetooth, except playback):

  | Feature | Command | Method |
  |---|---|---|
  | Macro encoding: name, key, modifier and mouse button down/up events with delays (4 bytes per event) | header of `[offset, length]` per macro, then `[name length, UTF-8 name, events]` | `encode_macros(macros)`, `decode_macros(data)` |
  | Write the macro table | wireless cmd `03`, 512-byte pages (37 frames), page in the high nibble of each frame's `len` byte; USB `05 00 00 <pages> <page> <length LE>` + page | `set_macros(macros)`, `set_macro_table(data)` |
  | Read the macro table | wireless `43 01 00 (page<<4)` (37 frames per page); USB `85 00 00 01 <page> 00 02` (neither used by the driver) | `macros()`, `get_macro_table()` |
  | Playback modes | key value `03 mm cc ss`: `1` circle (`cc` times), `4` repeat (while held), `2` button (until any key is pressed) | `macro_key(slot, mode, count)` |
  | Assign a macro to a key | keymap value type `3` | `assign_macro(layer, key, slot, mode, count)` |

  Findings: the driver never reads macros, but `43` (the read counterpart of `03`, like `41`/`01` for the keymap) returns the stored table page by page, also after other writes, so it is not the last write buffer. The test keyboard had an empty (zeroed) table. Each event is `[kind | up flag | delay bits 16–19, delay bits 8–15, delay bits 0–7, code]`, the delay being the pause after the event in ms; kinds are key (HID usage), modifier (`E0`–`E7`) and mouse button (bit mask). The driver's mode names are misleading: "circle" is "loop times", "repeat" loops until the key is released and "button" until any key is pressed; `macro_key()` now defaults to circle once, like the driver. The driver allows 150 events per macro; wireless writes allow 16 pages (8192 bytes). It writes the whole table after every keymap write when it has macros; the library pads every page to 512 bytes and writes the whole table, a table of several pages as a zeroed page 0, pages 1 and up, then the real page 0, so a failed write never leaves a mixed table. A read stops after page 0 when the header is invalid (for example all `0xFF`), and `decode_macros()` refuses it. Macro writes leave the settings block, color table, per-key colors and keymap layers intact. Over USB, `85` (the read counterpart of `05`, like `83`/`03` for the keymap) returns the stored page named by header byte 4; a one-page and a two-page table read back byte for byte as written, then an empty table. Header byte 1 and the page total in byte 3 are ignored. Pages past the table's end keep older data (the empty test keyboard's page 1 held 144 non-zero bytes before any USB write), so a read stops at the table's end, as over wireless. Not verified: playback (no macro was played: modes and delays come from the driver).

- [x] Device: factory reset, notifications, battery status (notifications and battery status verified over 2.4G; factory reset never run):

  | Feature | Command | Method |
  |---|---|---|
  | Factory reset, behind `confirm=True` | wireless `06 01 00 <mode>` (answer: one cmd `06` frame); USB `11 <mode> 00 01 00 01 00`, no answer read | `factory_reset(mode=0, confirm=False)` |
  | Notifications (unsolicited cmd `0A`) | type in data byte 0: `02` keyboard online (`01`) or offline on the dongle; `05` battery level, status | `notification(timeout)` |
  | Battery level and status | wireless `4A 00 00 00` → level, status; USB `87 00 00 01 00 02 00` → bytes 7, 8 | `battery_status()`, `info()["battery_status"]`, `info()["cable"]` |

  Findings: the driver's `reset_factory(mode)` defaults to mode `0` and its only caller (the generic Device page) passes nothing, so `0` is the only mode it uses; no other value appears in the driver, and it says nothing about what is reset beyond "restore the device to the factory settings". The F75's own settings page does not use it: its "restore" rewrites the default keymap layer, the colors, the macros and the sleep timer from the computer. Over USB the driver sends `11 <mode> 00 01 00 01 00` and reads no answer (cmd `11`, not `06`). Never executed on the keyboard, in any mode: tested only against a fake HID device in `tests/test_device.py` (refusal without `confirm=True`, exact bytes). The driver handles one notification type, `0A .. .. .. 02 <state>` (data byte 1 = `01` online, else offline), and re-identifies the keyboard when it comes online; it ignores the others. On the dongle a type `05` notification, `0A 01 00 04 05 64 01 00`, arrived once after the first request of a session, carrying the same level and status as the battery reply; nothing else came in 5 minutes of listening (the keyboard was not turned off, so the online/offline frames were not seen). Every reply reader filters frames by cmd, so `0A` frames never confused them; the reads now queue them for `notification()`. The battery status is stored but never decoded or shown by the driver for this keyboard; the test keyboard reported status `1` at 100 % over 2.4G (USB cable not connected to the computer), so the values are left undecoded (charging or full is likely, not verified).

- [x] Package and quality:

  | Item | Where |
  |---|---|
  | Package layout: `import open_aula_f75_api as aula`, `pip install -e .` | `pyproject.toml` (project `open-aula-f75-api`, Python 3.10+, `hidapi>=0.14` the only dependency), `open_aula_f75_api/__init__.py` (the former `aula.py`, one module: splitting it added nothing), `py.typed` |
  | Typed public API | Type hints on every public function and method; `Settings`, `EffectSettings` dataclasses; `Effect` (`IntEnum`) names the effect codes, and ints keep working |
  | Tests without a keyboard | `tests/fakehid.py`: fake 2.4G/Bluetooth and USB keyboards that answer reads from their memory, store writes and check every checksum. `tests/test_protocol.py`: framing and checksum, report id prefix, connection order, settings parse and apply, the bytes each setter changes (USB, 2.4G, and Bluetooth with dropped frames), full writes whatever an earlier session left in the write buffer, no partial reads, restore, color table layout, per-key planes, keymap encode/decode and layer frames, macro encode/decode and paged writes. `tests/test_device.py`: factory reset refusal and bytes, notification queueing, battery status |
  | GitHub Actions | `.github/workflows/ci.yml`: `ruff check .` and `pytest` on Python 3.10 and 3.13, Ubuntu (hidapi installs from its manylinux wheel) |

  Notes: the top-level `aula.py` was removed, not kept as a shim (the repository is private and pre-release); examples, tests and docs import the package. `requirements.txt` was replaced by `pyproject.toml`. Polling rate and sleep timer have no enums: their values are already plain Hz and seconds (`set_polling_rate(1000)`, `set_sleep_timer(300)`), so names would add nothing. `Settings` still reports ints.

- [x] Safety (tested only against the fake devices in `tests/fakehid.py`, not on a keyboard):

  | Item | What the library does |
  |---|---|
  | Check the device model before writes, so a different keyboard with the same IDs is not written | `kb.uuid()` reads the device UUID: wireless `05 01 00 00`, data bytes 0–5 of the one reply frame; USB `82 01 00 01 00 06 00`, 6 bytes at offset 7 of the reply; big endian, as the driver decodes both. Before the first write of a session (every low-level `set_*` write, so every setter, and `factory_reset()`), the library reads it once and raises `AulaError`, sending nothing, unless it is `F75_UUID` (`3298534883533`). A wireless keyboard that does not answer is refused too. Reads are not checked. `connect(check_model=False)`, or `Usb`/`Dongle`/`Ble(h, check_model=False)`, skips the check, for other F75 variants such as the driver's `AULA_F75_D` (same USB IDs, UUID `3298534884188`) |
  | Refuse a keymap write that removes the last Fn key from layer 0 (Fn1 and Fn2 would become unreachable) | The shared keymap write path (`set_keymap()`, so `remap()`, `assign_macro()` and `reset_layer()` too) raises `AulaError` before sending anything if none of the 80 keys of `KEYS` on layer 0 has a value of type `0x0D` (`"FN"` = `0x0D000000`, `"FN1"` = `0x0D010000`, or any other value of that type: the driver has no Fn2 key value). Layers 1 and 2 are not checked |

## Verification

- [x] USB: reply format (a read echoes the 7-byte header, then only the bytes asked for; writes get no echo), settings, per-key colors, keymap and color table reads match the 2.4G reads byte for byte; settings, per-key, keymap (Fn2) and effect color writes read back and restored; `backup_restore.py` backup and restore
- [x] USB: the color table sits at offset 7 of the read reply and of the write (the driver's USB read is 7 bytes off)
- [x] USB: macro reads and writes (Dec 2026): `85` reads each page as written (one-page and two-page tables, then empty); `set_macros()` and `macros()` round trip, about 0.14–0.2 s per verified write and 26–52 ms per read
- [x] USB regression after the Bluetooth changes (Dec 2026), each restored after: `info()` 35 ms, `settings()` 20 ms, `set_effect_brightness()`, `set_polling_rate()` (500, then 1000), `set_win_lock()` (on, off), `set_key_color()`, `remap()` on Fn2 and `reset_layer(2)`, about 0.15 s per setter; `backup_restore.py` backup 0.2 s (macros included) and restore 1 s; full reads afterwards matched the backup
- [x] Bluetooth, the whole API through the library (Dec 2026): `info()`, `settings()`, `set_effect_brightness()`, `set_effect_speed()`, `set_effect_multicolor()`, `set_low_latency()`, `set_mac_mode()` (on and off), `set_light_effect()` (changed and back), `set_sleep_timer()` (60 min, then never), `get_effect_color()`/`set_effect_color()`, `get_key_colors()`/`set_key_color()`, `fill()`, `keymap()`/`remap()` and `assign_macro()` on Fn2, `macros()`/`set_macros()`, then `set_color_table()`, `set_key_planes()`, `set_keymap()`, `set_macro_table()` and `restore()` back to the backup, and `backup_restore.py` backup and restore; full reads before and after matched the original backup byte for byte. Timings: full reads 3 s to 5 min, setters 13–72 s, other writes up to about 3 min, `backup_restore.py` backup 11 min and restore 7 min (see the README limitations). Earlier (with one-frame writes, since removed): `set_polling_rate()`, `set_win_lock()` and 20 one-frame `set_effect_brightness()` writes were stored exactly
- [x] 2.4G regression after the Bluetooth changes (Dec 2026), each restored after: `info()`, `settings()`, `battery_status()`, every settings setter (brightness, speed, multicolor, low latency, mac mode, light effect, polling rate, Win lock, sleep timer), `get_effect_color()`/`set_effect_color()`, `get_key_colors()`/`set_key_color()`, `fill()`, `remap()` and `reset_layer()` on Fn2, `macros()`/`set_macros()`/`assign_macro()`, `notification()` (a battery notification arrived), `backup_restore.py` backup 1.7 s and restore 6.4 s; full reads afterwards matched the backup byte for byte. About 2 s per setter, 2–5 s for colors, keymap and macros
- [x] Bluetooth with the current full-block code (Dec 2026), each restored after and checked byte for byte: `set_polling_rate()` (500, then 1000; 29 s and 57 s), `set_win_lock()` (on, off; about 42 s each), `remap()` on Fn2 (206 s) then `reset_layer(2)` (106 s); `notification()` returned a battery notification (level 100, status `0x11`)
- [x] Parity across the three connections (Dec 2026): the same script read every block (settings, color table, per-key colors, keymap layers, macro table, macros, battery, UUID), wrote a two-page macro table (860 bytes, the zeroed page 0, page 1, then the real page 0), read it back, assigned it with `assign_macro()` on Fn2 and restored the backup, on each connection. Every read matched between USB, 2.4G and Bluetooth, except the expected differences (connection name, settings byte 14, battery level 0 over USB, notifications, the unused tail of the color table); every write read back exactly, and the macro table, layer 2 and settings equaled the backup afterwards. `set_macros()` took 0.3 s over USB, 1.9 s over 2.4G and 111 s over Bluetooth. The fake-device tests in `tests/test_parity.py` check the same behavior, errors and signatures on all three. Over Bluetooth the keyboard stopped answering after the run (its last settings read got no reply in 30 min); over USB it answered at once afterwards, with the sleep timer still never
- [ ] Macro playback: modes and delays (writes and read-back verified over USB, 2.4G and Bluetooth, no macro played)
- [ ] Battery status byte: meaning of the bits other than bit 4 (cable plugged in). Bit 0 was set at 100 % without the cable (`0x01`) and with it later in a session (`0x11`, over Bluetooth and 2.4G), but not at first (`0x10`): perhaps "charge complete", not verified (needs a reading below 100 %)
- [ ] Values the keyboard stores that the setters cannot write back: low latency byte `2` (the setter writes `3` or `1`) and color flag `6` (the setter writes `7` or `0`), both seen on the test keyboard; `restore()` writes them back
- [ ] Fn1 key types `7` and `8`: decode the keyboard functions
- [ ] Knob: name it in `KEYS` or a separate table (position 344, `0x0700001D`)
- [x] UUID check over USB, 2.4G and Bluetooth: `uuid()` returned `3298534883533` and a write passed the check (USB reply: header echo, then 6 bytes big endian at offset 7)

## Release

- [ ] Release on PyPI: ready, not published. `pyproject.toml` builds the package; there is no release workflow, and the repository has no license file yet, so the license must be chosen before a release.
- Optional async API: not planned for now. Every transfer is a short blocking hidapi call (about 50 ms for a full read over 2.4G), so callers that need async can wrap the methods with `asyncio.to_thread()`.

## Compatibility

- [ ] Windows: USB, 2.4G and Bluetooth
- [ ] Linux: USB, 2.4G and Bluetooth (udev rules verified)
- [ ] Other F75 variants that use the same protocol (F75 Max, ISO layouts): to be confirmed by users
