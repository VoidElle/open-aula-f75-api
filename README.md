<div align="center">
  <img src="./assets/banner.png" alt="Open AULA F75 API: Python API for lighting and settings, over USB and Bluetooth" width="100%">
  <br><br>
  <a href="#compatibility"><img src="https://img.shields.io/badge/macOS-tested-000000?style=flat-square&logo=apple&logoColor=white" alt="macOS"></a>
  <a href="#compatibility"><img src="https://img.shields.io/badge/Windows%20%7C%20Linux-untested-lightgrey?style=flat-square" alt="Windows and Linux untested"></a>
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python"></a>
  <a href="docs/protocol.md"><img src="https://img.shields.io/badge/link-USB%20%7C%20Bluetooth%20LE-0082FC?style=flat-square&logo=bluetooth&logoColor=white" alt="USB and Bluetooth LE"></a>
  <a href="#why"><img src="https://img.shields.io/badge/official%20driver-not%20required-2ea44f?style=flat-square" alt="No official driver"></a>
  <br>
  <a href="https://github.com/VoidElle/open-aula-f75-api/stargazers"><img src="https://img.shields.io/github/stars/VoidElle/open-aula-f75-api?style=flat-square" alt="stars"></a>
  <a href="https://github.com/VoidElle/open-aula-f75-api/commits/main"><img src="https://img.shields.io/github/last-commit/VoidElle/open-aula-f75-api?style=flat-square" alt="last commit"></a>
</div>

> **Disclaimer:** this is an unofficial, community-developed project. It is not affiliated with, endorsed by, or supported by AULA or Epomaker. All product names and trademarks are the property of their respective owners. Use at your own risk, especially when writing settings.

Python API library to read and change the settings of the **AULA F75** keyboard over USB or Bluetooth, with a small command-line tool on top. It was built for macOS, where no official software exists, and it uses [hidapi](https://github.com/libusb/hidapi), so it should also run on Windows and Linux.

> [!WARNING]
> **Take a backup before changing anything.** Every write replaces the keyboard's whole settings block. The CLI reads the current block, changes only the requested field and verifies the result by reading it back. Keep a copy anyway: `aula.py backup`.

## Why

The official AULA software only runs on Windows, and its manual says it needs a wired connection. AULA also has a browser-based driver, but it only works in Chrome or Edge and was not tested on macOS. On a Mac you would need a Windows PC or VM just to change the lighting.

The keyboard exposes a vendor HID interface on both USB and Bluetooth. The protocol was reconstructed from the official web driver, so this library sends the same commands the vendor software sends.

## What works

- **Info:** connection type, battery level, macOS mode, polling level, current light effect.
- **Light effect:** the 14 effects the official driver offers, plus off and custom. `aula.py light list` shows them.
- **macOS mode:** the macOS key layout, on or off.
- **Backup and restore:** the full 128-byte settings block, saved as JSON.

Every write is verified by reading the settings back. `connect()` uses USB when the cable is connected and falls back to Bluetooth otherwise.

## Compatibility

**Confirmed working on an AULA F75** (device UUID `3298534883533`), macOS 27.2, Python 3.13:

| Connection | VID:PID | Name | Status |
|---|---|---|---|
| USB | `0x258A:0x010C` | Gaming Keyboard | Reads and writes OK, about 20 ms per transfer |
| Bluetooth LE | `0x3554:0xFA07` | AULA-F75 5.0 KB | Reads and writes OK, full reads slow (see [Limitations](#limitations-read-this-first)) |
| 2.4G dongle | `0x3554:0xFA09` | — | Untested; same protocol as Bluetooth according to the driver |

**Windows and Linux: untested.** The tool only uses hidapi, which supports both, and the macOS-only call is skipped elsewhere. On Linux, a udev rule is needed to access `/dev/hidraw*` without root (see [Installation](#installation)). If you try it, please open an issue.

The F75 Max, the ISO versions and other AULA keyboards (F87, F99) appear in the same driver, but some use a different protocol or settings layout. If you try another one, please open an issue with the model, the output of `aula.py info` and what worked.

## Limitations (read this first)

- **Bluetooth reads are slow.** The keyboard sends long replies faster than it can push them over BLE, so most frames are lost. Reading the whole settings block means repeating the request until every frame arrives: under a minute to more than two minutes, and sometimes it gives up. Writes are not affected. Use USB to change settings when you can. See [docs/protocol.md](docs/protocol.md#frame-loss-on-long-replies).
- **Restore a backup over the connection it was made on.** One byte of the settings block differs between USB and Bluetooth reads.
- **Not implemented yet:** effect color, brightness and speed, per-key RGB (custom effect `277`), keymap and macros. The commands are documented in [docs/protocol.md](docs/protocol.md).
- **Effect codes outside the list stay dark.** The firmware accepts all 34 slots, but the F75 only lights up the ones in `aula.py light list`. The tool refuses the other codes.

## Installation

### 1. What you need

- Python 3.10 or later, on macOS (tested), Windows or Linux (untested).
- The AULA F75, connected with a USB **data** cable (recommended) or paired over Bluetooth.

### 2. Get the code

```bash
git clone https://github.com/VoidElle/open-aula-f75-api.git
cd open-aula-f75-api
```

### 3. Create the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt`, then run the tool with `.venv\Scripts\python aula.py …` wherever this guide says `.venv/bin/python aula.py …`.

On Linux, give your user access to the keyboard's hidraw nodes, then unplug and replug it:

```bash
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", TAG+="uaccess"
KERNEL=="hidraw*", KERNELS=="*3554:FA07*", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-aula-f75.rules
sudo udevadm control --reload-rules
```

### 4. Check the connection

```bash
.venv/bin/python aula.py info
```

```
connection: USB  battery: 100%
mac mode: off  polling: 3  light mode: 1 (always on)
```

### 5. Take a backup

```bash
.venv/bin/python aula.py backup backup_usb.json
```

## Python API

```python
import aula

dev = aula.connect()                 # Usb or Ble, USB preferred
try:
    print(dev.name, dev.battery())   # "USB", 100
    data = dev.get_basic()           # 128-byte settings block (slow over Bluetooth)
    data[9:11] = [0, 3]              # light effect 3, see aula.EFFECTS
    assert aula.valid(data)
    ok = dev.set_basic(data)         # True once the read-back matches
finally:
    dev.h.close()
```

| Member | Description |
|---|---|
| `connect()` | Opens the keyboard over USB, or Bluetooth if no cable is connected; exits if neither is found |
| `dev.name` | `"USB"` or `"Bluetooth"` |
| `dev.battery()` | Battery level in % |
| `dev.head()` | First 14 bytes of the settings block (mac mode, polling, light effect); fast on both connections |
| `dev.get_basic()` | Full 128-byte settings block, or `None` if it could not be read |
| `dev.set_basic(data)` | Writes the block and returns `True` if the read-back matches |
| `EFFECTS` | Light effect codes supported by the F75, with names |
| `valid(data)` | Checks length and end marker before a write |

The settings block layout is in [docs/protocol.md](docs/protocol.md#settings-block).

## CLI usage

```bash
.venv/bin/python aula.py info              # connection, battery, mac mode, polling, light mode
.venv/bin/python aula.py backup [file]     # save settings (default backup_config.json)
.venv/bin/python aula.py restore [file]    # write a saved settings block back
.venv/bin/python aula.py light list        # list lighting effects
.venv/bin/python aula.py light <code>      # set lighting effect
.venv/bin/python aula.py mac on|off        # macOS key layout
```

### Troubleshooting

| Symptom | Fix |
|---|---|
| `AULA F75 not found (USB or Bluetooth)` | Check the cable is a data cable and the keyboard is in wired mode, or that it is paired and connected over Bluetooth |
| `could not read settings` over Bluetooth | Frames were lost; run the command again, or connect the USB cable |
| The keyboard goes dark after `light` | The code is not supported on the F75; pick one from `aula.py light list` |

## Protocol

- [docs/protocol.md](docs/protocol.md): HID interfaces, USB and Bluetooth framing, the command list, the settings block layout, the light effect codes, and the Bluetooth frame-loss behavior.
