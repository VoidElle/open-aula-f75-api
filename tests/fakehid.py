"""Fake HID devices for the tests: no keyboard needed, nothing is sent.

FakeHid records what is sent and replays queued input reports. FakeWireless and FakeUsb act like the keyboard over
the 2.4G dongle / Bluetooth and over USB: they answer reads from their memory and store writes, using the frames and
headers the library sends (see docs/protocol.md), so the high-level methods run end to end.
"""


class FakeHid:
    """Records writes and feature reports; read() returns the queued input reports."""

    def __init__(self, reports=(), feature=None):
        self.writes, self.features, self.reports, self.feature = [], [], list(reports), feature

    def write(self, data):
        self.writes.append(list(data))

    def read(self, size, timeout_ms):
        return self.reports.pop(0) if self.reports else []

    def send_feature_report(self, data):
        self.features.append(list(data))

    def get_feature_report(self, report_id, size):
        return self.feature

    def close(self):
        pass


def frame(*head):
    """A 19-byte wireless frame starting with `head`, with its checksum."""
    p = [0] * 19
    p[: len(head)] = head
    p[-1] = (0x13 + sum(p[:-1])) % 256
    return p


def settings_block():
    """A settings block as the keyboard stores it: 1000 Hz, low latency, rainbow, 2.4G, 5 min sleep."""
    d = [0] * 128
    d[1], d[3], d[9:11], d[14], d[24] = 3, 3, [0, 3], 1, 10
    for k in range(34):
        d[58 + 2 * k], d[59 + 2 * k] = 4, 0x37  # brightness 4, speed 3, built-in colors
    d[126:128] = [0x5A, 0xA5]
    return d


def memory():
    return {
        "settings": settings_block(),
        "colors": [i % 256 for i in range(512)],
        "planes": [i % 256 for i in range(378)],
        "keymap": [[(i + layer) % 256 for i in range(504)] for layer in range(3)],
        "macros": [0] * 512 * 16,
        "uuid": list((3298534883533).to_bytes(6, "big")),  # the F75
        "battery": [100, 1],  # level %, status
    }


class FakeWireless(FakeHid):
    """The keyboard behind the 2.4G dongle or over Bluetooth (report 0x13, 19-byte frames). Every frame written must
    carry a valid checksum. With prefix=True, input reports start with the report id, as on macOS.

    Like the firmware, it keeps the last write transfer of any command in one buffer: each written frame patches the
    buffer, and the frame with index total - 1 stores the whole buffer in the target region. Reads leave it alone.
    `buffer` (default: the settings block) is what the buffer holds at connect, left by an earlier session.
    With drop=True it loses most frames of each read reply, like the keyboard over Bluetooth: frame 0 always comes,
    frame i only in one reply of four, so a read completes only by re-asking and merging replies."""

    READS = {0x44: ("settings", 10), 0x49: ("colors", 35), 0x42: ("planes", 27), 0x41: ("keymap", 36),
             0x43: ("macros", 37), 0x4A: ("battery", 1), 0x05: ("uuid", 1)}
    WRITES = {4: "settings", 9: "colors", 2: "planes", 1: "keymap", 3: "macros"}

    def __init__(self, prefix=False, online=True, buffer=None, drop=False):
        super().__init__()
        self.mem, self.prefix, self.online, self.drop, self.asks = memory(), prefix, online, drop, 0
        self.buffer = list(buffer or self.mem["settings"]) + [0] * 518

    def _region(self, name, flag):
        """(bytes, base offset) of a memory region; `flag` is the layer or the macro page."""
        if name == "keymap":
            return self.mem["keymap"][flag], 0
        if name == "macros":
            return self.mem["macros"], 512 * flag
        return self.mem.get(name, []), 0

    def write(self, data):
        super().write(data)
        assert data[0] == 0x13 and len(data) == 20, data
        p = data[1:]
        assert p[-1] == (0x13 + sum(p[:-1])) % 256, f"bad checksum {p}"
        cmd, total, idx, length = p[:4]
        if cmd in self.READS:
            name, n = self.READS[cmd]
            if name not in self.mem or name == "uuid" and not self.online:  # no answer
                return
            region, base = self._region(name, length >> 4)
            self.asks += 1
            for i in range(n):
                if self.drop and i and (i + self.asks) % 4:
                    continue
                chunk = list(region[base + 14 * i : base + 14 * i + 14])
                self.reports.append(frame(cmd, n, i, 14, *chunk + [0] * (14 - len(chunk))))
        elif cmd in self.WRITES:
            chunk = p[4 : 4 + (length & 0x0F)]
            self.buffer[14 * idx : 14 * idx + len(chunk)] = chunk
            if idx == total - 1:
                region, base = self._region(self.WRITES[cmd], length >> 4)
                n = min(512, len(region) - base)  # padding past the region is dropped
                region[base : base + n] = self.buffer[:n]
            self.reports.append(list(p))  # the keyboard echoes each frame
        elif cmd == 6:
            self.reports.append(frame(6, 1, 0, 0))

    def read(self, size, timeout_ms):
        r = super().read(size, timeout_ms)
        return [0x13] + r if r and self.prefix else r

    def frames(self, cmd):
        """The frames written with `cmd` (without the report id)."""
        return [w[1:] for w in self.writes if w[1] == cmd]


class FakeUsb(FakeHid):
    """The keyboard over USB: feature report 6, 7-byte header + data, as Usb._xfer sends it. Like the keyboard, a read
    reply is the report id, the request header, then only the bytes asked for (header bytes 5-6, LE, at most 512);
    a write leaves the reply as it was (no echo)."""

    def __init__(self):
        super().__init__()
        self.mem = memory()

    def send_feature_report(self, data):
        super().send_feature_report(data)
        assert data[0] == 6 and len(data) == 520, data[:8]
        p, m = data[1:], self.mem
        reads = {0x84: lambda: m["settings"], 0x8A: lambda: m["colors"], 0x86: lambda: m["planes"],
                 0x83: lambda: m["keymap"][p[1]], 0x85: lambda: m["macros"][512 * p[4] : 512 * p[4] + 512],
                 0x87: lambda: m.get("battery"), 0x82: lambda: m["uuid"]}
        writes = {0x04: ("settings", 128), 0x0A: ("colors", 512), 0x06: ("planes", 378)}
        if p[0] in reads:
            n, reply = min(p[5] | p[6] << 8, 512), reads[p[0]]()
            self.feature = None if reply is None else [6] + p[:7] + list(reply)[:n] + [0] * (n - len(reply[:n]))
        elif p[0] in writes:
            name, n = writes[p[0]]
            m[name] = p[7 : 7 + n]
        elif p[0] == 0x03:
            m["keymap"][p[1]] = p[7:511]
        elif p[0] == 0x05:
            m["macros"][512 * p[4] : 512 * p[4] + 512] = p[7:519]
