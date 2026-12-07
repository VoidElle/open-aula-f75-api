"""Macro keys and the macro table: encoding, decoding and page writes."""
from collections.abc import Sequence

from ._helpers import _bytes
from .constants import MACRO_MAX_EVENTS, MACRO_PAGES
from ..errors import AulaError, _check
from .keys import _USAGES, KEYCODES, MODIFIERS
from .models import Macro, MacroEvent


# Macro event: [kind | 0x80 if up | delay bits 16-19, delay bits 8-15, delay bits 0-7, code], from the driver.
# Kinds: 0x00 key (HID usage), 0x10 modifier (usage 0xE0-0xE7), 0x20 mouse button (bit mask).
_MACRO_KINDS = {
    0x00: _USAGES, 0x10: {n: 0xE0 + i for i, n in enumerate(MODIFIERS)},
    0x20: {n: 1 << (KEYCODES[n] >> 16 & 0xFF) - 1 for n in KEYCODES if n.startswith("MOUSE_")},
}


def _macro_event(key, action, delay):
    kind = next((k for k, names in _MACRO_KINDS.items() if key in names), None)
    if kind is None:
        raise ValueError(f"unknown macro key {key!r}; valid: keys and modifiers of KEYCODES, MOUSE_* buttons")
    up = {"down": 0, "up": 0x80}[_check(action, ("down", "up"), "macro action")]
    if not isinstance(delay, int) or not 0 <= delay < 1 << 20:
        raise ValueError(f"invalid macro delay {delay!r}; expected 0-1048575 ms")
    return [kind | up | delay >> 16, delay >> 8 & 0xFF, delay & 0xFF, _MACRO_KINDS[kind][key]]


def encode_macros(macros: Sequence[tuple[str, Sequence[MacroEvent]]]) -> list[int]:
    """Macro table bytes of [(name, [(key, "down" or "up", delay_ms), ...]), ...]; macro k plays from slot k.
    The delay is the pause after the event, as the driver records it. Keys: KEYCODES keys and modifiers, MOUSE_*."""
    if len(macros) > 256:
        raise ValueError("at most 256 macros (slots 0-255)")
    bodies = []
    for name, events in macros:
        raw = list(name.encode())
        if len(raw) > 255 or len(events) > MACRO_MAX_EVENTS:
            raise ValueError(f"macro {name!r}: name up to 255 bytes, up to {MACRO_MAX_EVENTS} events")
        bodies.append([len(raw)] + raw + [b for e in events for b in _macro_event(*e)])
    table, offset = [], 4 * len(bodies)
    for body in bodies:
        table += [offset & 0xFF, offset >> 8, len(body) & 0xFF, len(body) >> 8]
        offset += len(body)
    table += [b for body in bodies for b in body]
    if len(table) > 512 * MACRO_PAGES:
        raise ValueError(f"the macro table has {len(table)} bytes; at most {512 * MACRO_PAGES}")
    return table


def _macro_entries(data):
    """(offset, length) of each macro the table header lists: [] for an empty table (first offset below 4), None
    while the header runs past the bytes read so far. Raises AulaError for a header no table can have (at most 256
    macros, the first offset 4 * their number, every macro after the header and within MACRO_PAGES pages)."""
    first = data[0] | data[1] << 8 if len(data) >= 2 else 0
    n = first // 4
    if n == 0:
        return []
    if first % 4 or n > 256:
        raise AulaError(f"invalid macro table header: first offset {first}")
    if 4 * n > len(data):
        return None
    entries = [(data[4 * i] | data[4 * i + 1] << 8, data[4 * i + 2] | data[4 * i + 3] << 8) for i in range(n)]
    if any(o < first or o + size > 512 * MACRO_PAGES for o, size in entries):
        raise AulaError("invalid macro table header: a macro lies outside the table")
    return entries


def decode_macros(data: Sequence[int]) -> list[Macro]:
    """Inverse of encode_macros(): [(name, [(key, action, delay_ms), ...]), ...]. Unknown codes are shown as hex.
    Raises AulaError for a table whose header is invalid or lists macros past the end of `data`."""
    names = {k: {c: n for n, c in codes.items()} for k, codes in _MACRO_KINDS.items()}
    entries = _macro_entries(data)
    if entries is None or any(o + size > len(data) for o, size in entries):
        raise AulaError("the macro table ends before the macros its header lists")
    macros = []
    for o, size in entries:
        body = data[o : o + size] or [0]
        events = []
        for i in range(1 + body[0], len(body) - 3, 4):
            b0, hi, lo, code = body[i : i + 4]
            key = names.get(b0 & 0x70, {}).get(code, f"0x{b0 & 0x70:02X}:{code:02X}")
            events.append((key, "up" if b0 & 0x80 else "down", (b0 & 0x0F) << 16 | hi << 8 | lo))
        macros.append((bytes(body[1 : 1 + body[0]]).decode(errors="replace"), events))
    return macros


def _macro_complete(data):
    """True once the pages read so far hold every macro the table header lists, or page 0 holds an invalid header
    (the read stops there and decode_macros() refuses it)."""
    if not data:
        return False
    try:
        entries = _macro_entries(data)
    except AulaError:
        return True
    return entries is not None and max((o + n for o, n in entries), default=0) <= len(data)


def _macro_pages(data):
    """The table padded with zeros to whole 512-byte pages (at least one, so [] clears the table)."""
    if len(data) > 512 * MACRO_PAGES:
        raise ValueError(f"the macro table has at most {512 * MACRO_PAGES} bytes")
    data = _bytes(data) + [0] * (-len(data) % 512 if data else 512)
    return [data[i : i + 512] for i in range(0, len(data), 512)]


def _macro_writes(pages):
    """(page number, bytes) in the order to write them. Page 0 holds the header, so writing it first and failing on a
    later page would leave the new header over old pages. The logs do not show that the firmware accepts pages out of
    order, so the order stays 0..n-1: an all-zero page 0 (an empty table) first, then pages 1..n-1, then the real page
    0. A write that fails partway leaves the old table (failure on the first write) or an empty one, never a mix."""
    if len(pages) == 1:
        return [(0, pages[0])]
    return [(0, [0] * 512)] + [(i, pages[i]) for i in range(1, len(pages))] + [(0, pages[0])]
