# Roadmap

Goal: a complete Python API for every feature of the AULA F75 that the official software can change, on every connection the keyboard supports.

The feature list comes from the official AULA web driver (see [docs/protocol.md](docs/protocol.md)). Each item is checked once it works and was verified on a real keyboard.

**Connections:** USB and 2.4G can read and write everything. Bluetooth loses most frames of long replies, so over Bluetooth only the first 14 bytes of the settings block can be read. Writes work there. The *BLE* column says what each feature can do over Bluetooth.

## Done

- [x] Connect over USB, 2.4G dongle and Bluetooth, preferring them in this order
- [x] Device UUID and battery level
- [x] Settings block: read, write, verify, backup and restore across connections
- [x] Light effect (14 effects, off, custom)
- [x] macOS mode
- [x] Partial writes of the first 14 bytes, so the settings above work over Bluetooth without a full read
- [x] Examples for every public method

## 1. Settings block

Every field of the 128-byte block, with a named method and validated values. The block is already read and written; what is missing is the typed API.

| Feature | Offset | Values (from the driver) | BLE | Status |
|---|---|---|---|---|
| Polling rate | 1 | `1` 250 Hz, `2` 500 Hz, `3` 1000 Hz | Read and write | [ ] |
| Low latency | 3 | `3` on, `1` off | Read and write | [ ] |
| Win key lock | 15 | `1` locked | Write only | [ ] |
| Sleep timer | 24 | `1` 30 s, `2` 1 min, `3` 90 s, `4` 2 min, `6` 3 min, `10` 5 min, `20` 10 min, `30` 15 min, `40` 20 min, `60` 30 min, `120` 60 min, `0` never | Write only | [ ] |
| Effect brightness | 58 + 2k | 1–4 per effect | Write only | [ ] |
| Effect speed | 59 + 2k | 1–4 per effect (high nibble), color flag (low nibble) | Write only | [ ] |
| Settings as a typed model | — | dataclass with the fields above, parsed from and written back to the block | Partial | [ ] |

*Write only* over Bluetooth needs research: a one-frame transfer updates bytes 0–13, and it is not known yet whether a transfer can target a later frame (for example bytes 14–27) on its own. If it can, these fields can be changed over Bluetooth without a full read.

## 2. Effect colors

The color of each effect that supports one (effects 1, 2, 4, 5, 7, 8, 10, 11, 12, 13), stored in a separate 512-byte color table.

- [ ] Read the color table (USB `8A`, wireless `49`, 35 frames)
- [ ] Write the color table (USB `0A`, wireless cmd `09`)
- [ ] `get_effect_color(effect)` / `set_effect_color(effect, rgb)`
- [ ] Single color vs. built-in multicolor (the low nibble of the speed byte)

BLE: write only (the full table cannot be read back).

## 3. Per-key RGB

Colors of the custom effect (`277`): one RGB value per key, stored as three 126-byte planes (R, G, B) indexed by the key's light position.

- [ ] Read the per-key colors (wireless `42`, 27 frames; USB header to extract from the driver)
- [ ] Write the per-key colors (wireless cmd `02`)
- [ ] F75 key table: name, keymap position and light position of the 80 keys, from the driver's layout
- [ ] `set_key_color("ESC", rgb)`, `set_key_colors({...})`, `fill(rgb)`

BLE: write only.

## 4. Keymap

Remapping on three layers (default, Fn1, Fn2), 4 bytes per key position.

- [ ] Read a layer (wireless `41` with the layer in the high nibble, 36 frames; USB header to extract)
- [ ] Write a layer (wireless cmd `01`, layer as flag)
- [ ] Key value encoding: basic keys (HID usage), combinations, mouse buttons, media/data keys, macro slots
- [ ] `remap(layer, key, value)`, `reset_layer(layer)`
- [ ] Key names, so callers don't deal with raw codes

BLE: write only.

## 5. Macros

Recorded sequences assigned to keys.

- [ ] Macro encoding: name, key down/up events with delays (4 bytes per event)
- [ ] Write the macro table (cmd `03`, 512-byte pages)
- [ ] Playback modes: once, while held, repeat N times
- [ ] Assign a macro to a key (keymap value type `3`)

The driver never reads macros back from the keyboard, so reading them may not be possible on any connection.

## 6. Device

- [ ] Factory reset (cmd `06`, with its reset modes), behind an explicit confirmation argument
- [ ] Connection notifications (wireless cmd `0A`): keyboard online/offline on the 2.4G dongle
- [ ] Battery charging status (second byte of the battery reply)

## 7. Package and quality

- [ ] Package layout (`open_aula_f75_api/`) and release on PyPI, like the other `open-*-api` libraries
- [ ] Typed public API (dataclasses, enums for effects, polling, sleep)
- [ ] Tests against a fake HID device that replays recorded frames, so CI runs without a keyboard
- [ ] GitHub Actions: lint and tests
- [ ] Optional async API

## 8. Compatibility

- [ ] Windows: USB, 2.4G and Bluetooth
- [ ] Linux: USB, 2.4G and Bluetooth (udev rules verified)
- [ ] Other F75 variants that use the same protocol (F75 Max, ISO layouts): to be confirmed by users
