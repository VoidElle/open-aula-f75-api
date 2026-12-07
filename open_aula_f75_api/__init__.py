"""Open AULA F75 API: read and change AULA F75 settings over USB, 2.4G or Bluetooth
(protocol taken from the official AULA web driver).

Usage: import open_aula_f75_api as aula; with aula.connect() as kb: print(kb.info())

USB  (0x258A:0x010C, "kb_by_v2_wired"):    feature report 6, 519-byte payload = 7-byte header + data. A read reply
     echoes the header, then only the bytes asked for; a write gets no echo.
2.4G (0x3554:0xFA09, "kb_by_v2_wireless"): same framing as BLE below, without frame loss.
BLE  (0x3554:0xFA07, "kb_by_v2_wireless"): report 0x13, 19 bytes = [cmd, total, index, len, 14 data, checksum],
     checksum = (0x13 + sum(bytes[0:18])) % 256. The firmware drops most frames of long replies over BLE,
     so full reads are not supported over BLE. Frame k of a settings write can be sent alone as the last frame
     of a (k+1)-frame transfer: it updates only bytes 14k..14k+13, so over BLE single fields are changed by
     reading and writing just the frames that hold them. The keyboard keeps the last write transfer of any command
     in one buffer, patches a one-frame write into it and stores the whole buffer, so this works only while the
     last write it received was a settings write: after any other write it stores stale bytes as settings.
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
of each frame's length byte.

Macro table: a header of [offset, length] per macro (16-bit little endian, offsets from the table start), then each
macro as [name length, UTF-8 name, 4 bytes per event]; macro k of the table is slot k. Written in 512-byte pages
(wireless cmd 0x03 with the page in the high nibble of the length byte; USB cmd 0x05); read over wireless with 0x43.
"""
import ctypes
import sys
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import IntEnum
from typing import TypeVar

import hid

# hidapi seizes devices by default on macOS; the keyboard is in use by the system, so open shared.
if sys.platform == "darwin":
    ctypes.CDLL(hid.__file__).hid_darwin_set_open_exclusive(0)


def _open(vid: int, pid: int, usage_page: int) -> hid.device | None:
    for d in hid.enumerate(vid, pid):
        if d["usage_page"] == usage_page:
            h = hid.device()
            h.open_path(d["path"])
            return h
    return None


class AulaError(Exception):
    """Raised when the keyboard is missing or a settings block cannot be read or written."""


# Effects the official driver offers for the F75 (other codes are accepted but stay dark).
EFFECTS = {
    0: "off", 1: "always on", 2: "breathing", 3: "rainbow", 4: "reactive burst", 5: "rain",
    7: "ripple", 8: "starry", 10: "continuous flow", 11: "go with the flow", 12: "shadow",
    13: "sine wave", 15: "windmill", 16: "waterfall", 17: "blooming flowers", 277: "custom (per key)",
}


class Effect(IntEnum):
    """Names for the codes of EFFECTS; any method that takes an effect code also takes these (they are ints)."""

    OFF = 0
    ALWAYS_ON = 1
    BREATHING = 2
    RAINBOW = 3
    REACTIVE_BURST = 4
    RAIN = 5
    RIPPLE = 7
    STARRY = 8
    CONTINUOUS_FLOW = 10
    GO_WITH_THE_FLOW = 11
    SHADOW = 12
    SINE_WAVE = 13
    WINDMILL = 15
    WATERFALL = 16
    BLOOMING_FLOWERS = 17
    CUSTOM = 277


Rgb = tuple[int, int, int]
MacroEvent = tuple[str, str, int]  # (key, "down" or "up", delay in ms)
Macro = tuple[str, list[MacroEvent]]  # (name, events)


POLLING_RATES = {250: 1, 500: 2, 1000: 3}  # Hz -> settings byte 1
# seconds (0 = never) -> settings byte 24, the driver's list
SLEEP_TIMES = {30: 1, 60: 2, 90: 3, 120: 4, 180: 6, 300: 10, 600: 20, 900: 30, 1200: 40, 1800: 60, 3600: 120, 0: 0}
LEVELS = (1, 2, 3, 4)  # effect brightness and speed in the official driver
COLOR_EFFECTS = (1, 2, 4, 5, 7, 8, 10, 11, 12, 13)  # effects with their own color in the driver
# Bytes 490-511 of the color table, which wireless reads do not return: the driver always writes these.
COLOR_TABLE_TAIL = [0] * 16 + [0x5A, 0xA5, 0, 0, 0, 0]

# The 80 keys of the F75, row by row: name -> (keymap position, light position), from the driver's AULA_F75 layout.
# Keymap data offset = position - 8 (4 bytes per key), per-key color offset = light position - 8. The driver's
# layout has "0" at 360 and QUOTE at 328; the keyboard's own keymap has them at 252 and 284 (= 4 * light - 24).
KEYS = {
    "ESC": (8, 8), "F1": (56, 20), "F2": (80, 26), "F3": (104, 32), "F4": (128, 38), "F5": (152, 44),
    "F6": (176, 50), "F7": (200, 56), "F8": (224, 62), "F9": (248, 68), "F10": (272, 74), "F11": (296, 80),
    "F12": (320, 86),
    "GRAVE": (12, 9), "1": (36, 15), "2": (60, 21), "3": (84, 27), "4": (108, 33), "5": (132, 39), "6": (156, 45),
    "7": (180, 51), "8": (204, 57), "9": (228, 63), "0": (252, 69), "MINUS": (276, 75), "EQUAL": (300, 81),
    "BACKSPACE": (324, 87), "DEL": (348, 93),
    "TAB": (16, 10), "Q": (40, 16), "W": (64, 22), "E": (88, 28), "R": (112, 34), "T": (136, 40), "Y": (160, 46),
    "U": (184, 52), "I": (208, 58), "O": (232, 64), "P": (256, 70), "LBRACKET": (280, 76), "RBRACKET": (304, 82),
    "BACKSLASH": (328, 88), "PGUP": (352, 94),
    "CAPS": (20, 11), "A": (44, 17), "S": (68, 23), "D": (92, 29), "F": (116, 35), "G": (140, 41), "H": (164, 47),
    "J": (188, 53), "K": (212, 59), "L": (236, 65), "SEMICOLON": (260, 71), "QUOTE": (284, 77), "ENTER": (332, 89),
    "PGDN": (356, 95),
    "LSHIFT": (24, 12), "Z": (48, 18), "X": (72, 24), "C": (96, 30), "V": (120, 36), "B": (144, 42), "N": (168, 48),
    "M": (192, 54), "COMMA": (216, 60), "PERIOD": (240, 66), "SLASH": (264, 72), "RSHIFT": (288, 78), "UP": (336, 90),
    "END": (360, 96),
    "LCTRL": (28, 13), "LWIN": (52, 19), "LALT": (76, 25), "SPACE": (148, 43), "FN": (220, 61), "RCTRL": (244, 67),
    "LEFT": (316, 85), "DOWN": (340, 91), "RIGHT": (364, 97),
}


# Key values: 4 bytes, big endian, [type, modifiers, 0, usage] for keys and combinations (type 0), from the driver.
MODIFIERS = {"LCTRL": 0x01, "LSHIFT": 0x02, "LALT": 0x04, "LWIN": 0x08, "RCTRL": 0x10, "RSHIFT": 0x20, "RALT": 0x40,
             "RWIN": 0x80}  # bits of byte 1
_USAGES = {  # HID keyboard usages (byte 3)
    **{chr(65 + i): 4 + i for i in range(26)}, **{str(i): 29 + i for i in range(1, 10)}, "0": 0x27,
    "ENTER": 0x28, "ESC": 0x29, "BACKSPACE": 0x2A, "TAB": 0x2B, "SPACE": 0x2C, "MINUS": 0x2D, "EQUAL": 0x2E,
    "LBRACKET": 0x2F, "RBRACKET": 0x30, "BACKSLASH": 0x31, "ISO_HASH": 0x32, "SEMICOLON": 0x33, "QUOTE": 0x34,
    "GRAVE": 0x35, "COMMA": 0x36, "PERIOD": 0x37, "SLASH": 0x38, "CAPS": 0x39,
    **{f"F{i}": 0x39 + i for i in range(1, 13)}, "PRTSC": 0x46, "SCROLLLOCK": 0x47, "PAUSE": 0x48, "INSERT": 0x49,
    "HOME": 0x4A, "PGUP": 0x4B, "DEL": 0x4C, "END": 0x4D, "PGDN": 0x4E, "RIGHT": 0x4F, "LEFT": 0x50, "DOWN": 0x51,
    "UP": 0x52, "NUMLOCK": 0x53, "KP_SLASH": 0x54, "KP_ASTERISK": 0x55, "KP_MINUS": 0x56, "KP_PLUS": 0x57,
    "KP_ENTER": 0x58, **{f"KP_{i}": 0x58 + i for i in range(1, 10)}, "KP_0": 0x62, "KP_PERIOD": 0x63,
    "ISO_BACKSLASH": 0x64, "APP": 0x65,
}
_MEDIA = {  # consumer usages (bytes 2-3, type 2), the driver's list
    "MUTE": 0xE2, "VOL_UP": 0xE9, "VOL_DOWN": 0xEA, "PLAY_PAUSE": 0xCD, "NEXT": 0xB5, "PREV": 0xB6, "STOP": 0xB7,
    "MEDIA": 0x183, "EMAIL": 0x18A, "CALCULATOR": 0x192, "MY_COMPUTER": 0x194, "BROWSER": 0x223, "FAVORITES": 0x22A,
    "BRIGHTNESS_UP": 0x6F, "BRIGHTNESS_DOWN": 0x70,
}
# Key name -> 4-byte value, for remap(). Type 1 = mouse button, 0x0D = Fn ("Fn" and "Fn1" in the driver).
KEYCODES = {
    "NONE": 0, **_USAGES, **{n: m << 16 for n, m in MODIFIERS.items()},
    **{n: 0x02000000 | u for n, u in _MEDIA.items()},
    "MOUSE_LEFT": 0x01010100, "MOUSE_RIGHT": 0x01020100, "MOUSE_MIDDLE": 0x01030100, "MOUSE_BACK": 0x01040100,
    "MOUSE_FORWARD": 0x01050100, "FN": 0x0D000000, "FN1": 0x0D010000,
}
# Macro key (type 3): [3, mode, count, slot], with the driver's mode names: "circle" plays the macro `count` times,
# "repeat" loops it while the key is held, "button" loops it until any key is pressed.
MACRO_MODES = {"circle": 1, "button": 2, "repeat": 4}
MACRO_MAX_EVENTS = 150  # per macro, the driver's limit
MACRO_PAGES = 16  # 512-byte pages; wireless writes carry the page number in 4 bits
# Macro event: [kind | 0x80 if up | delay bits 16-19, delay bits 8-15, delay bits 0-7, code], from the driver.
# Kinds: 0x00 key (HID usage), 0x10 modifier (usage 0xE0-0xE7), 0x20 mouse button (bit mask).
_MACRO_KINDS = {
    0x00: _USAGES, 0x10: {n: 0xE0 + i for i, n in enumerate(MODIFIERS)},
    0x20: {n: 1 << (KEYCODES[n] >> 16 & 0xFF) - 1 for n in KEYCODES if n.startswith("MOUSE_")},
}
LAYERS = (0, 1, 2)  # default, Fn1, Fn2
# Keymap tail: reads return 504 bytes, writes send 512 ending with the 0x5A 0xA5 marker, like the driver.
KEYMAP_TAIL = [0] * 6 + [0x5A, 0xA5]
# Factory keymap captured from one ANSI F75 (the test keyboard); other variants or firmware may differ.
# Layer 0 is KEYS plus the hidden ISO keys and the knob (0x0700001D); layer 1 holds Fn functions (types 7 and 8
# are keyboard functions such as lighting, not decoded); layer 2 is empty.
# The driver's own Fn1 table differs (no PrtSc, ScrLk, Pause, Insert, Home), so reset_layer() uses this one.
DEFAULT_KEYMAP = (
    {**{p: KEYCODES[n] for n, (p, _) in KEYS.items()}, 308: 0x32, 312: 0x64, 344: 0x0700001D},
    {8: 0x07000004, 12: 0x07000008, 16: 0x08020000, 24: 0x08000001, 36: 0x07000005, 40: 0x07000019, 52: 0x07000001,
     56: 0x02000223, 60: 0x07000006, 64: 0x07000018, 80: 0x0200018A, 84: 0x07000007, 88: 0x0700001A, 104: 0x0004002B,
     128: 0x00080008, 140: 0x0700000A, 144: 0x07000011, 152: 0x08030200, 176: 0x08030100, 184: 0x46, 200: 0x020000B6,
     208: 0x47, 220: 0x0D000000, 224: 0x020000CD, 232: 0x48, 248: 0x020000B5, 272: 0x020000E2, 296: 0x020000EA,
     316: 0x08040200, 320: 0x020000E9, 328: 0x08000000, 336: 0x08030100, 340: 0x08030200, 348: 0x49, 360: 0x4A,
     364: 0x08040100},
    {},
)


def key_name(value: int) -> str:
    """Name of a 4-byte key value: "A", "LCTRL+C", "MUTE", "MACRO 0 repeat 1", or hex when not decoded."""
    names = {v: n for n, v in KEYCODES.items()}
    if value in names:
        return names[value]
    kind, mods, hi, usage = value.to_bytes(4, "big")
    # the driver's own combinations put the key in byte 2, the keyboard's in byte 3
    if kind == 0 and all(not b or b in _USAGES.values() for b in (hi, usage)):
        return "+".join([n for n, m in MODIFIERS.items() if mods & m] + [names[b] for b in (hi, usage) if b])
    if kind == 3:
        modes = {v: k for k, v in MACRO_MODES.items()}
        return f"MACRO {usage} {modes.get(mods, mods)} {hi}"
    return f"0x{value:08X}"


def key_value(key: int | str) -> int:
    """4-byte value of a name from key_name() (or KEYCODES, or "0x..."), or of an int, validated."""
    if isinstance(key, int):
        if not 0 <= key <= 0xFFFFFFFF:
            raise ValueError(f"invalid key value {key!r}; expected 4 bytes")
        return key
    key = key.strip().upper()
    if key.startswith("0X"):
        return key_value(int(key, 16))
    if key.startswith("MACRO"):
        return macro_key(*[int(x) if x.isdigit() else x.lower() for x in key.split()[1:]])
    value, usages = 0, 0
    for part in key.split("+"):
        if part not in MODIFIERS and part not in _USAGES and len(key.split("+")) > 1:
            raise ValueError(f"{part!r} cannot be combined; combinations take modifiers {list(MODIFIERS)} and one key")
        if part not in KEYCODES:
            raise ValueError(f"unknown key {part!r}; valid: {list(KEYCODES)}")
        usages += part in _USAGES
        value |= KEYCODES[part]
    if usages > 1:
        raise ValueError(f"invalid combination {key!r}: only one key besides the modifiers")
    return value


def macro_key(slot: int, mode: str = "circle", count: int = 1) -> int:
    """Value of a key that plays macro `slot` (0-255) in a mode of MACRO_MODES: "circle" `count` times (1-255),
    "repeat" while held, "button" until any key is pressed. The default plays it once."""
    _check(slot, range(256), "macro slot")
    _check(count, range(1, 256), "macro count")
    return 0x03000000 | MACRO_MODES[_check(mode, MACRO_MODES, "macro mode")] << 16 | count << 8 | slot


def _macro_event(key, action, delay):
    kind = next((k for k, names in _MACRO_KINDS.items() if key in names), None)
    if kind is None:
        raise ValueError(f"unknown macro key {key!r}; valid: keys and modifiers of KEYCODES, MOUSE_* buttons")
    up = {"down": 0, "up": 0x80}[_check(action, ("down", "up"), "macro action")]
    if not isinstance(delay, int) or not 0 <= delay < 1 << 20:
        raise ValueError(f"invalid macro delay {delay!r}; expected 0-1048575 ms")
    return [kind | up | delay >> 16, delay >> 8 & 0xFF, delay & 0xFF, _MACRO_KINDS[kind][key]]


def encode_macros(macros: Sequence[tuple[str, Sequence[MacroEvent]]]) -> list[int]:
    """Macro table bytes of [(name, [(key, "down" or "up", delay_ms), ...]), ...]; macro k plays from slot k.
    The delay is the pause after the event, as the driver records it. Keys: KEYCODES keys and modifiers, MOUSE_*."""
    if len(macros) > 256:
        raise ValueError("at most 256 macros (slots 0-255)")
    bodies = []
    for name, events in macros:
        raw = list(name.encode())
        if len(raw) > 255 or len(events) > MACRO_MAX_EVENTS:
            raise ValueError(f"macro {name!r}: name up to 255 bytes, up to {MACRO_MAX_EVENTS} events")
        bodies.append([len(raw)] + raw + [b for e in events for b in _macro_event(*e)])
    table, offset = [], 4 * len(bodies)
    for body in bodies:
        table += [offset & 0xFF, offset >> 8, len(body) & 0xFF, len(body) >> 8]
        offset += len(body)
    table += [b for body in bodies for b in body]
    if len(table) > 512 * MACRO_PAGES:
        raise ValueError(f"the macro table has {len(table)} bytes; at most {512 * MACRO_PAGES}")
    return table


def _macro_entries(data):
    """(offset, length) of each macro in a table; the first offset gives the number of macros (0 if zeroed)."""
    n = min((data[0] | data[1] << 8) // 4, len(data) // 4) if len(data) >= 4 else 0
    return [(data[4 * i] | data[4 * i + 1] << 8, data[4 * i + 2] | data[4 * i + 3] << 8) for i in range(n)]


def decode_macros(data: Sequence[int]) -> list[Macro]:
    """Inverse of encode_macros(): [(name, [(key, action, delay_ms), ...]), ...]. Unknown codes are shown as hex."""
    names = {k: {c: n for n, c in codes.items()} for k, codes in _MACRO_KINDS.items()}
    macros = []
    for o, size in _macro_entries(data):
        body = data[o : o + size] or [0]
        events = []
        for i in range(1 + body[0], len(body) - 3, 4):
            b0, hi, lo, code = body[i : i + 4]
            key = names.get(b0 & 0x70, {}).get(code, f"0x{b0 & 0x70:02X}:{code:02X}")
            events.append((key, "up" if b0 & 0x80 else "down", (b0 & 0x0F) << 16 | hi << 8 | lo))
        macros.append((bytes(body[1 : 1 + body[0]]).decode(errors="replace"), events))
    return macros


def _macro_pages(data):
    """The table padded with zeros to whole 512-byte pages (at least one, so [] clears the table)."""
    if len(data) > 512 * MACRO_PAGES:
        raise ValueError(f"the macro table has at most {512 * MACRO_PAGES} bytes")
    data = list(data) + [0] * (-len(data) % 512 if data else 512)
    return [data[i : i + 512] for i in range(0, len(data), 512)]


def _keymap_bytes(layer):
    data = [0] * 504
    for p, v in DEFAULT_KEYMAP[_check(layer, LAYERS, "layer")].items():
        data[p - 8 : p - 4] = v.to_bytes(4, "big")
    return data


def _keymap_data(data):
    if len(data) not in (504, 512):
        raise ValueError("a keymap layer has 504 bytes (512 with the end marker)")
    return list(data[:504]) + KEYMAP_TAIL


def _check(value, allowed, what):
    if value not in allowed:
        raise ValueError(f"invalid {what} {value!r}; valid: {sorted(allowed)}")
    return value


def _effect_offset(code):
    """Offset of the brightness byte of an effect; the speed byte follows it."""
    if code not in EFFECTS or code in (0, 277):
        raise ValueError(f"effect {code} has no brightness or speed; valid codes: {sorted(set(EFFECTS) - {0, 277})}")
    return 58 + 2 * (code - 1)


def _rgb(rgb):
    if len(rgb) != 3 or not all(isinstance(c, int) and 0 <= c <= 255 for c in rgb):
        raise ValueError(f"invalid color {rgb!r}; expected (r, g, b) with values 0-255")
    return list(rgb)


def _set_key(planes, name, rgb):
    if name not in KEYS:
        raise ValueError(f"unknown key {name!r}; valid: {list(KEYS)}")
    i = KEYS[name][1] - 8
    planes[i], planes[126 + i], planes[252 + i] = _rgb(rgb)


def _color_offset(code):
    """Offset of an effect's own color in the color table (the driver's offset_color minus the USB header)."""
    if code not in COLOR_EFFECTS:
        raise ValueError(f"effect {code} has no color of its own; valid codes: {list(COLOR_EFFECTS)}")
    return 21 * code


@dataclass
class EffectSettings:
    brightness: int  # 1-4 in the driver (the keyboard's own shortcuts can store up to 9)
    speed: int  # 1-4, high nibble of the speed byte
    color_flag: int  # low nibble of the speed byte: 7 = built-in colors, 0 = the effect's own color


@dataclass
class Settings:
    """Typed view of the 128-byte settings block. None means a value outside the driver's list."""

    mac_mode: bool
    polling_rate: int | None  # Hz
    low_latency: bool
    light_effect: int
    win_lock: bool
    sleep_timer: int | None  # seconds, 0 = never
    effects: dict[int, EffectSettings]  # effect code -> EffectSettings

    @classmethod
    def from_block(cls, d: Sequence[int]) -> "Settings":
        rate = {v: k for k, v in POLLING_RATES.items()}.get(d[1])
        sleep = {v: k for k, v in SLEEP_TIMES.items()}.get(d[24])
        effects = {}
        for code in EFFECTS:
            if code not in (0, 277):
                o = _effect_offset(code)
                effects[code] = EffectSettings(d[o], d[o + 1] >> 4, d[o + 1] & 0x0F)
        return cls(d[0] == 1, rate, d[3] == 3, d[9] * 256 + d[10], d[15] == 1, sleep, effects)

    def apply(self, d: list[int]) -> None:
        """Write the fields that differ from block `d` into it, validating each changed value."""
        old = Settings.from_block(d)
        if self.mac_mode != old.mac_mode:
            d[0] = 1 if self.mac_mode else 0
        if self.polling_rate != old.polling_rate:
            d[1] = POLLING_RATES[_check(self.polling_rate, POLLING_RATES, "polling rate")]
        if self.low_latency != old.low_latency:
            d[3] = 3 if self.low_latency else 1
        if self.light_effect != old.light_effect:
            code = _check(self.light_effect, EFFECTS, "light effect")
            d[9:11] = [code >> 8, code & 0xFF]
        if self.win_lock != old.win_lock:
            d[15] = 1 if self.win_lock else 0
        if self.sleep_timer != old.sleep_timer:
            d[24] = SLEEP_TIMES[_check(self.sleep_timer, SLEEP_TIMES, "sleep timer")]
        for code, e in self.effects.items():
            o, was = _effect_offset(code), old.effects[code]
            if e.brightness != was.brightness:
                d[o] = _check(e.brightness, LEVELS, "brightness")
            if e.speed != was.speed:
                d[o + 1] = _check(e.speed, LEVELS, "speed") << 4 | d[o + 1] & 0x0F
            if e.color_flag != was.color_flag:
                d[o + 1] = d[o + 1] & 0xF0 | _check(e.color_flag, range(16), "color flag")


def valid(data: object) -> bool:
    """True if `data` looks like a settings block: a list or tuple of 128 ints 0-255 ending with 0x5A 0xA5."""
    return (isinstance(data, (list, tuple)) and len(data) == 128
            and all(type(b) is int and 0 <= b <= 255 for b in data) and list(data[126:]) == [0x5A, 0xA5])


_D = TypeVar("_D", bound="_Device")


class _Device:
    """Shared high-level API. Subclasses provide battery_status(), head(), get_basic(), set_basic() and
    _factory_reset()."""

    def close(self) -> None:
        self.h.close()

    def __enter__(self: _D) -> _D:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def info(self) -> dict:
        """Fast status: connection, battery, cable plugged in, mac mode, polling rate, low latency and light effect."""
        h = self.head()
        if h is None:
            raise AulaError("could not read settings")
        level, status = self.battery_status()
        return {
            "connection": self.name,
            "battery": level,
            "battery_status": status,
            "cable": None if status is None else bool(status & 0x10),  # bit 4: USB cable plugged in, on any connection
            "mac_mode": h[0] == 1,
            "polling_rate": {v: k for k, v in POLLING_RATES.items()}.get(h[1]),
            "low_latency": h[3] == 3,
            "light_effect": h[9] * 256 + h[10],
        }

    def battery(self) -> int | None:
        """Battery level in %."""
        return self.battery_status()[0]

    def notification(self, timeout: float = 1.0) -> dict | None:
        """Next unsolicited notification (wireless cmd 0x0A), or None after `timeout` seconds."""
        raise AulaError("notifications are only sent over the 2.4G dongle and Bluetooth")

    def factory_reset(self, mode: int = 0, confirm: bool = False) -> bool:
        """Factory reset (wireless cmd 0x06, USB cmd 0x11): restores the factory settings, so expect to lose the whole
        configuration. Refuses unless confirm=True. `mode` is the driver's reset argument: only 0 is accepted, the
        only value the driver sends. Not tested on a keyboard; over USB no answer is read, so it is not verified."""
        if confirm is not True:
            raise AulaError("factory_reset() erases the keyboard's configuration; pass confirm=True to do it")
        return self._factory_reset(_check(mode, (0,), "reset mode"))

    def update(self, change: Callable[[list[int]], object]) -> None:
        """Read the settings block, apply `change(data)` in place, write it back and verify it."""
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        change(data)
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        if not self.set_basic(data):
            raise AulaError("write failed or read-back differs")

    def update_head(self, change: Callable[[list[int]], object]) -> None:
        """Like update(), limited to the first 14 bytes (mac mode, polling, light effect).
        Works over Bluetooth too, since it needs no full read there."""
        head = self.head()
        if head is None:
            raise AulaError("could not read settings")
        head = list(head)
        change(head)
        if len(head) != 14:
            raise AulaError("refusing to write a malformed settings head")
        if not self._write_head(head):
            raise AulaError("write failed or read-back differs")

    def _write_head(self, head):
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        data[:14] = head
        return self.set_basic(data)

    def _patch(self, frames, change):
        """Change bytes inside the given 14-byte frames of the block (Bluetooth writes only those frames)."""
        self.update(change)

    def settings(self) -> Settings:
        """The settings block as a Settings object. Needs a full read (USB or 2.4G)."""
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        return Settings.from_block(data)

    def set_settings(self, settings: Settings) -> None:
        """Write a Settings object back; only the fields that changed are validated and written."""
        self.update(settings.apply)

    def set_polling_rate(self, hz: int) -> None:
        level = POLLING_RATES[_check(hz, POLLING_RATES, "polling rate")]
        self.update_head(lambda d: d.__setitem__(1, level))

    def set_low_latency(self, on: bool) -> None:
        self.update_head(lambda d: d.__setitem__(3, 3 if on else 1))

    def set_win_lock(self, on: bool) -> None:
        self._patch([1], lambda d: d.__setitem__(15, 1 if on else 0))

    def set_sleep_timer(self, seconds: int) -> None:
        """Seconds of inactivity before the keyboard sleeps, from SLEEP_TIMES; 0 = never."""
        level = SLEEP_TIMES[_check(seconds, SLEEP_TIMES, "sleep timer")]
        self._patch([1], lambda d: d.__setitem__(24, level))

    def set_effect_brightness(self, effect: int, level: int) -> None:
        o = _effect_offset(effect)
        _check(level, LEVELS, "brightness")
        self._patch([o // 14], lambda d: d.__setitem__(o, level))

    def set_effect_speed(self, effect: int, level: int) -> None:
        o = _effect_offset(effect) + 1
        _check(level, LEVELS, "speed")
        self._patch([o // 14], lambda d: d.__setitem__(o, level << 4 | d[o] & 0x0F))

    def set_effect_multicolor(self, effect: int, on: bool) -> None:
        """Built-in colors (True) or the effect's own single color (False), like the driver's default color switch."""
        o = _effect_offset(effect) + 1
        self._patch([o // 14], lambda d: d.__setitem__(o, d[o] & 0xF0 | (7 if on else 0)))

    def _color_table(self):
        data = self.get_color_table()
        if not data:
            raise AulaError("could not read the color table")
        return data

    def get_effect_color(self, effect: int) -> Rgb:
        """(r, g, b) of an effect's own color, shown when set_effect_multicolor(effect, False). Not over Bluetooth."""
        o = _color_offset(effect)
        return tuple(self._color_table()[o : o + 3])

    def set_effect_color(self, effect: int, rgb: Sequence[int]) -> None:
        """Set an effect's own color; it shows once set_effect_multicolor(effect, False). Not over Bluetooth."""
        o = _color_offset(effect)
        rgb = _rgb(rgb)
        data = self._color_table()
        data[o : o + 3] = rgb
        if not self.set_color_table(data):
            raise AulaError("write failed or read-back differs")

    def get_key_colors(self) -> dict[str, Rgb]:
        """{key name: (r, g, b)} for the 80 keys in KEYS, as the custom effect (277) shows them. Not over Bluetooth."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        return {n: (planes[p - 8], planes[126 + p - 8], planes[252 + p - 8]) for n, (_, p) in KEYS.items()}

    def set_key_colors(self, colors: dict[str, Sequence[int]]) -> None:
        """Set the custom effect's color of the keys in {key name: (r, g, b)}; the others keep theirs.
        The colors show with set_light_effect(277). Not over Bluetooth (use fill() there)."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        for name, rgb in colors.items():
            _set_key(planes, name, rgb)
        if not self.set_key_planes(planes):
            raise AulaError("write failed or read-back differs")

    def set_key_color(self, name: str, rgb: Sequence[int]) -> None:
        self.set_key_colors({name: rgb})

    def fill(self, rgb: Sequence[int]) -> None:
        """Set every key of the custom effect to one color. Only writes, so it works over Bluetooth too (no read-back
        there). Over Bluetooth, call set_light_effect(277) first: after this write, one-frame settings writes refuse."""
        planes = [0] * 378  # positions without a key stay 0, like the driver writes them
        for name in KEYS:
            _set_key(planes, name, rgb)
        if not self.set_key_planes(planes):
            raise AulaError("write failed or read-back differs")

    def _keymap(self, layer):
        data = self.get_keymap(_check(layer, LAYERS, "layer"))
        if not data:
            raise AulaError("could not read the keymap")
        return data

    def keymap(self, layer: int) -> dict[str, str]:
        """{key name: value name} of a layer (0 default, 1 Fn1, 2 Fn2) for the 80 keys in KEYS. Not over Bluetooth."""
        data = self._keymap(layer)
        return {n: key_name(int.from_bytes(bytes(data[p - 8 : p - 4]), "big")) for n, (p, _) in KEYS.items()}

    def remap(self, layer: int, key: str, value: int | str) -> None:
        """Make `key` (a name from KEYS) send `value` on a layer: a name such as "B", "LCTRL+C", "MUTE",
        "MOUSE_LEFT", a macro_key(), or a raw 4-byte value. Writes the whole layer. Not over Bluetooth."""
        if key not in KEYS:
            raise ValueError(f"unknown key {key!r}; valid: {list(KEYS)}")
        value = key_value(value)
        data = self._keymap(layer)
        p = KEYS[key][0]
        data[p - 8 : p - 4] = value.to_bytes(4, "big")
        if not self.set_keymap(layer, data):
            raise AulaError("write failed or read-back differs")

    def reset_layer(self, layer: int) -> None:
        """Overwrite a layer with DEFAULT_KEYMAP, captured from one ANSI F75: it may not match other variants or
        firmware. Only writes, so it works over Bluetooth too (no read-back there)."""
        if not self.set_keymap(layer, _keymap_bytes(layer)):
            raise AulaError("write failed or read-back differs")

    def macros(self) -> list[Macro]:
        """The macro table as [(name, [(key, action, delay_ms), ...]), ...]; slot k is item k. Over 2.4G only."""
        data = self.get_macro_table()
        if data is None:
            raise AulaError("could not read the macro table")
        return decode_macros(data)

    def set_macros(self, macros: Sequence[tuple[str, Sequence[MacroEvent]]]) -> None:
        """Write the whole macro table, replacing every macro on the keyboard: item k plays from slot k
        (assign_macro(..., k)). Items: (name, [(key, "down" or "up", delay_ms), ...]). set_macros([]) clears it."""
        if not self.set_macro_table(encode_macros(macros)):
            raise AulaError("write failed or read-back differs")

    def assign_macro(self, layer: int, key: str, slot: int, mode: str = "circle", count: int = 1) -> None:
        """Make `key` play macro `slot` on a layer (see macro_key()). Writes the whole layer. Not over Bluetooth."""
        self.remap(layer, key, macro_key(slot, mode, count))

    def set_light_effect(self, code: int) -> None:
        if code not in EFFECTS:
            raise ValueError(f"effect {code} is not supported on the F75; valid codes: {sorted(EFFECTS)}")
        self.update_head(lambda d: d.__setitem__(slice(9, 11), [code >> 8, code & 0xFF]))

    def set_mac_mode(self, on: bool) -> None:
        self.update_head(lambda d: d.__setitem__(0, 1 if on else 0))

    def restore(self, data: Sequence[int]) -> None:
        """Write a block previously returned by get_basic(), over any connection."""
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        data = list(data)
        data[14] = self.CONNECTION  # the backup may come from another connection
        if not self.set_basic(data):
            raise AulaError("write failed or read-back differs")


class Usb(_Device):
    VID, PID, USAGE_PAGE = 0x258A, 0x010C, 0xFF00
    REPORT_ID, LEN = 6, 519
    name = "USB"
    CONNECTION = 0  # settings byte 14

    def __init__(self, h: hid.device) -> None:
        self.h = h

    def _xfer(self, head, data=()):
        p = [0] * self.LEN
        p[: len(head)] = head
        p[7 : 7 + len(data)] = data
        self.h.send_feature_report([self.REPORT_ID] + p)
        if not head[0] & 0x80:  # writes get no echo (verified): they are checked by reading back
            return []
        r = self.h.get_feature_report(self.REPORT_ID, self.LEN + 1)
        # a read reply echoes the 7-byte header, then only the data asked for (header bytes 5-6, LE, at most 512)
        n = min(p[5] | p[6] << 8, self.LEN - 7)
        if not r or len(r) < 8 + n or r[0] != self.REPORT_ID or list(r[1:8]) != p[:7]:
            raise AulaError(f"no valid USB reply to command 0x{head[0]:02X}")
        return list(r[1:])

    def battery_status(self) -> tuple[int | None, int | None]:
        """(battery level in %, status byte)."""
        r = self._xfer([135, 0, 0, 1, 0, 2, 0])
        return r[7], r[8]

    def _factory_reset(self, mode):
        # Header from the driver, mode in byte 1; it sends the report and reads no answer, so it is not verified.
        p = [0] * self.LEN
        p[:7] = [0x11, mode, 0, 1, 0, 1, 0]
        self.h.send_feature_report([self.REPORT_ID] + p)
        return True

    def get_basic(self) -> list[int]:
        return self._xfer([132, 0, 0, 1, 0, 128])[7:135]

    def head(self) -> list[int]:
        return self.get_basic()[:14]

    def set_basic(self, data: Sequence[int]) -> bool:
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        self._xfer([4, 0, 0, 1, 0, 128], data)
        time.sleep(0.1)  # the official driver waits 100 ms after a write
        return self.get_basic() == list(data)

    # The whole 512-byte table sits at offset 7 of the read reply (verified against the 2.4G read) and of the write,
    # as the driver's set_light_color writes it; the driver's USB read takes it 7 bytes early, a driver bug.
    def get_color_table(self) -> list[int]:
        return self._xfer([138, 0, 0, 1, 0, 128, 2])[7:519]

    def set_color_table(self, data: Sequence[int]) -> bool:
        if len(data) not in (490, 512):
            raise ValueError("a color table has 512 bytes (490 when read over 2.4G)")
        data = list(data[:490]) + COLOR_TABLE_TAIL if len(data) == 490 else list(data)
        self._xfer([10, 0, 0, 1, 0, 0, 2], data)
        time.sleep(0.1)
        return self.get_color_table() == data

    def get_key_planes(self) -> list[int]:
        return self._xfer([134, 0, 0, 1, 0, 128, 1])[7:385]

    def set_key_planes(self, data: Sequence[int]) -> bool:
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        self._xfer([6, 0, 0, 1, 0, 128, 1], data)
        time.sleep(0.1)
        return self.get_key_planes() == list(data)

    def get_keymap(self, layer: int) -> list[int]:
        return self._xfer([131, _check(layer, LAYERS, "layer"), 0, 1, 0, 248, 1])[7:511]

    def set_keymap(self, layer: int, data: Sequence[int]) -> bool:
        data = _keymap_data(data)
        self._xfer([3, _check(layer, LAYERS, "layer"), 0, 1, 0, 248, 1], data)
        time.sleep(0.1)
        return self.get_keymap(layer) == data[:504]

    def get_macro_table(self) -> list[int] | None:
        raise AulaError("macro reads are not known over USB; use the 2.4G dongle")

    def set_macro_table(self, data: Sequence[int]) -> bool:
        """Write the macro table in 512-byte pages. Not verified: no macro read is known over USB, so it returns True
        without reading back. Header from the driver, [5, 0, 0, pages, page, length (16-bit LE)]."""
        pages = _macro_pages(data)
        for i, page in enumerate(pages):
            self._xfer([5, 0, 0, len(pages), i, 0, 2], page)
        time.sleep(0.1)
        return True


class Ble(_Device):
    VID, PID, USAGE_PAGE = 0x3554, 0xFA07, 0xFF02
    REPORT_ID, LEN = 0x13, 19
    name = "Bluetooth"
    CONNECTION = 2

    def __init__(self, h: hid.device) -> None:
        self.h = h
        self._notes = deque(maxlen=64)  # unsolicited 0x0A frames seen by any read, for notification()
        # cmd of the last write transfer of this session (None: no write yet, -1: a transfer that failed midway)
        self._last_write = None

    def _packet(self, head):
        p = [0] * self.LEN
        p[: len(head)] = head
        p[-1] = (self.REPORT_ID + sum(p[:-1])) % 256
        return p

    def _read(self, timeout_ms):
        r = self.h.read(64, timeout_ms)
        if r and r[0] == self.REPORT_ID:  # macOS prefixes the report id
            r = r[1:]
        if r and r[0] == 0x0A:  # every reply reader filters by cmd, so it skips these; keep them for notification()
            self._notes.append(r[: self.LEN])
        return r

    def _frames(self, head, cmd, frames, timeout, need=None):
        """Re-ask and merge until every frame index in `need` (default: all) has been seen once
        (the firmware drops frames)."""
        p = self._packet(head)
        need = set(range(frames)) if need is None else set(need)
        got = {}
        while self._read(1):  # drop late frames of an earlier reply (another layer or page) before asking
            pass
        end = time.time() + timeout
        while time.time() < end and not need <= got.keys():
            self.h.write([self.REPORT_ID] + p)
            t = min(time.time() + 0.9, end)
            while time.time() < t and not need <= got.keys():
                r = self._read(30)
                if r and r[0] == cmd and r[1] == frames and r[2] < frames:
                    got[r[2]] = r[4:-1]
        return got

    def battery_status(self) -> tuple[int | None, int | None]:
        """(battery level in %, status byte), or (None, None) if the keyboard does not answer."""
        got = self._frames([74, 0, 0, 0], 74, 1, 5)
        return (got[0][0], got[0][1]) if got else (None, None)

    def notification(self, timeout: float = 1.0) -> dict | None:
        """Next unsolicited 0x0A frame, decoded: {"type": "online", "online": bool} (keyboard connected to the
        dongle or not, the only type the driver handles), {"type": "battery", "level": %, "status": byte},
        or {"type": n, "data": [...]} for others. None if nothing arrives within `timeout` seconds."""
        end = time.time() + timeout
        while not self._notes and time.time() < end:
            self._read(50)
        if not self._notes:
            return None
        r = self._notes.popleft()
        if r[4] == 2:  # read by position, like the driver, whatever the length byte says
            return {"type": "online", "online": r[5] == 1}
        if r[4] == 5:
            return {"type": "battery", "level": r[5], "status": r[6]}
        return {"type": r[4], "data": r[4 : 4 + (r[3] & 0x0F)]}

    def _factory_reset(self, mode):
        # Sent once, like the driver's request; it then waits for a one-frame cmd 0x06 answer.
        self.h.write([self.REPORT_ID] + self._packet([6, 1, 0, mode]))
        end = time.time() + 3
        while time.time() < end:
            r = self._read(50)
            if r and r[0] == 6:
                return True
        return False

    def head(self) -> list[int] | None:
        got = self._frames([68, 1, 0, 16], 68, 10, 10, [0])  # frame 0 almost always arrives at once
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return got.get(0)

    def get_basic(self) -> list[int] | None:
        # The firmware drops most frames of long replies over BLE: a full read can take minutes.
        raise AulaError("full settings reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def get_color_table(self) -> list[int] | None:
        raise AulaError("color table reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def set_color_table(self, data: Sequence[int]) -> bool:
        """Write a color table (512 bytes, or the 490 a wireless read returns). Over Bluetooth it only writes: the
        keyboard echoes each frame, nothing is read back."""
        if len(data) not in (490, 512):
            raise ValueError("a color table has 512 bytes (490 when read over 2.4G)")
        # Always the whole table, like the driver: the keyboard does not keep the bytes a shorter transfer leaves out.
        return self._send_frames(9, list(data[:490]) + COLOR_TABLE_TAIL if len(data) == 490 else list(data))

    def get_key_planes(self) -> list[int] | None:
        raise AulaError("per-key color reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def set_key_planes(self, data: Sequence[int]) -> bool:
        """Write the per-key colors (378 bytes: planes R, G, B of 126). Over Bluetooth it only writes: the keyboard
        echoes each frame, nothing is read back."""
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        # Padded to 512 bytes (37 frames), like the driver.
        return self._send_frames(2, list(data) + [0] * 134)

    def get_keymap(self, layer: int) -> list[int] | None:
        raise AulaError("keymap reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def set_keymap(self, layer: int, data: Sequence[int]) -> bool:
        """Write a keymap layer (504 bytes, or 512 with the end marker). Over Bluetooth it only writes: the keyboard
        echoes each frame, nothing is read back."""
        return self._send_frames(1, _keymap_data(data), flag=_check(layer, LAYERS, "layer"))

    def get_macro_table(self) -> list[int] | None:
        raise AulaError("macro reads are not supported over Bluetooth; use the 2.4G dongle")

    def set_macro_table(self, data: Sequence[int]) -> bool:
        """Write the macro table (encode_macros()) in 512-byte pages, the page number in the length byte's flag.
        Over Bluetooth it only writes: the keyboard echoes each frame, nothing is read back."""
        return all(self._send_frames(3, page, flag=i) for i, page in enumerate(_macro_pages(data)))

    def _send_frames(self, cmd, data, first=0, flag=0):
        """Write in 14-byte chunks; the keyboard echoes each frame as ack (driver's send_batch).
        With `first`, the chunks are frames first, first+1, ... of a transfer that ends with them:
        the keyboard stores only the frames sent. `flag` goes in the high nibble of the length byte (the layer)."""
        chunks = [data[i : i + 14] for i in range(0, len(data), 14)]
        total = first + len(chunks)
        self._last_write = -1  # until the last frame is acknowledged, the keyboard's write buffer is unknown
        for idx, chunk in enumerate(chunks, first):
            p = self._packet([cmd, total, idx, len(chunk) | flag << 4] + list(chunk))
            for _ in range(10):
                self.h.write([self.REPORT_ID] + p)
                end = time.time() + 1.5
                ok = False
                while time.time() < end:
                    r = self._read(50)
                    if r and r[0] == cmd and r[1] == total and r[2] == idx:
                        ok = r[: self.LEN] == p
                        break
                if ok:
                    break
                time.sleep(0.03)
            else:
                return False
        self._last_write = cmd
        return True

    def set_basic(self, data: Sequence[int]) -> bool:
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        if not self._send_frames(4, data):
            return False
        time.sleep(0.5)
        return self.head() == list(data[:14])

    def _one_frame_check(self):
        if self._last_write not in (None, 4):
            raise AulaError("the last write of this session was not a settings write, so a one-frame settings write "
                            "over Bluetooth would store stale bytes as settings; first call restore() with a settings "
                            "block saved over USB or 2.4G")

    def _check_marker(self):
        """After a one-frame write: if frame 9 arrives, the stored block must still end with 0x5A 0xA5."""
        # Over Bluetooth frame 9 came within 3 s in 13 of 14 one-frame writes, so wait longer before giving up.
        got = self._frames([68, 1, 0, 16], 68, 10, 10, [9])
        while self._read(50):
            pass
        if 9 in got and got[9][:2] != [0x5A, 0xA5]:
            raise AulaError("the keyboard stored a stale settings block (its last write before this session was not "
                            "a settings write); call restore() with a settings block saved over USB or 2.4G")

    def _write_head(self, head):
        # A one-frame transfer patches bytes 0-13 into the keyboard's last write buffer and stores the whole buffer:
        # the rest of the block stays as it was only if that buffer held the settings block.
        self._one_frame_check()
        if not self._send_frames(4, head):
            return False
        time.sleep(0.3)
        if self.head() != head:
            return False
        self._check_marker()
        return True

    def _read_frames(self, frames, timeout=120):
        got = self._frames([68, 1, 0, 16], 68, 10, timeout, frames)
        if not set(frames) <= got.keys():
            raise AulaError("could not read settings")
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return got

    def _patch(self, frames, change):
        # Frame k sent alone, as the last frame of a (k+1)-frame transfer, updates only bytes 14k..14k+13,
        # so only the frames that hold the field are read and written. Over Bluetooth frames 1-3 and 6
        # arrive rarely, so reading them can take a minute. Like _write_head, it is safe only while the keyboard's
        # last write was a settings write; a full settings write (restore()) makes it safe again.
        self._one_frame_check()
        got = self._read_frames(frames)
        data = [None] * 140
        for k in frames:
            data[14 * k : 14 * k + 14] = got[k][:14]
        change(data)
        for k in frames:
            if not self._send_frames(4, data[14 * k : 14 * k + 14], k):
                raise AulaError("write failed")
        time.sleep(0.3)
        after = self._read_frames(frames)
        if any(after[k][:14] != data[14 * k : 14 * k + 14] for k in frames):
            raise AulaError("read-back differs")
        self._check_marker()


class Dongle(Ble):
    """2.4G receiver: same protocol as Bluetooth, but no frame loss (a full read takes ~50 ms)."""

    PID = 0xFA09
    name = "2.4G"
    CONNECTION = 1

    # Full reads are fast here, so write whole blocks: one-frame writes depend on the last transfer received.
    _patch = _Device._patch
    _write_head = _Device._write_head

    def get_basic(self, timeout: float = 5) -> list[int] | None:
        got = self._frames([68, 1, 0, 16], 68, 10, timeout)
        return [b for i in range(10) for b in got[i]][:128] if len(got) == 10 else None

    def set_basic(self, data: Sequence[int]) -> bool:
        return super().set_basic(data) and self.get_basic() == list(data)

    def get_color_table(self, timeout: float = 5) -> list[int] | None:
        got = self._frames([73, 1, 0, 16], 73, 35, timeout)
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return [b for i in range(35) for b in got[i]] if len(got) == 35 else None

    def set_color_table(self, data: Sequence[int]) -> bool:
        if not super().set_color_table(data):
            return False
        time.sleep(0.3)
        return self.get_color_table() == list(data[:490])

    def get_key_planes(self, timeout: float = 5) -> list[int] | None:
        got = self._frames([66, 1, 0, 0], 66, 27, timeout)
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return [b for i in range(27) for b in got[i]] if len(got) == 27 else None

    def set_key_planes(self, data: Sequence[int]) -> bool:
        if not super().set_key_planes(data):
            return False
        time.sleep(0.3)
        return self.get_key_planes() == list(data)

    def get_keymap(self, layer: int, timeout: float = 5) -> list[int] | None:
        got = self._frames([65, 1, 0, _check(layer, LAYERS, "layer") << 4], 65, 36, timeout)
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return [b for i in range(36) for b in got[i]] if len(got) == 36 else None

    def set_keymap(self, layer: int, data: Sequence[int]) -> bool:
        if not super().set_keymap(layer, data):
            return False
        time.sleep(0.3)
        return self.get_keymap(layer) == list(data[:504])

    def get_macro_table(self, timeout: float = 5) -> list[int] | None:
        """The macro table in whole 512-byte pages (0x43, not used by the driver: 37 frames per page)."""
        data = []
        while True:
            got = self._frames([67, 1, 0, len(data) // 512 << 4], 67, 37, timeout)
            while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
                pass
            if len(got) != 37:
                return None
            data += [b for i in range(37) for b in got[i]][:512]
            end = max((o + n for o, n in _macro_entries(data)), default=0)
            if end <= len(data) or len(data) >= 512 * MACRO_PAGES:
                return data

    def set_macro_table(self, data: Sequence[int]) -> bool:
        if not super().set_macro_table(data):
            return False
        time.sleep(0.3)
        pages = _macro_pages(data)
        return self.get_macro_table() == [b for p in pages for b in p]


def connect() -> "Usb | Dongle | Ble":
    """Open the keyboard over USB, then the 2.4G dongle, then Bluetooth."""
    for cls in (Usb, Dongle, Ble):
        h = _open(cls.VID, cls.PID, cls.USAGE_PAGE)
        if not h:
            continue
        kb = cls(h)
        # the dongle stays plugged in when the keyboard is off or on another connection
        if cls is Dongle and not kb._frames([5, 1, 0, 0], 5, 1, 1):
            kb.close()
            continue
        return kb
    raise AulaError("AULA F75 not found (USB, 2.4G or Bluetooth)")
