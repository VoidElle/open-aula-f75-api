"""Private helpers for validation, offsets and keymap bytes."""
from .constants import COLOR_EFFECTS, EFFECTS, KEYMAP_TAIL, LAYERS
from ..errors import AulaError, _check
from .keys import DEFAULT_KEYMAP, KEYS


def _bytes(data):
    """`data` as a list, if every value is an int 0-255 (bool excluded, as in valid()); ValueError otherwise."""
    if not all(type(b) is int and 0 <= b <= 255 for b in data):
        raise ValueError("every value must be an int 0-255")
    return list(data)


def _keymap_bytes(layer):
    data = [0] * 504
    for p, v in DEFAULT_KEYMAP[_check(layer, LAYERS, "layer")].items():
        data[p - 8 : p - 4] = v.to_bytes(4, "big")
    return data


def _keymap_data(layer, data):
    if len(data) not in (504, 512):
        raise ValueError("a keymap layer has 504 bytes (512 with the end marker)")
    data = _bytes(data)
    # Fn (type 0x0D) on layer 0 is the only way to reach layers 1 and 2 and the keyboard's own Fn shortcuts; only the
    # slots of real keys count (key with keymap position p at p - 8).
    if layer == 0 and not any(data[p - 8] == 0x0D for p, _ in KEYS.values()):
        raise AulaError("refusing to write layer 0 without a Fn key: layers 1 and 2 would become unreachable")
    return data[:504] + KEYMAP_TAIL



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
