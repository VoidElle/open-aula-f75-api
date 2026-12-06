# open-aula-f75

Command-line configuration tool for the **AULA F75** keyboard on macOS, where the official
driver (Windows only) is not available.

The protocol was reconstructed from the official AULA web driver. Over USB, a full read or write takes about 20 ms.
Over Bluetooth it works too, but the firmware drops most frames of long replies, so full reads
are slow (up to ~2 min).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Usage

```bash
.venv/bin/python aula.py info              # connection, battery, mac mode, polling, light mode
.venv/bin/python aula.py backup [file]     # save settings (default backup_config.json)
.venv/bin/python aula.py restore [file]
.venv/bin/python aula.py light list        # lighting effects
.venv/bin/python aula.py light <code>
.venv/bin/python aula.py mac on|off        # macOS key layout
```

The tool uses USB when the cable is connected and falls back to Bluetooth otherwise.
Every write is verified by reading the settings back.

Take a backup before changing anything. Restore a backup over the same connection it was made on:
one byte of the settings block differs between USB and Bluetooth.

## Protocol

| | USB (`0x258A:0x010C`) | Bluetooth (`0x3554:0xFA07`) |
|---|---|---|
| Interface | usage page `0xFF00` | usage page `0xFF02` |
| Transport | feature report `6`, 519 bytes | output/input report `0x13`, 19 bytes |
| Framing | 7-byte header + data | `[cmd, total, index, len, 14 data, checksum]` |
| Read settings | `84 00 00 01 00 80` | `44 01 00 10` |
| Write settings | `04 00 00 01 00 80` + 128 bytes | cmd `04`, 14-byte chunks, each echoed as ack |

The Bluetooth checksum is `(0x13 + sum(bytes[0:18])) % 256`. Both connections use the same 128-byte settings block. See the docstring in `aula.py`.

## Not implemented yet

- Effect color, brightness, speed
- Per-key RGB (custom mode `277`)
- Keymap and macros

Unofficial project, not affiliated with AULA or Epomaker. Use at your own risk.
