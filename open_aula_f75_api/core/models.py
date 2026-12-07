"""Type aliases and the typed view of the settings block."""
from collections.abc import Sequence
from dataclasses import dataclass

from ._helpers import _effect_offset
from .constants import BRIGHTNESS_LEVELS, EFFECTS, LEVELS, POLLING_RATES, SLEEP_TIMES
from ..errors import _check


Rgb = tuple[int, int, int]
MacroEvent = tuple[str, str, int]  # (key, "down" or "up", delay in ms)
Macro = tuple[str, list[MacroEvent]]  # (name, events)


@dataclass
class EffectSettings:
    brightness: int  # 0-9 (BRIGHTNESS_LEVELS); the driver offers only 1-4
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
                d[o] = _check(e.brightness, BRIGHTNESS_LEVELS, "brightness")
            if e.speed != was.speed:
                d[o + 1] = _check(e.speed, LEVELS, "speed") << 4 | d[o + 1] & 0x0F
            if e.color_flag != was.color_flag:
                d[o + 1] = d[o + 1] & 0xF0 | _check(e.color_flag, range(16), "color flag")


def valid(data: object) -> bool:
    """True if `data` looks like a settings block: a list or tuple of 128 ints 0-255 ending with 0x5A 0xA5."""
    return (isinstance(data, (list, tuple)) and len(data) == 128
            and all(type(b) is int and 0 <= b <= 255 for b in data) and list(data[126:]) == [0x5A, 0xA5])
