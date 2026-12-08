"""Open AULA F75 API: read and change AULA F75 settings over USB, 2.4G or Bluetooth
(protocol taken from the official AULA web driver).

Usage: import open_aula_f75_api as aula; with aula.connect() as kb: print(kb.info())

USB  (0x258A:0x010C, "kb_by_v2_wired"):    feature report 6, 519-byte payload = 7-byte header + data. A read reply
     echoes the header, then only the bytes asked for; a write gets no echo.
2.4G (0x3554:0xFA09, "kb_by_v2_wireless"): same framing as BLE below, without frame loss.
BLE  (0x3554:0xFA07, "kb_by_v2_wireless"): report 0x13, 19 bytes = [cmd, total, index, len, 14 data, checksum],
     checksum = (0x13 + sum(bytes[0:18])) % 256. The firmware drops most frames of long replies over BLE, so a
     read re-asks and merges replies until it holds every frame: the API is the same as over 2.4G, only slower.
     The keyboard and dongle also send unsolicited 0x0A frames (data byte 0 = type: 2 online/offline, 5 battery);
     reads queue them for notification().

Settings block (128 bytes, same layout on both): [0]=mac_mode [1]=polling [3]=low_latency(3/1)
[9:11]=light_mode [14]=connection (0 USB, 1 2.4G, 2 BLE) [15]=win_lock [24]=sleep_level
[58+2k]=bright,speed of light mode k+1 (34 modes),
[126:128]=0x5A 0xA5.

Color table (512 bytes): 7 RGB presets (red, green, blue, yellow, magenta, cyan, white) per effect, effect k at
[21k:21k+21]; the first preset is the effect's own color. Wireless reads return only the first 490 bytes,
USB reads all 512 (at offset 7 of the reply, like every USB read).

Per-key colors of the custom effect (378 bytes): three 126-byte planes R, G, B; the key with light position p
has its color at [p-8], [126+p-8], [252+p-8].

Keymap (3 layers: 0 default, 1 Fn1, 2 Fn2): 4 bytes per key, big endian, the key with keymap position p at [p-8].
Reads return 504 bytes; writes send 512, ending with 0x5A 0xA5. Wireless writes carry the layer in the high nibble
of each frame's length byte. A layer 0 write must keep a Fn key (type 0x0D), or layers 1 and 2 become unreachable.

Macro table: a header of [offset, length] per macro (16-bit little endian, offsets from the table start), then each
macro as [name length, UTF-8 name, 4 bytes per event]; macro k of the table is slot k. Written in 512-byte pages
(wireless cmd 0x03 with the page in the high nibble of the length byte; USB cmd 0x05, the page in header byte 4);
read with wireless cmd 0x43 (page in the length byte's high nibble) or USB cmd 0x85 (page in header byte 4).

Device UUID (6 bytes, big endian): wireless cmd 0x05 (one frame, data bytes 0-5), USB cmd 0x82 (offset 7 of the reply).
Before the first write of a session the library reads it and refuses to write unless it is F75_UUID.
"""
import ctypes
import sys

import hid

from .core.constants import (
    BRIGHTNESS_LEVELS,
    COLOR_EFFECTS,
    COLOR_TABLE_TAIL,
    EFFECTS,
    F75_UUID,
    KEYMAP_TAIL,
    LAYERS,
    LEVELS,
    MACRO_MAX_EVENTS,
    MACRO_MODES,
    MACRO_PAGES,
    POLLING_RATES,
    SLEEP_TIMES,
)
from .core.enums import Effect
from .errors import AulaError
from .core.keys import DEFAULT_KEYMAP, KEYCODES, KEYS, MODIFIERS, key_name, key_value, macro_key
from .core.macros import decode_macros, encode_macros
from .core.models import EffectSettings, Macro, MacroEvent, Rgb, Settings, valid
from .connections.usb import Usb
from .connections.wireless import Ble, Dongle

# private names, re-exported so code and tests written against the single-file module keep working
from .core._helpers import _bytes, _color_offset, _effect_offset, _keymap_bytes, _keymap_data, _rgb, _set_key  # noqa: F401
from .connections.device import _D, _Device  # noqa: F401
from .errors import _check  # noqa: F401
from .core.keys import _MEDIA, _USAGES  # noqa: F401
from .core.macros import _MACRO_KINDS, _macro_complete, _macro_entries, _macro_event, _macro_pages, _macro_writes  # noqa: F401

__all__ = [
    "AulaError",
    "BRIGHTNESS_LEVELS",
    "Ble",
    "COLOR_EFFECTS",
    "COLOR_TABLE_TAIL",
    "DEFAULT_KEYMAP",
    "Dongle",
    "EFFECTS",
    "Effect",
    "EffectSettings",
    "F75_UUID",
    "KEYCODES",
    "KEYMAP_TAIL",
    "KEYS",
    "LAYERS",
    "LEVELS",
    "MACRO_MAX_EVENTS",
    "MACRO_MODES",
    "MACRO_PAGES",
    "MODIFIERS",
    "Macro",
    "MacroEvent",
    "POLLING_RATES",
    "Rgb",
    "SLEEP_TIMES",
    "Settings",
    "Usb",
    "connect",
    "decode_macros",
    "encode_macros",
    "key_name",
    "key_value",
    "macro_key",
    "valid",
]

# hidapi seizes devices by default on macOS; the keyboard is in use by the system, so open shared.
if sys.platform == "darwin":
    ctypes.CDLL(hid.__file__).hid_darwin_set_open_exclusive(0)


def _open(vid: int, pid: int, usage_page: int) -> hid.device | None:
    for d in hid.enumerate(vid, pid):
        if d["usage_page"] == usage_page:
            h = hid.device()
            try:
                h.open_path(d["path"])
            except OSError as e:
                hint = " (on macOS, allow this Python in Input Monitoring)" if sys.platform == "darwin" else ""
                raise AulaError(f"found the keyboard but could not open it: {e}{hint}") from e
            return h
    return None


def connect(check_model: bool = True) -> "Usb | Dongle | Ble":
    """Open the keyboard over USB, then the 2.4G dongle, then Bluetooth. Before the first write, the device UUID is
    checked against F75_UUID; check_model=False skips that check (for other F75 variants, at your own risk)."""
    failure = None
    for cls in (Usb, Dongle, Ble):
        try:
            h = _open(cls.VID, cls.PID, cls.USAGE_PAGE)
        except AulaError as e:
            failure = failure or e  # keep trying the other connections
            continue
        if not h:
            continue
        kb = cls(h, check_model)
        # the dongle stays plugged in when the keyboard is off or on another connection
        if cls is Dongle and kb.uuid(1) is None:
            kb.close()
            continue
        return kb
    raise failure or AulaError("AULA F75 not found (USB, 2.4G or Bluetooth)")
