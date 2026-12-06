"""Open AULA F75 API: read and change AULA F75 settings over USB, 2.4G or Bluetooth
(protocol taken from the official AULA web driver).

USB  (0x258A:0x010C, "kb_by_v2_wired"):    feature report 6, 519-byte payload = 7-byte header + data.
2.4G (0x3554:0xFA09, "kb_by_v2_wireless"): same framing as BLE below, without frame loss.
BLE  (0x3554:0xFA07, "kb_by_v2_wireless"): report 0x13, 19 bytes = [cmd, total, index, len, 14 data, checksum],
     checksum = (0x13 + sum(bytes[0:18])) % 256. The firmware drops most frames of long replies over BLE,
     so full reads are not supported over BLE: only the first 14 bytes are read and written there.

Settings block (128 bytes, same layout on both): [0]=mac_mode [1]=polling [3]=low_latency(3/1)
[9:11]=light_mode [14]=connection (0 USB, 1 2.4G, 2 BLE) [15]=win_lock [24]=sleep_level [58+2k]=bright,speed of light mode k+1 (34 modes),
[126:128]=0x5A 0xA5.
"""
import ctypes
import sys
import time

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
        """Fast status: connection, battery, mac mode, polling level and light effect."""
        h = self.head()
        if h is None:
            raise AulaError("could not read settings")
        return {
            "connection": self.name,
            "battery": self.battery(),
            "mac_mode": h[0] == 1,
            "polling": h[1],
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

    def _frames(self, head, cmd, frames, timeout):
        """Re-ask and merge until every frame index has been seen once (the firmware drops frames)."""
        p = self._packet(head)
        got = {}
        end = time.time() + timeout
        while time.time() < end and len(got) < frames:
            self.h.write([self.REPORT_ID] + p)
            t = time.time() + 0.9
            while time.time() < t and len(got) < frames:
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

    def _send_frames(self, cmd, data):
        """Write in 14-byte chunks; the keyboard echoes each frame as ack (driver's send_batch)."""
        chunks = [data[i : i + 14] for i in range(0, len(data), 14)]
        for idx, chunk in enumerate(chunks):
            p = self._packet([cmd, len(chunks), idx, len(chunk)] + list(chunk))
            for _ in range(10):
                self.h.write([self.REPORT_ID] + p)
                end = time.time() + 1.5
                ok = False
                while time.time() < end:
                    r = self._read(50)
                    if r and r[0] == cmd and r[1] == len(chunks) and r[2] == idx:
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


class Dongle(Ble):
    """2.4G receiver: same protocol as Bluetooth, but no frame loss (a full read takes ~50 ms)."""

    PID = 0xFA09
    name = "2.4G"
    CONNECTION = 1

    def get_basic(self, timeout=5):
        got = self._frames([68, 1, 0, 16], 68, 10, timeout)
        return [b for i in range(10) for b in got[i]][:128] if len(got) == 10 else None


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
