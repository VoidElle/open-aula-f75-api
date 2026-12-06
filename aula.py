#!/usr/bin/env python3
"""Open AULA F75 API: read and change AULA F75 settings over USB or Bluetooth, plus a small CLI
(protocol taken from the official AULA web driver).

USB  (0x258A:0x010C, "kb_by_v2_wired"):    feature report 6, 519-byte payload = 7-byte header + data.
BLE  (0x3554:0xFA07, "kb_by_v2_wireless"): report 0x13, 19 bytes = [cmd, total, index, len, 14 data, checksum],
     checksum = (0x13 + sum(bytes[0:18])) % 256. The firmware drops most frames of long replies over BLE,
     so full reads are slow (~1 min); USB is preferred whenever the cable is plugged in.

Settings block (128 bytes, same layout on both): [0]=mac_mode [1]=polling [3]=low_latency(3/1)
[9:11]=light_mode [15]=win_lock [24]=sleep_level [58+2k]=bright,speed of light mode k+1 (34 modes),
[126:128]=0x5A 0xA5.
"""
import ctypes
import json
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


class Usb:
    VID, PID, USAGE_PAGE = 0x258A, 0x010C, 0xFF00
    REPORT_ID, LEN = 6, 519
    name = "USB"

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


class Ble:
    VID, PID, USAGE_PAGE = 0x3554, 0xFA07, 0xFF02
    REPORT_ID, LEN = 0x13, 19
    name = "Bluetooth"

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

    def get_basic(self, timeout=120):
        got = self._frames([68, 1, 0, 16], 68, 10, timeout)
        return [b for i in range(10) for b in got[i]][:128] if len(got) == 10 else None

    def set_basic(self, data):
        """Write in 14-byte chunks; the keyboard echoes each frame as ack (driver's send_batch)."""
        chunks = [data[i : i + 14] for i in range(0, len(data), 14)]
        for idx, chunk in enumerate(chunks):
            p = self._packet([4, len(chunks), idx, len(chunk)] + list(chunk))
            for _ in range(10):
                self.h.write([self.REPORT_ID] + p)
                end = time.time() + 1.5
                ok = False
                while time.time() < end:
                    r = self._read(50)
                    if r and r[0] == 4 and r[1] == len(chunks) and r[2] == idx:
                        ok = r[: self.LEN] == p
                        break
                if ok:
                    break
                time.sleep(0.03)
            else:
                return False
        time.sleep(0.5)
        return self.head() == data[:14]


def connect():
    for cls in (Usb, Ble):
        h = _open(cls.VID, cls.PID, cls.USAGE_PAGE)
        if h:
            return cls(h)
    sys.exit("AULA F75 not found (USB or Bluetooth)")


# Effects the official driver offers for the F75 (other codes are accepted but stay dark).
EFFECTS = {
    0: "off", 1: "always on", 2: "breathing", 3: "rainbow", 4: "reactive burst", 5: "rain",
    7: "ripple", 8: "starry", 10: "continuous flow", 11: "go with the flow", 12: "shadow",
    13: "sine wave", 15: "windmill", 16: "waterfall", 17: "blooming flowers", 277: "custom (per key)",
}


def valid(data):
    return isinstance(data, list) and len(data) == 128 and data[126:128] == [0x5A, 0xA5]


USAGE = """usage: aula.py <command>
  info                 connection, battery, mac mode, polling, light mode
  backup [file]        save the settings block (default backup_config.json)
  restore [file]       write a saved settings block back
  light list           list lighting effects
  light <code>         set lighting effect
  mac on|off           macOS key layout"""


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(USAGE)
    cmd = args[0]
    path = args[1] if cmd in ("backup", "restore") and len(args) > 1 else "backup_config.json"

    if cmd == "light" and len(args) == 2 and args[1] == "list":
        for code, name in EFFECTS.items():
            print(f"{code:4d}  {name}")
        return
    if cmd == "light" and not (len(args) == 2 and args[1].isdigit() and int(args[1]) in EFFECTS):
        sys.exit(USAGE + "\n\nvalid effect codes: " + " ".join(map(str, EFFECTS)))
    if cmd == "mac" and not (len(args) == 2 and args[1] in ("on", "off")):
        sys.exit(USAGE)
    if cmd not in ("info", "backup", "restore", "light", "mac"):
        sys.exit(USAGE)

    dev = connect()
    try:
        if cmd == "info":
            h = dev.head()
            print(f"connection: {dev.name}  battery: {dev.battery()}%")
            print(f"mac mode: {'on' if h[0] == 1 else 'off'}  polling: {h[1]}  light mode: {h[9] * 256 + h[10]} ({EFFECTS.get(h[9] * 256 + h[10], '?')})")
            return

        if dev.name != "USB":
            print("reading settings over Bluetooth (slow, up to ~2 min)...")
        if cmd == "restore":
            data = json.load(open(path))["basic"]
        else:
            data = dev.get_basic()
            if not valid(data):
                sys.exit("could not read settings")
        if cmd == "backup":
            json.dump({"basic": data}, open(path, "w"))
            print("saved", path)
            return
        if cmd == "light":
            m = int(args[1])
            data[9:11] = [m >> 8, m & 0xFF]
        elif cmd == "mac":
            data[0] = 1 if args[1] == "on" else 0
        if not valid(data):
            sys.exit("refusing to write a malformed settings block")
        print("ok" if dev.set_basic(data) else "write failed or read-back differs")
    finally:
        dev.h.close()


if __name__ == "__main__":
    main()
