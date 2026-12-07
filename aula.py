"""Open AULA F75 API: read and change AULA F75 settings over USB, 2.4G or Bluetooth
(protocol taken from the official AULA web driver).

USB  (0x258A:0x010C, "kb_by_v2_wired"):    feature report 6, 519-byte payload = 7-byte header + data.
2.4G (0x3554:0xFA09, "kb_by_v2_wireless"): same framing as BLE below, without frame loss.
BLE  (0x3554:0xFA07, "kb_by_v2_wireless"): report 0x13, 19 bytes = [cmd, total, index, len, 14 data, checksum],
     checksum = (0x13 + sum(bytes[0:18])) % 256. The firmware drops most frames of long replies over BLE,
     so full reads are not supported over BLE. Frame k of a settings write can be sent alone as the last frame
     of a (k+1)-frame transfer: it updates only bytes 14k..14k+13, so over BLE single fields are changed by
     reading and writing just the frames that hold them. This works only while the last transfer the keyboard
     received was a settings write: after a color table or per-key write it stores a stale settings block instead.

Settings block (128 bytes, same layout on both): [0]=mac_mode [1]=polling [3]=low_latency(3/1)
[9:11]=light_mode [14]=connection (0 USB, 1 2.4G, 2 BLE) [15]=win_lock [24]=sleep_level [58+2k]=bright,speed of light mode k+1 (34 modes),
[126:128]=0x5A 0xA5.

Color table (512 bytes): 7 RGB presets (red, green, blue, yellow, magenta, cyan, white) per effect, effect k at
[21k:21k+21]; the first preset is the effect's own color. Wireless reads return only the first 490 bytes.

Per-key colors of the custom effect (378 bytes): three 126-byte planes R, G, B; the key with light position p
has its color at [p-8], [126+p-8], [252+p-8].
"""
import ctypes
import sys
import time
from dataclasses import dataclass

import hid

# hidapi seizes devices by default on macOS; the keyboard is in use by the system, so open shared.
if sys.platform == "darwin":
    ctypes.CDLL(hid.__file__).hid_darwin_set_open_exclusive(0)


def _open(vid, pid, usage_page):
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
    effects: dict  # effect code -> EffectSettings

    @classmethod
    def from_block(cls, d):
        rate = {v: k for k, v in POLLING_RATES.items()}.get(d[1])
        sleep = {v: k for k, v in SLEEP_TIMES.items()}.get(d[24])
        effects = {}
        for code in EFFECTS:
            if code not in (0, 277):
                o = _effect_offset(code)
                effects[code] = EffectSettings(d[o], d[o + 1] >> 4, d[o + 1] & 0x0F)
        return cls(d[0] == 1, rate, d[3] == 3, d[9] * 256 + d[10], d[15] == 1, sleep, effects)

    def apply(self, d):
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


def valid(data):
    """True if `data` looks like a settings block: 128 bytes ending with the 0x5A 0xA5 marker."""
    return isinstance(data, list) and len(data) == 128 and data[126:128] == [0x5A, 0xA5]


class _Device:
    """Shared high-level API. Subclasses provide battery(), head(), get_basic() and set_basic()."""

    def close(self):
        self.h.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def info(self):
        """Fast status: connection, battery, mac mode, polling rate, low latency and light effect."""
        h = self.head()
        if h is None:
            raise AulaError("could not read settings")
        return {
            "connection": self.name,
            "battery": self.battery(),
            "mac_mode": h[0] == 1,
            "polling_rate": {v: k for k, v in POLLING_RATES.items()}.get(h[1]),
            "low_latency": h[3] == 3,
            "light_effect": h[9] * 256 + h[10],
        }

    def update(self, change):
        """Read the settings block, apply `change(data)` in place, write it back and verify it."""
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        change(data)
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        if not self.set_basic(data):
            raise AulaError("write failed or read-back differs")

    def update_head(self, change):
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

    def settings(self):
        """The settings block as a Settings object. Needs a full read (USB or 2.4G)."""
        data = self.get_basic()
        if not valid(data):
            raise AulaError("could not read settings")
        return Settings.from_block(data)

    def set_settings(self, settings):
        """Write a Settings object back; only the fields that changed are validated and written."""
        self.update(settings.apply)

    def set_polling_rate(self, hz):
        level = POLLING_RATES[_check(hz, POLLING_RATES, "polling rate")]
        self.update_head(lambda d: d.__setitem__(1, level))

    def set_low_latency(self, on):
        self.update_head(lambda d: d.__setitem__(3, 3 if on else 1))

    def set_win_lock(self, on):
        self._patch([1], lambda d: d.__setitem__(15, 1 if on else 0))

    def set_sleep_timer(self, seconds):
        """Seconds of inactivity before the keyboard sleeps, from SLEEP_TIMES; 0 = never."""
        level = SLEEP_TIMES[_check(seconds, SLEEP_TIMES, "sleep timer")]
        self._patch([1], lambda d: d.__setitem__(24, level))

    def set_effect_brightness(self, effect, level):
        o = _effect_offset(effect)
        _check(level, LEVELS, "brightness")
        self._patch([o // 14], lambda d: d.__setitem__(o, level))

    def set_effect_speed(self, effect, level):
        o = _effect_offset(effect) + 1
        _check(level, LEVELS, "speed")
        self._patch([o // 14], lambda d: d.__setitem__(o, level << 4 | d[o] & 0x0F))

    def set_effect_multicolor(self, effect, on):
        """Built-in colors (True) or the effect's own single color (False), like the driver's default color switch."""
        o = _effect_offset(effect) + 1
        self._patch([o // 14], lambda d: d.__setitem__(o, d[o] & 0xF0 | (7 if on else 0)))

    def _color_table(self):
        data = self.get_color_table()
        if not data:
            raise AulaError("could not read the color table")
        return data

    def get_effect_color(self, effect):
        """(r, g, b) of an effect's own color, shown when set_effect_multicolor(effect, False). Not over Bluetooth."""
        o = _color_offset(effect)
        return tuple(self._color_table()[o : o + 3])

    def set_effect_color(self, effect, rgb):
        """Set an effect's own color; it shows once set_effect_multicolor(effect, False). Not over Bluetooth."""
        o = _color_offset(effect)
        rgb = _rgb(rgb)
        data = self._color_table()
        data[o : o + 3] = rgb
        if not self.set_color_table(data):
            raise AulaError("write failed or read-back differs")

    def get_key_colors(self):
        """{key name: (r, g, b)} for the 80 keys in KEYS, as the custom effect (277) shows them. Not over Bluetooth."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        return {n: (planes[p - 8], planes[126 + p - 8], planes[252 + p - 8]) for n, (_, p) in KEYS.items()}

    def set_key_colors(self, colors):
        """Set the custom effect's color of the keys in {key name: (r, g, b)}; the others keep theirs.
        The colors show with set_light_effect(277). Not over Bluetooth (use fill() there)."""
        planes = self.get_key_planes()
        if not planes:
            raise AulaError("could not read the per-key colors")
        for name, rgb in colors.items():
            _set_key(planes, name, rgb)
        if not self.set_key_planes(planes):
            raise AulaError("write failed or read-back differs")

    def set_key_color(self, name, rgb):
        self.set_key_colors({name: rgb})

    def fill(self, rgb):
        """Set every key of the custom effect to one color. Only writes, so it works over Bluetooth too."""
        planes = [0] * 378  # positions without a key stay 0, like the driver writes them
        for name in KEYS:
            _set_key(planes, name, rgb)
        if not self.set_key_planes(planes):
            raise AulaError("write failed or read-back differs")

    def set_light_effect(self, code):
        if code not in EFFECTS:
            raise ValueError(f"effect {code} is not supported on the F75; valid codes: {sorted(EFFECTS)}")
        self.update_head(lambda d: d.__setitem__(slice(9, 11), [code >> 8, code & 0xFF]))

    def set_mac_mode(self, on):
        self.update_head(lambda d: d.__setitem__(0, 1 if on else 0))

    def restore(self, data):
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

    def __init__(self, h):
        self.h = h

    def _xfer(self, head, data=()):
        p = [0] * self.LEN
        p[: len(head)] = head
        p[7 : 7 + len(data)] = data
        self.h.send_feature_report([self.REPORT_ID] + p)
        r = self.h.get_feature_report(self.REPORT_ID, self.LEN + 1)
        return r[1:] if r and r[0] == self.REPORT_ID else r

    def battery(self):
        return self._xfer([135, 0, 0, 1, 0, 2, 0])[7]

    def get_basic(self):
        return self._xfer([132, 0, 0, 1, 0, 128])[7:135]

    def head(self):
        return self.get_basic()[:14]

    def set_basic(self, data):
        self._xfer([4, 0, 0, 1, 0, 128], data)
        time.sleep(0.1)  # the official driver waits 100 ms after a write
        return self.get_basic() == data

    def get_color_table(self):
        # not verified: the driver reads the table at offset 0 of this reply, although its other USB reads skip a 7-byte header
        return self._xfer([138, 0, 0, 1, 0, 128, 2])[7:519]

    def set_color_table(self, data):
        if len(data) != 512:
            raise ValueError("a color table read over USB has 512 bytes")
        self._xfer([10, 0, 0, 1, 0, 0, 2], data)
        time.sleep(0.1)
        return self.get_color_table() == list(data)

    # not verified: per-key headers from the driver (0x0180 = 384 bytes); it reads the planes at offset 7
    def get_key_planes(self):
        return self._xfer([134, 0, 0, 1, 0, 128, 1])[7:385]

    def set_key_planes(self, data):
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        self._xfer([6, 0, 0, 1, 0, 128, 1], data)
        time.sleep(0.1)
        return self.get_key_planes() == list(data)


class Ble(_Device):
    VID, PID, USAGE_PAGE = 0x3554, 0xFA07, 0xFF02
    REPORT_ID, LEN = 0x13, 19
    name = "Bluetooth"
    CONNECTION = 2

    def __init__(self, h):
        self.h = h

    def _packet(self, head):
        p = [0] * self.LEN
        p[: len(head)] = head
        p[-1] = (self.REPORT_ID + sum(p[:-1])) % 256
        return p

    def _read(self, timeout_ms):
        r = self.h.read(64, timeout_ms)
        if r and r[0] == self.REPORT_ID:  # macOS prefixes the report id
            r = r[1:]
        return r

    def _frames(self, head, cmd, frames, timeout, need=None):
        """Re-ask and merge until every frame index in `need` (default: all) has been seen once
        (the firmware drops frames)."""
        p = self._packet(head)
        need = set(range(frames)) if need is None else set(need)
        got = {}
        end = time.time() + timeout
        while time.time() < end and not need <= got.keys():
            self.h.write([self.REPORT_ID] + p)
            t = time.time() + 0.9
            while time.time() < t and not need <= got.keys():
                r = self._read(30)
                if r and r[0] == cmd and r[1] == frames and r[2] < frames:
                    got[r[2]] = r[4:-1]
        return got

    def battery(self):
        got = self._frames([74, 0, 0, 0], 74, 1, 5)
        return got[0][0] if got else None

    def head(self):
        got = self._frames([68, 1, 0, 16], 68, 10, 0.1)  # frame 0 always arrives
        if 0 not in got:
            got = {0: self._frames([68, 1, 0, 16], 68, 10, 10).get(0)}
        return got[0]

    def get_basic(self):
        # The firmware drops most frames of long replies over BLE: a full read can take minutes.
        raise AulaError("full settings reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def get_color_table(self):
        raise AulaError("color table reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def set_color_table(self, data):
        """Write a color table (512 bytes, or the 490 a wireless read returns). Write only over Bluetooth."""
        if len(data) not in (490, 512):
            raise ValueError("a color table has 512 bytes (490 when read over 2.4G)")
        # Always the whole table, like the driver: the keyboard does not keep the bytes a shorter transfer leaves out.
        return self._send_frames(9, list(data[:490]) + COLOR_TABLE_TAIL if len(data) == 490 else list(data))

    def get_key_planes(self):
        raise AulaError("per-key color reads are not supported over Bluetooth; use USB or the 2.4G dongle")

    def set_key_planes(self, data):
        """Write the per-key colors (378 bytes: planes R, G, B of 126). Write only over Bluetooth."""
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        # Padded to 512 bytes (37 frames), like the driver.
        return self._send_frames(2, list(data) + [0] * 134)

    def _send_frames(self, cmd, data, first=0):
        """Write in 14-byte chunks; the keyboard echoes each frame as ack (driver's send_batch).
        With `first`, the chunks are frames first, first+1, ... of a transfer that ends with them:
        the keyboard stores only the frames sent."""
        chunks = [data[i : i + 14] for i in range(0, len(data), 14)]
        total = first + len(chunks)
        for idx, chunk in enumerate(chunks, first):
            p = self._packet([cmd, total, idx, len(chunk)] + list(chunk))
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
        return True

    def set_basic(self, data):
        if not self._send_frames(4, data):
            return False
        time.sleep(0.5)
        return self.head() == data[:14]

    def _write_head(self, head):
        # A one-frame transfer updates bytes 0-13 and leaves the rest of the block untouched.
        if not self._send_frames(4, head):
            return False
        time.sleep(0.3)
        return self.head() == head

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
        # arrive rarely, so reading them can take a minute. shortcut: after a color table or per-key write the
        # keyboard stores a stale settings block instead; a full settings write (restore()) makes this safe again.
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


class Dongle(Ble):
    """2.4G receiver: same protocol as Bluetooth, but no frame loss (a full read takes ~50 ms)."""

    PID = 0xFA09
    name = "2.4G"
    CONNECTION = 1

    # Full reads are fast here, so write whole blocks: one-frame writes depend on the last transfer received.
    _patch = _Device._patch
    _write_head = _Device._write_head

    def get_basic(self, timeout=5):
        got = self._frames([68, 1, 0, 16], 68, 10, timeout)
        return [b for i in range(10) for b in got[i]][:128] if len(got) == 10 else None

    def get_color_table(self, timeout=5):
        got = self._frames([73, 1, 0, 16], 73, 35, timeout)
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return [b for i in range(35) for b in got[i]] if len(got) == 35 else None

    def set_color_table(self, data):
        if not super().set_color_table(data):
            return False
        time.sleep(0.3)
        return self.get_color_table() == list(data[:490])

    def get_key_planes(self, timeout=5):
        got = self._frames([66, 1, 0, 0], 66, 27, timeout)
        while self._read(50):  # let the rest of the reply pass: a write sent during it is ignored
            pass
        return [b for i in range(27) for b in got[i]] if len(got) == 27 else None

    def set_key_planes(self, data):
        if not super().set_key_planes(data):
            return False
        time.sleep(0.3)
        return self.get_key_planes() == list(data)


def connect():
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
