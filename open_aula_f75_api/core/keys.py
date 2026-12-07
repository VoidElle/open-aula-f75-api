"""Key layout of the F75, key values and the factory keymap."""
from .constants import MACRO_MODES
from ..errors import _check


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


def macro_key(slot: int, mode: str = "circle", count: int = 1) -> int:
    """Value of a key that plays macro `slot` (0-255) in a mode of MACRO_MODES: "circle" `count` times (1-255),
    "repeat" while held, "button" until any key is pressed. The default plays it once."""
    _check(slot, range(256), "macro slot")
    _check(count, range(1, 256), "macro count")
    return 0x03000000 | MACRO_MODES[_check(mode, MACRO_MODES, "macro mode")] << 16 | count << 8 | slot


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
