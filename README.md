<div align="center">
  <img src="./assets/banner.png" alt="Open AULA F75 API: Python API for lighting and settings, over USB, 2.4G and Bluetooth" width="100%">
  <br><br>
  <a href="#compatibility-"><img src="https://img.shields.io/badge/macOS-tested-000000?style=flat-square&logo=apple&logoColor=white" alt="macOS"></a>
  <a href="#compatibility-"><img src="https://img.shields.io/badge/Windows%20%7C%20Linux-untested-lightgrey?style=flat-square" alt="Windows and Linux untested"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python"></a>
  <a href="docs/protocol.md"><img src="https://img.shields.io/badge/link-USB%20%7C%202.4G%20%7C%20Bluetooth%20LE-0082FC?style=flat-square&logo=bluetooth&logoColor=white" alt="USB, 2.4G and Bluetooth LE"></a>
  <a href="docs/protocol.md"><img src="https://img.shields.io/badge/official%20driver-not%20required-2ea44f?style=flat-square" alt="No official driver"></a>
  <br>
  <a href="https://github.com/VoidElle/open-aula-f75-api/stargazers"><img src="https://img.shields.io/github/stars/VoidElle/open-aula-f75-api?style=flat-square" alt="stars"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/VoidElle/open-aula-f75-api?style=flat-square" alt="license"></a>
  <a href="https://github.com/VoidElle/open-aula-f75-api/commits/main"><img src="https://img.shields.io/github/last-commit/VoidElle/open-aula-f75-api?style=flat-square" alt="last commit"></a>
</div>

> **Disclaimer:** this is an unofficial, community-developed project. It is not affiliated with, endorsed by, or supported by AULA or Epomaker. All product names and trademarks are the property of their respective owners. Use at your own risk, especially when writing settings.

Python API library to read and change the settings of the **AULA F75** keyboard over USB, the 2.4G dongle or Bluetooth. It was built for macOS: the official software runs only on Windows, and the web driver only in Chrome or Edge. It sends the same commands as that driver, from which the protocol was reconstructed, and uses [hidapi](https://github.com/libusb/hidapi), so it should also run on Windows and Linux.

> [!WARNING]
> **Take a backup before changing anything.** [`examples/backup_restore.py`](examples/backup_restore.py) saves the settings block, the color table, the per-key colors and the 3 keymap layers and the macro table, and saves nothing if any part cannot be read. Back up and restore over any connection (over Bluetooth it takes many minutes). The high-level methods change only the requested field and verify the result by reading it back, and they write nothing when the value is already set: every write stops the keyboard for about a second.

## What works ✨

- **Info:** connection type, battery level and status byte, whether the USB cable is plugged in, macOS mode, polling rate, low latency, current light effect.
- **Notifications:** the unsolicited frames the 2.4G dongle and Bluetooth send (keyboard online or offline, battery), read one at a time with a timeout.
- **Factory reset:** the driver's reset command, refused unless called with `confirm=True` (never tested on a keyboard).
- **Light effect:** the 14 effects the official driver offers, plus off and custom (`aula.EFFECTS`).
- **macOS mode:** the macOS key layout, on or off.
- **One color:** the whole keyboard in one color, with `set_color()`.
- **Effect colors:** the own color of each effect that has one (`aula.COLOR_EFFECTS`), read and written in the 512-byte color table.
- **Per-key RGB:** the color of each of the 80 keys in the custom effect (`277`), by key name (`aula.KEYS`), or one color for all.
- **Keymap:** what each of the 80 keys sends on the default, Fn1 and Fn2 layers, by name: basic keys, combinations with modifiers (`LCTRL+C`), media keys, mouse buttons, Fn, macro slots and raw values. Remap one key or reset a layer to the factory keymap.
- **Macros:** recorded sequences of key, modifier and mouse button presses with delays, written as one table and read back, and assigned to keys with a playback mode: a number of times, while held, or until any key is pressed.
- **Settings:** polling rate, low latency, Win key lock, sleep timer, and brightness, speed and built-in colors of each effect, with the values the official driver allows. `settings()` returns them all as a typed `Settings` object.
- **Backup and restore:** the settings block, color table, per-key colors, keymap layers and macros, saved as JSON ([`examples/backup_restore.py`](examples/backup_restore.py)).

**Same API on every connection.** Every method works over USB, the 2.4G dongle and Bluetooth, except `notification()`, which raises `AulaError` over USB (USB sends no notifications). Settings, colors, per-key colors, keymap and macro writes are read back in full and compared. Bluetooth is much slower: see [Limitations](#limitations-read-this-first-). `connect()` picks USB first, then the 2.4G dongle, then Bluetooth.

## Compatibility 🧪

**Confirmed working on an AULA F75** (device UUID `3298534883533`), macOS 27.2, Python 3.13:

| Connection | VID:PID | HID name | Whole API verified | Notifications | Full read | Setter (write + read-back) | Backup / restore |
|---|---|---|---|---|---|---|---|
| USB | `0x258A:0x010C` | Gaming Keyboard | Yes | No (USB sends none) | about 20 ms | about 0.15 s | 0.2 s / 1 s |
| 2.4G dongle | `0x3554:0xFA09` | 2.4G Wireless Receiver | Yes | Yes | about 50 ms | about 2 s | 1.7 s / 6.4 s |
| Bluetooth LE | `0x3554:0xFA07` | AULA-F75 5.0 KB | Yes | Yes | 3 s to 5 min | 13–72 s | 11 min / 7 min |

"Whole API verified" means every read and write was run on the keyboard over that connection, each change read back and restored, and the same parity script gave identical results on all three. Not verified anywhere: macro playback and `factory_reset()`. Bluetooth is slow because it loses most frames of long replies, so reads repeat until every frame has arrived (see [Limitations](#limitations-read-this-first-)).

**Windows and Linux: untested.** The library only uses hidapi, which supports both, and the macOS-only call is skipped elsewhere. On Linux, a udev rule is needed to access `/dev/hidraw*` without root (see [Installation](docs/installation.md)). If you try it, please open an issue.

The F75 Max, the ISO versions and other AULA keyboards (F87, F99) appear in the same driver, but some use a different protocol or settings layout. If you try another one, please open an issue with the model, the output of [`examples/info.py`](examples/info.py) and what worked.

## Limitations (read this first) 🚨

- **Every write stops the keyboard for about a second,** lights and key presses, even when nothing changes. Setters that read first skip writes that change nothing.
- **Bluetooth is slow:** same API, but a full read takes seconds to minutes, and a backup about 11 min.
- **Writes are refused unless the device UUID is the F75's** (`connect(check_model=False)` skips the check).
- **Layer 0 always keeps a Fn key:** a keymap write that would remove the last one is refused.
- **`set_macros()` replaces every macro** on the keyboard.
- **Not verified on a keyboard:** macro playback, `factory_reset()` and the online/offline notification.
- **Partly decoded:** the battery status bits, the Fn1 key types `7` and `8`, the knob.

Details, timings and workarounds: [docs/limitations.md](docs/limitations.md).

## Installation 📦

Requirements, setup, the first connection check and the first backup: [docs/installation.md](docs/installation.md).

## Usage 🚀

```python
import open_aula_f75_api as aula

with aula.connect() as kb:          # USB, then 2.4G dongle, then Bluetooth
    print(kb.info())                # {'connection': '2.4G', 'battery': 100, 'battery_status': 1, 'cable': False, ...}
    kb.set_light_effect(aula.Effect.RAINBOW)  # or its code, 3: see aula.EFFECTS
    kb.set_mac_mode(True)
    kb.set_sleep_timer(600)         # seconds, see aula.SLEEP_TIMES
    kb.set_effect_brightness(3, 9)  # rainbow at full brightness (0-9)
    kb.set_color((0, 128, 255))     # the whole keyboard in light blue ("always on" with its own color)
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

Every member of the package is listed in [docs/api.md](docs/api.md).

## Examples 💡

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

### Tests ✅

The tests run without a keyboard, against fake HID devices that answer like the keyboard over USB and wireless ([`tests/fakehid.py`](tests/fakehid.py)). CI runs the same commands on Python 3.10 and 3.13:

```bash
.venv/bin/pip install pytest ruff==0.17.6
.venv/bin/ruff check .
.venv/bin/python -m pytest
```

### Troubleshooting 🔍

Common errors and their fixes: [docs/troubleshooting.md](docs/troubleshooting.md).

## Contributing 🤝

Contributions are welcome.

### How to help

- 🐛 **Report bugs** via [GitHub Issues](https://github.com/VoidElle/open-aula-f75-api/issues), with the connection (USB, 2.4G or Bluetooth), the output of [`examples/info.py`](examples/info.py) and the full error.
- 🧪 **Test other systems and models:** Windows, Linux, the F75 Max, ISO layouts or other AULA keyboards. Open an issue saying what worked and what did not.
- 🔧 **Submit PRs** for fixes and improvements via [GitHub Pull requests](https://github.com/VoidElle/open-aula-f75-api/pulls).
- 📖 **Improve the documentation** in this README and in [`docs/`](docs).

### Development 🛠️

1. Fork and clone the repository, and create the environment (see [Installation](docs/installation.md)).
2. Create a feature branch: `git checkout -b feature/name`.
3. Run the checks before every commit (see [Tests](#tests-)): `.venv/bin/ruff check .` and `.venv/bin/python -m pytest`. New behavior needs a test against the fake devices in [`tests/fakehid.py`](tests/fakehid.py).
4. If you test on a real keyboard, take a backup first with [`examples/backup_restore.py`](examples/backup_restore.py) and restore it after. Never run `factory_reset()` on a keyboard you need.
5. Submit a PR with a clear description, saying which connections you tested on a keyboard, if any.

## Documentation 📖

- [docs/installation.md](docs/installation.md): requirements, setup, connection check and first backup.
- [docs/api.md](docs/api.md): every member of the package, with its arguments and errors.
- [docs/limitations.md](docs/limitations.md): what is slow, refused, untested or not decoded, with timings.
- [docs/troubleshooting.md](docs/troubleshooting.md): error messages and fixes.
- [docs/protocol.md](docs/protocol.md): HID interfaces, USB and wireless (2.4G, Bluetooth) framing, the command list, the settings block, color table, per-key color, keymap and macro table layouts, the key table, the light effect codes, and the Bluetooth frame-loss behavior.

## License 📄

Released under the [MIT License](LICENSE): you may use, copy, modify and distribute this library, also in commercial or closed-source projects, as long as you keep the copyright and license notice. It comes without any warranty: writing to the keyboard is at your own risk.
