"""Bluetooth and 2.4G receiver connections to the Aula F75."""

import time
from collections import deque
from collections.abc import Sequence

import hid

from ..core._helpers import _bytes, _keymap_data
from ..core.constants import COLOR_TABLE_TAIL, LAYERS
from .device import _Device
from ..errors import AulaError, _check
from ..core.macros import _macro_complete, _macro_pages, _macro_writes
from ..core.models import valid


class Ble(_Device):
    VID, PID, USAGE_PAGE = 0x3554, 0xFA07, 0xFF02
    REPORT_ID, LEN = 0x13, 19
    name = "Bluetooth"
    CONNECTION = 2
    # Seconds a full read keeps re-asking: over Bluetooth the firmware drops most frames of long replies, so a read
    # merges the frames of many replies and takes from seconds to minutes.
    TIMEOUT = 600

    def __init__(self, h: hid.device, check_model: bool = True) -> None:
        super().__init__(h, check_model)
        self._notes = deque(maxlen=64)  # unsolicited 0x0A frames seen by any read, for notification()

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

    def _frames(self, head, cmd, frames, timeout=None, need=None):
        """Re-ask and merge until every frame index in `need` (default: all) has been seen once
        (the firmware drops frames). `timeout` in seconds, None for TIMEOUT."""
        p = self._packet(head)
        need = set(range(frames)) if need is None else set(need)
        got, last = {}, None
        reply = 0.15 + 0.004 * frames  # seconds a reply lasts after its request (measured over Bluetooth)
        while self._read(1):  # drop late frames of an earlier reply (another layer or page) before asking
            pass
        end = time.time() + (self.TIMEOUT if timeout is None else timeout)
        while time.time() < end and not need <= got.keys():
            self.h.write([self.REPORT_ID] + p)
            # Over Bluetooth a reply ends ~40 ms + 4 ms per frame after the request, and only about one frame in four
            # survives, the phase changing with each request: re-asking right after the reply (not during it, which
            # measured slower) read the settings block in 23 s on average instead of 57 s with a 0.9 s interval.
            t = min(time.time() + reply, end)
            while time.time() < t and not need <= got.keys():
                r = self._read(30)
                # The checksum rejects corrupt frames (real replies carry it, as writes do). No keymap or macro reply
                # was logged, so whether its length byte echoes the layer or page is unknown: a late frame of an
                # earlier reply cannot be told apart here, and the drains before the request and after the read
                # remove them.
                if (r and len(r) >= self.LEN and r[0] == cmd and r[1] == frames and r[2] < frames
                        and r[18] == (self.REPORT_ID + sum(r[:18])) % 256):
                    got[r[2]] = r[4:18]
                    last = r[2]
        # Let the rest of the reply pass: a write sent during it is ignored, and its late frames would fill gaps of the
        # next read (another layer or page). Frames come in order, so once the last one came the reply is over and
        # 50 ms of silence is enough (every 2.4G read); otherwise wait for a silent window as long as a reply.
        quiet = 0.05 if last == frames - 1 else reply
        t = time.time() + quiet
        while time.time() < t:
            r = self._read(10)
            if r:
                quiet = 0.05 if r[0] == cmd and r[2] == frames - 1 else quiet
                t = time.time() + quiet
        return got

    def uuid(self, timeout: float | None = None) -> int | None:
        """The device UUID (F75_UUID on the F75), or None if the keyboard does not answer within `timeout` seconds
        (default 5): cmd 0x05, one frame."""
        got = self._frames([5, 1, 0, 0], 5, 1, 5 if timeout is None else timeout)
        return int.from_bytes(bytes(got[0][:6]), "big") if got else None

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
        """Bytes 0-13 of the settings block (frame 0 only, which almost always arrives at once): fast over Bluetooth."""
        return self._frames([68, 1, 0, 16], 68, 10, 10, [0]).get(0)

    def get_basic(self, timeout: float | None = None) -> list[int] | None:
        got = self._frames([68, 1, 0, 16], 68, 10, timeout)
        return [b for i in range(10) for b in got[i]][:128] if len(got) == 10 else None

    def set_basic(self, data: Sequence[int]) -> bool:
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        if not self._send_frames(4, data):
            return False
        time.sleep(0.5)
        return self.get_basic() == list(data)

    def get_color_table(self, timeout: float | None = None) -> list[int] | None:
        got = self._frames([73, 1, 0, 16], 73, 35, timeout)
        return [b for i in range(35) for b in got[i]] if len(got) == 35 else None

    def set_color_table(self, data: Sequence[int]) -> bool:
        """Write a color table (512 bytes, or the 490 a wireless read returns) and read it back."""
        if len(data) not in (490, 512):
            raise ValueError("a color table has 512 bytes (490 when read over 2.4G)")
        # Always the whole table, like the driver: the keyboard does not keep the bytes a shorter transfer leaves out.
        data = _bytes(data[:490]) + COLOR_TABLE_TAIL if len(data) == 490 else _bytes(data)
        if not self._send_frames(9, data):
            return False
        time.sleep(0.3)
        return self.get_color_table() == data[:490]

    def get_key_planes(self, timeout: float | None = None) -> list[int] | None:
        got = self._frames([66, 1, 0, 0], 66, 27, timeout)
        return [b for i in range(27) for b in got[i]] if len(got) == 27 else None

    def set_key_planes(self, data: Sequence[int]) -> bool:
        """Write the per-key colors (378 bytes: planes R, G, B of 126) and read them back."""
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        # Padded to 512 bytes (37 frames), like the driver.
        if not self._send_frames(2, _bytes(data) + [0] * 134):
            return False
        time.sleep(0.3)
        return self.get_key_planes() == list(data)

    def get_keymap(self, layer: int, timeout: float | None = None) -> list[int] | None:
        got = self._frames([65, 1, 0, _check(layer, LAYERS, "layer") << 4], 65, 36, timeout)
        return [b for i in range(36) for b in got[i]] if len(got) == 36 else None

    def set_keymap(self, layer: int, data: Sequence[int]) -> bool:
        """Write a keymap layer (504 bytes, or 512 with the end marker) and read it back."""
        if not self._send_frames(1, _keymap_data(layer, data), flag=_check(layer, LAYERS, "layer")):
            return False
        time.sleep(0.3)
        return self.get_keymap(layer) == list(data[:504])

    def get_macro_table(self, timeout: float | None = None) -> list[int] | None:
        """The macro table in whole 512-byte pages (0x43, not used by the driver: 37 frames per page).
        `timeout` applies to each page."""
        data = []
        while not _macro_complete(data):
            got = self._frames([67, 1, 0, len(data) // 512 << 4], 67, 37, timeout)
            if len(got) != 37:
                return None
            data += [b for i in range(37) for b in got[i]][:512]
        return data

    def set_macro_table(self, data: Sequence[int]) -> bool:
        """Write the macro table (encode_macros()) in 512-byte pages, the page number in the length byte's flag,
        and read it back."""
        pages = _macro_pages(data)
        if not all(self._send_frames(3, page, flag=i) for i, page in _macro_writes(pages)):
            return False
        time.sleep(0.3)
        return self.get_macro_table() == [b for p in pages for b in p]

    def _send_frames(self, cmd, data, flag=0):
        """Write in 14-byte chunks; the keyboard echoes each frame as ack (driver's send_batch).
        `flag` goes in the high nibble of the length byte (the layer or the macro page)."""
        self._check_model()
        chunks = [data[i : i + 14] for i in range(0, len(data), 14)]
        for idx, chunk in enumerate(chunks):
            p = self._packet([cmd, len(chunks), idx, len(chunk) | flag << 4] + list(chunk))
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


class Dongle(Ble):
    """2.4G receiver: same protocol as Bluetooth, but no frame loss (a full read takes ~50 ms)."""

    PID = 0xFA09
    name = "2.4G"
    CONNECTION = 1
    TIMEOUT = 5
