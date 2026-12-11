"""Shared base class for the Aula F75 USB, Bluetooth and 2.4G connections."""

from collections.abc import Callable, Sequence
from typing import TypeVar

import hid

from ..core._helpers import _color_offset, _effect_offset, _keymap_bytes, _rgb, _set_key
from ..core.constants import BRIGHTNESS_LEVELS, EFFECTS, F75_UUID, LAYERS, LEVELS, POLLING_RATES, SLEEP_TIMES
from ..errors import AulaError, _check
from ..core.keys import KEYS, key_name, key_value, macro_key
from ..core.macros import decode_macros, encode_macros
from ..core.models import Macro, MacroEvent, Rgb, Settings, valid


_D = TypeVar("_D", bound="_Device")


class _Device:
    """Shared high-level API. Subclasses provide uuid(), battery_status(), head(), get_basic(), set_basic() and
    _factory_reset()."""

    def __init__(self, h: hid.device, check_model: bool = True) -> None:
        self.h = h
        self._model_ok = not check_model  # the UUID is read once, before the first write

    def close(self) -> None:
        self.h.close()

    def _check_model(self):
        if not self._model_ok:
            uuid = self.uuid()
            if uuid != F75_UUID:
                raise AulaError(f"device UUID {uuid} is not an AULA F75 ({F75_UUID}); refusing to write. "
                                "Pass check_model=False to connect() to write anyway")
            self._model_ok = True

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
        _check(mode, (0,), "reset mode")
        self._check_model()
        return self._factory_reset(mode)

    def update(self, change: Callable[[list[int]], object]) -> None:
        """Read the settings block, apply `change(data)` in place, write it back and verify it. Nothing is written
        when the change leaves the block as it was: every write stops the keyboard for about a second."""
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        before = list(data)
        change(data)
        if data == before:
            return
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        if not self.set_basic(data):
            raise AulaError("write failed or read-back differs")

    def update_head(self, change: Callable[[list[int]], object]) -> None:
        """Like update(), limited to the first 14 bytes (mac mode, polling, light effect)."""

        def patch(data):
            head = data[:14]
            change(head)
            if len(head) != 14:
                raise AulaError("refusing to write a malformed settings head")
            data[:14] = head

        self.update(patch)

    def settings(self) -> Settings:
        """The settings block as a Settings object."""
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
        self.update(lambda d: d.__setitem__(15, 1 if on else 0))

    def set_sleep_timer(self, seconds: int) -> None:
        """Seconds of inactivity before the keyboard sleeps, from SLEEP_TIMES; 0 = never."""
        level = SLEEP_TIMES[_check(seconds, SLEEP_TIMES, "sleep timer")]
        self.update(lambda d: d.__setitem__(24, level))

    def set_effect_brightness(self, effect: int, level: int) -> None:
        o = _effect_offset(effect)
        _check(level, BRIGHTNESS_LEVELS, "brightness")
        self.update(lambda d: d.__setitem__(o, level))

    def set_effect_speed(self, effect: int, level: int) -> None:
        o = _effect_offset(effect) + 1
        _check(level, LEVELS, "speed")
        self.update(lambda d: d.__setitem__(o, level << 4 | d[o] & 0x0F))

    def set_effect_multicolor(self, effect: int, on: bool) -> None:
        """Built-in colors (True) or the effect's own single color (False), like the driver's default color switch."""
        o = _effect_offset(effect) + 1
        self.update(lambda d: d.__setitem__(o, d[o] & 0xF0 | (7 if on else 0)))

    def _color_table(self):
        data = self.get_color_table()
        if not data:
            raise AulaError("could not read the color table")
        return data

    def get_effect_color(self, effect: int) -> Rgb:
        """(r, g, b) of an effect's own color, shown when set_effect_multicolor(effect, False)."""
        o = _color_offset(effect)
        return tuple(self._color_table()[o : o + 3])

    def set_effect_color(self, effect: int, rgb: Sequence[int]) -> None:
        """Set an effect's own color; it shows once set_effect_multicolor(effect, False). Nothing is written when the
        effect already has that color."""
        o = _color_offset(effect)
        rgb = _rgb(rgb)
        data = self._color_table()
        if data[o : o + 3] == rgb:
            return
        data[o : o + 3] = rgb
        if not self.set_color_table(data):
            raise AulaError("write failed or read-back differs")

    def set_color(self, rgb: Sequence[int], brightness: int | None = None) -> None:
        """Light the whole keyboard in one color: the driver's "always on" effect with its own color. At most two
        verified writes, each skipped when it would change nothing: the color first, so the old color never shows,
        then effect, color flag and brightness in one block."""
        rgb = _rgb(rgb)
        if brightness is not None:
            _check(brightness, BRIGHTNESS_LEVELS, "brightness")
        o = _effect_offset(1)

        def patch(d):
            d[9:11] = [0, 1]
            d[o + 1] &= 0xF0  # color flag 0: the effect's own color
            if brightness is not None:
                d[o] = brightness

        self.set_effect_color(1, rgb)
        self.update(patch)

    def color(self) -> Rgb | None:
        """(r, g, b) set by set_color(), or None when another effect, or "always on" in built-in colors, is shown."""
        d = self.get_basic()
        if not valid(d):
            raise AulaError("could not read settings")
        if d[9] * 256 + d[10] != 1 or d[_effect_offset(1) + 1] & 0x0F:
            return None
        return self.get_effect_color(1)

    def get_key_colors(self) -> dict[str, Rgb]:
        """{key name: (r, g, b)} for the 80 keys in KEYS, as the custom effect (277) shows them."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        return {n: (planes[p - 8], planes[126 + p - 8], planes[252 + p - 8]) for n, (_, p) in KEYS.items()}

    def set_key_colors(self, colors: dict[str, Sequence[int]]) -> None:
        """Set the custom effect's color of the keys in {key name: (r, g, b)}; the others keep theirs.
        The colors show with set_light_effect(277). Nothing is written when every key already has its color."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        before = list(planes)
        for name, rgb in colors.items():
            _set_key(planes, name, rgb)
        if planes == before:
            return
        if not self.set_key_planes(planes):
            raise AulaError("write failed or read-back differs")

    def set_key_color(self, name: str, rgb: Sequence[int]) -> None:
        self.set_key_colors({name: rgb})

    def fill(self, rgb: Sequence[int]) -> None:
        """Set every key of the custom effect to one color (writes all keys without reading them first)."""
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
        """{key name: value name} of a layer (0 default, 1 Fn1, 2 Fn2) for the 80 keys in KEYS."""
        data = self._keymap(layer)
        return {n: key_name(int.from_bytes(bytes(data[p - 8 : p - 4]), "big")) for n, (p, _) in KEYS.items()}

    def remap(self, layer: int, key: str, value: int | str) -> None:
        """Make `key` (a name from KEYS) send `value` on a layer: a name such as "B", "LCTRL+C", "MUTE",
        "MOUSE_LEFT", a macro_key(), or a raw 4-byte value. Writes the whole layer, unless the key already sends
        `value`."""
        if key not in KEYS:
            raise ValueError(f"unknown key {key!r}; valid: {list(KEYS)}")
        value = key_value(value)
        data = self._keymap(layer)
        p = KEYS[key][0]
        new = list(value.to_bytes(4, "big"))
        if data[p - 8 : p - 4] == new:
            return
        data[p - 8 : p - 4] = new
        if not self.set_keymap(layer, data):
            raise AulaError("write failed or read-back differs")

    def reset_layer(self, layer: int) -> None:
        """Overwrite a layer with DEFAULT_KEYMAP, captured from one ANSI F75: it may not match other variants or
        firmware. Writes the layer without reading it first."""
        if not self.set_keymap(layer, _keymap_bytes(layer)):
            raise AulaError("write failed or read-back differs")

    def macros(self) -> list[Macro]:
        """The macro table as [(name, [(key, action, delay_ms), ...]), ...]; slot k is item k."""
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
        """Make `key` play macro `slot` on a layer (see macro_key()). Writes the whole layer."""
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
