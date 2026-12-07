"""USB (wired) connection to the Aula F75."""

import time
from collections.abc import Sequence

from ..core._helpers import _bytes, _keymap_data
from ..core.constants import COLOR_TABLE_TAIL, LAYERS
from .device import _Device
from ..errors import AulaError, _check
from ..core.macros import _macro_complete, _macro_pages, _macro_writes
from ..core.models import valid


class Usb(_Device):
    VID, PID, USAGE_PAGE = 0x258A, 0x010C, 0xFF00
    REPORT_ID, LEN = 6, 519
    name = "USB"
    CONNECTION = 0  # settings byte 14

    def _xfer(self, head, data=()):
        if not head[0] & 0x80:
            self._check_model()
        p = [0] * self.LEN
        p[: len(head)] = head
        p[7 : 7 + len(data)] = data
        try:
            self.h.send_feature_report([self.REPORT_ID] + p)
            if not head[0] & 0x80:  # writes get no echo (verified): they are checked by reading back
                return []
            r = self.h.get_feature_report(self.REPORT_ID, self.LEN + 1)
        except OSError as e:  # hidapi raises OSError when the keyboard is gone
            raise AulaError(f"USB transfer of command 0x{head[0]:02X} failed: {e}") from e
        # a read reply echoes the 7-byte header, then only the data asked for (header bytes 5-6, LE, at most 512)
        n = min(p[5] | p[6] << 8, self.LEN - 7)
        if not r or len(r) < 8 + n or r[0] != self.REPORT_ID or list(r[1:8]) != p[:7]:
            raise AulaError(f"no valid USB reply to command 0x{head[0]:02X}")
        return list(r[1:])

    def _get(self, head, size):
        """`size` bytes from offset 7 of a read reply, or None without a valid reply (as over wireless)."""
        try:
            return self._xfer(head)[7 : 7 + size]
        except AulaError:
            return None

    def uuid(self, timeout: float | None = None) -> int | None:
        """The device UUID (F75_UUID on the F75), or None if the keyboard does not answer: cmd 0x82, 6 bytes big
        endian at offset 7, as the driver reads it. `timeout` is ignored (USB answers at once)."""
        r = self._get([130, 1, 0, 1, 0, 6, 0], 6)
        return None if r is None else int.from_bytes(bytes(r), "big")

    def battery_status(self) -> tuple[int | None, int | None]:
        """(battery level in %, status byte), or (None, None) if the keyboard does not answer."""
        r = self._get([135, 0, 0, 1, 0, 2, 0], 2)
        return (r[0], r[1]) if r else (None, None)

    def _factory_reset(self, mode):
        # Header from the driver, mode in byte 1; it sends the report and reads no answer, so it is not verified.
        p = [0] * self.LEN
        p[:7] = [0x11, mode, 0, 1, 0, 1, 0]
        self.h.send_feature_report([self.REPORT_ID] + p)
        return True

    # The getters take `timeout` like the wireless ones, so the same call works on every connection; USB ignores it.
    def get_basic(self, timeout: float | None = None) -> list[int] | None:
        return self._get([132, 0, 0, 1, 0, 128], 128)

    def head(self) -> list[int] | None:
        data = self.get_basic()
        return None if data is None else data[:14]

    def set_basic(self, data: Sequence[int]) -> bool:
        if not valid(data):
            raise AulaError("refusing to write a malformed settings block")
        self._xfer([4, 0, 0, 1, 0, 128], data)
        time.sleep(0.1)  # the official driver waits 100 ms after a write
        return self.get_basic() == list(data)

    # The whole 512-byte table sits at offset 7 of the read reply (verified against the 2.4G read) and of the write,
    # as the driver's set_light_color writes it; the driver's USB read takes it 7 bytes early, a driver bug.
    def get_color_table(self, timeout: float | None = None) -> list[int] | None:
        return self._get([138, 0, 0, 1, 0, 128, 2], 512)

    def set_color_table(self, data: Sequence[int]) -> bool:
        if len(data) not in (490, 512):
            raise ValueError("a color table has 512 bytes (490 when read over 2.4G)")
        data = _bytes(data[:490]) + COLOR_TABLE_TAIL if len(data) == 490 else _bytes(data)
        self._xfer([10, 0, 0, 1, 0, 0, 2], data)
        time.sleep(0.1)
        return self.get_color_table() == data

    def get_key_planes(self, timeout: float | None = None) -> list[int] | None:
        return self._get([134, 0, 0, 1, 0, 128, 1], 378)

    def set_key_planes(self, data: Sequence[int]) -> bool:
        if len(data) != 378:
            raise ValueError("per-key colors are 378 bytes (3 planes of 126)")
        data = _bytes(data)
        self._xfer([6, 0, 0, 1, 0, 128, 1], data)
        time.sleep(0.1)
        return self.get_key_planes() == data

    def get_keymap(self, layer: int, timeout: float | None = None) -> list[int] | None:
        return self._get([131, _check(layer, LAYERS, "layer"), 0, 1, 0, 248, 1], 504)

    def set_keymap(self, layer: int, data: Sequence[int]) -> bool:
        data = _keymap_data(layer, data)
        # declares 504 bytes (F8 01) and sends 512, ending with 5A A5, like the driver (verified on the keyboard)
        self._xfer([3, _check(layer, LAYERS, "layer"), 0, 1, 0, 248, 1], data)
        time.sleep(0.1)
        return self.get_keymap(layer) == data[:504]

    def get_macro_table(self, timeout: float | None = None) -> list[int] | None:
        """The macro table in whole 512-byte pages: cmd 0x85 (not used by the driver), the page in header byte 4."""
        data = []
        while not _macro_complete(data):
            page = self._get([133, 0, 0, 1, len(data) // 512, 0, 2], 512)
            if page is None:
                return None
            data += page
        return data

    def set_macro_table(self, data: Sequence[int]) -> bool:
        """Write the macro table (encode_macros()) in 512-byte pages and read it back. Header from the driver,
        [5, 0, 0, pages, page, length (16-bit LE)]."""
        pages = _macro_pages(data)
        for i, page in _macro_writes(pages):
            self._xfer([5, 0, 0, len(pages), i, 0, 2], page)
        time.sleep(0.1)
        return self.get_macro_table() == [b for p in pages for b in p]
