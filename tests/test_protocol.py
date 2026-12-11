"""Framing, settings, colors, per-key planes, keymap and macros against fake keyboards (tests/fakehid.py).

Run: .venv/bin/python -m pytest
"""
import copy
import time

import pytest
from fakehid import FakeHid, FakeUsb, FakeWireless, frame, settings_block

import open_aula_f75_api as aula


def usb():
    return aula.Usb(FakeUsb())


def dongle():
    return aula.Dongle(FakeWireless())


def ble():
    return aula.Ble(FakeWireless(drop=True))  # loses most frames of each reply, like the keyboard over Bluetooth


def changed(before, after):
    return {i: b for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b}


# Framing


def test_packet_checksum():
    p = aula.Ble(FakeHid())._packet([0x44, 1, 0, 0x10])
    assert len(p) == 19 and p[:4] == [0x44, 1, 0, 0x10] and p[-1] == (0x13 + 0x44 + 1 + 0x10) % 256
    assert p == frame(0x44, 1, 0, 0x10)


def test_reads_strip_the_report_id_prefix():
    kb = aula.Dongle(FakeWireless(prefix=True))  # macOS prefixes input reports with 0x13
    assert kb.get_basic() == settings_block()


def test_usb_header_and_size():
    kb = usb()
    kb.get_basic()
    assert len(kb.h.features[0]) == 520 and kb.h.features[0][:7] == [6, 0x84, 0, 0, 1, 0, 0x80]


def test_head_asks_only_for_frame_0():
    kb = aula.Ble(FakeHid())
    kb.h.write = lambda data: kb.h.reports.append(frame(0x44, 10, 0, 14, *range(14)))  # frames 1-9 lost
    assert kb.head() == list(range(14))


def test_frames_honours_its_timeout(monkeypatch):
    clock = iter(range(1000))
    monkeypatch.setattr(time, "time", lambda: next(clock) / 10)  # 0.1 s per call
    kb = aula.Ble(FakeHid())
    assert kb._frames([0x44, 1, 0, 16], 0x44, 10, 1) == {} and next(clock) < 30


def test_reads_drop_late_frames_of_an_earlier_reply():
    kb = dongle()
    kb.h.reports += [frame(0x41, 36, i, 14, *[0xEE] * 14) for i in range(30, 36)]  # the tail of another layer
    assert kb.get_keymap(0) == kb.h.mem["keymap"][0]


def test_reads_wait_out_the_previous_reply():
    # Layer 1 is read in two requests; frames 21-35 of the second reply come after a pause (1 ms per empty read),
    # longer than 50 ms but shorter than a reply. They must not fill the next read, of layer 0.
    kb, asks = dongle(), []
    write = kb.h.write

    def late_tail(data):
        write(data)
        if data[1] == 0x41 and data[4] == 0x10:
            asks.append(data)
            reply = kb.h.reports[-36:]
            kb.h.reports[-36:] = reply[:20] + reply[21:] if len(asks) == 1 else reply[:21] + [[]] * 100 + reply[21:]

    kb.h.write = late_tail
    assert kb.get_keymap(1) == kb.h.mem["keymap"][1] and len(asks) == 2
    assert kb.get_keymap(0) == kb.h.mem["keymap"][0]


def test_reads_ignore_frames_with_a_bad_checksum():
    kb = aula.Ble(FakeHid())
    bad = frame(0x44, 10, 0, 14, *[0xEE] * 14)
    bad[-1] ^= 1
    kb.h.write = lambda data: kb.h.reports.extend([bad, frame(0x44, 10, 0, 14, *range(14))])
    assert kb.head() == list(range(14))


@pytest.mark.parametrize("make", [dongle, ble])
def test_timeout_0_is_not_the_default(make, monkeypatch):
    clock = iter(range(10**6))
    monkeypatch.setattr(time, "time", lambda: next(clock) / 1000)  # 1 ms per call
    kb = make()
    kb.h.mem.pop("settings")  # the keyboard does not answer
    assert kb.get_basic(timeout=0) is None and next(clock) < 1000


def test_connect_order(monkeypatch):
    devices = {aula.Dongle.PID: FakeWireless(online=False), aula.Ble.PID: FakeWireless()}
    monkeypatch.setattr(aula, "_open", lambda vid, pid, page: devices.get(pid) if vid == 0x3554 else None)
    assert isinstance(aula.connect(), aula.Ble)  # the dongle answers nothing when the keyboard is off
    devices[aula.Dongle.PID].online = True
    assert isinstance(aula.connect(), aula.Dongle)
    devices.clear()
    with pytest.raises(aula.AulaError):
        aula.connect()



def test_connect_reports_a_device_it_cannot_open(monkeypatch):
    class Refused:
        def open_path(self, path):
            raise OSError("open failed")

    monkeypatch.setattr(aula.hid, "enumerate", lambda vid, pid: [{"usage_page": aula.Usb.USAGE_PAGE, "path": b"x"}]
                        if pid == aula.Usb.PID else [])
    monkeypatch.setattr(aula.hid, "device", Refused)
    with pytest.raises(aula.AulaError, match="could not open"):
        aula.connect()


# Settings


def test_settings_parse():
    s = aula.Settings.from_block(settings_block())
    assert (s.mac_mode, s.polling_rate, s.low_latency, s.light_effect, s.win_lock, s.sleep_timer) == (
        False, 1000, True, aula.Effect.RAINBOW, False, 300)
    assert set(s.effects) == set(aula.EFFECTS) - {0, 277}
    assert s.effects[1] == aula.EffectSettings(brightness=4, speed=3, color_flag=7)
    d = settings_block()
    d[1], d[24] = 9, 7
    assert aula.Settings.from_block(d).polling_rate is None and aula.Settings.from_block(d).sleep_timer is None


def test_settings_apply_writes_only_changed_fields():
    d = settings_block()
    d[24] = 7  # outside the driver's list: kept as is while unchanged
    s = aula.Settings.from_block(d)
    s.polling_rate, s.mac_mode, s.effects[2].speed, s.effects[5].color_flag = 250, True, 1, 0
    before = list(d)
    s.apply(d)
    assert changed(before, d) == {0: 1, 1: 1, 61: 0x17, 67: 0x30}
    s.polling_rate = 300
    with pytest.raises(ValueError):
        s.apply(d)


SETTERS = [
    (lambda kb: kb.set_polling_rate(500), {1: 2}),
    (lambda kb: kb.set_low_latency(False), {3: 1}),
    (lambda kb: kb.set_win_lock(True), {15: 1}),
    (lambda kb: kb.set_sleep_timer(0), {24: 0}),
    (lambda kb: kb.set_effect_brightness(aula.Effect.RAINBOW, 2), {62: 2}),
    (lambda kb: kb.set_effect_brightness(aula.Effect.RAINBOW, 9), {62: 9}),
    (lambda kb: kb.set_effect_brightness(aula.Effect.RAINBOW, 0), {62: 0}),
    (lambda kb: kb.set_effect_speed(3, 1), {63: 0x17}),
    (lambda kb: kb.set_effect_multicolor(3, False), {63: 0x30}),
    (lambda kb: kb.set_light_effect(aula.Effect.CUSTOM), {9: 1, 10: 0x15}),
    (lambda kb: kb.set_light_effect(16), {10: 16}),
    (lambda kb: kb.set_mac_mode(True), {0: 1}),
]


@pytest.mark.parametrize("make", [usb, dongle, ble])
@pytest.mark.parametrize("setter, expected", SETTERS)
def test_setter_bytes(make, setter, expected):
    kb = make()
    before = list(kb.h.mem["settings"])
    setter(kb)
    assert changed(before, kb.h.mem["settings"]) == expected


@pytest.mark.parametrize("setter", [
    lambda kb: kb.set_polling_rate(125), lambda kb: kb.set_sleep_timer(45), lambda kb: kb.set_light_effect(6),
    lambda kb: kb.set_effect_brightness(1, 10), lambda kb: kb.set_effect_speed(0, 1),
])
def test_setters_refuse_invalid_values(setter):
    kb = dongle()
    with pytest.raises(ValueError):
        setter(kb)
    assert not kb.h.frames(4)


def test_set_settings():
    kb = usb()
    s = kb.settings()
    s.sleep_timer, s.win_lock = 600, True
    kb.set_settings(s)
    assert changed(settings_block(), kb.h.mem["settings"]) == {15: 1, 24: 20}


def test_restore_sets_the_connection_byte():
    backup = settings_block()
    backup[14], backup[24] = 0, 20  # made over USB
    kb = dongle()
    kb.restore(backup)
    assert changed(settings_block(), kb.h.mem["settings"]) == {24: 20} and backup[14] == 0
    with pytest.raises(aula.AulaError):
        kb.restore(backup[:127])
    kb.restore(tuple(backup))  # restore() takes any sequence


def test_valid():
    assert aula.valid(settings_block()) and aula.valid(tuple(settings_block()))
    for bad in (settings_block()[:127], [True] + settings_block()[1:], [256] + settings_block()[1:],
                [-1] + settings_block()[1:], [1.0] + settings_block()[1:], settings_block()[:126] + [0, 0], None):
        assert not aula.valid(bad)


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_set_basic_refuses_malformed_blocks(make):
    kb = make()
    for bad in (settings_block()[:127], [True] + settings_block()[1:], settings_block()[:126] + [0, 0]):
        with pytest.raises(aula.AulaError):
            kb.set_basic(bad)
    assert kb.h.mem["settings"] == settings_block() and not kb.h.writes[1:]


@pytest.mark.parametrize("make", [dongle, ble])
def test_wireless_set_basic_verifies_the_whole_block(make):
    kb = make()
    write = kb.h.write

    def drop_byte_100(data):  # a keyboard that does not store byte 100
        write(data)
        kb.h.mem["settings"][100] = 4

    kb.h.write = drop_byte_100
    block = settings_block()
    assert kb.set_basic(block)
    block[100] = 1
    assert not kb.set_basic(block)


# Bluetooth: dropped frames and the keyboard's shared write buffer


def test_bluetooth_reads_merge_replies_until_complete():
    kb = ble()
    assert kb.get_basic() == settings_block() and kb.h.asks > 1
    assert kb.get_keymap(1) == kb.h.mem["keymap"][1] and kb.get_color_table() == kb.h.mem["colors"][:490]


def test_bluetooth_reads_never_return_partial_data():
    kb = aula.Ble(FakeWireless())
    write = kb.h.write

    def lose_frame_5(data):
        write(data)
        kb.h.reports = [r for r in kb.h.reports if r[:3] != [0x44, 10, 5]]

    kb.h.write = lose_frame_5
    assert kb.get_basic(timeout=5) is None
    with pytest.raises(aula.AulaError, match="could not read settings"):
        kb.set_mac_mode(True)
    assert not kb.h.frames(4)  # nothing written


def test_bluetooth_setters_write_the_whole_block_whatever_the_buffer_holds():
    # The keyboard keeps the last write of any command in one buffer; an earlier session may have left per-key colors
    # there. Setters write the whole block, so no stale byte is stored.
    kb = aula.Ble(FakeWireless(buffer=[i % 256 for i in range(512)], drop=True))
    kb.fill((1, 2, 3))
    kb.set_mac_mode(True)
    kb.set_sleep_timer(60)
    assert changed(settings_block(), kb.h.mem["settings"]) == {0: 1, 24: 2}
    assert len(kb.h.frames(4)) == 20 and all(f[1] == 10 for f in kb.h.frames(4))


def test_fake_one_frame_write_patches_the_last_write_buffer():
    kb = dongle()
    kb.fill((1, 2, 3))
    kb.h.write([0x13] + frame(4, 2, 1, 14))  # frame 1 sent alone, as the last frame of a 2-frame transfer
    assert kb.h.mem["settings"][:14] == kb.h.mem["planes"][:14] != settings_block()[:14]


# Color table


def test_usb_color_table_offset():
    kb = usb()
    assert kb.get_color_table() == [i % 256 for i in range(512)]  # the whole table, from offset 7 of the reply
    kb.set_color_table([1] * 490)
    assert kb.h.features[-2][:8] == [6, 0x0A, 0, 0, 1, 0, 0, 2]  # the write, then the read-back
    assert kb.h.mem["colors"] == [1] * 490 + aula.COLOR_TABLE_TAIL


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_effect_colors(make):
    kb = make()
    assert kb.get_effect_color(1) == (21, 22, 23)  # effect k at 21k
    kb.set_effect_color(aula.Effect.STARRY, (1, 2, 3))
    colors = kb.h.mem["colors"]
    assert colors[168:171] == [1, 2, 3] and changed([i % 256 for i in range(490)], colors[:490]) == {
        168: 1, 169: 2, 170: 3}
    with pytest.raises(ValueError):
        kb.set_effect_color(3, (1, 2, 3))  # rainbow has no color of its own
    with pytest.raises(ValueError):
        kb.set_effect_color(1, (256, 0, 0))


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_set_color(make):
    kb = make()
    before = list(kb.h.mem["settings"])
    kb.set_color((1, 2, 3), brightness=9)
    assert kb.h.mem["colors"][21:24] == [1, 2, 3]
    s = kb.h.mem["settings"]
    assert s[9:11] == [0, 1] and s[58] == 9 and s[59] & 0x0F == 0 and s[59] >> 4 == before[59] >> 4  # speed kept
    assert kb.color() == (1, 2, 3)
    kb.set_light_effect(3)
    assert kb.color() is None
    kb.set_color((4, 5, 6))
    assert kb.h.mem["settings"][58] == 9 and kb.color() == (4, 5, 6)  # brightness kept
    kb.set_effect_multicolor(1, True)
    assert kb.color() is None


def test_set_color_refuses_before_writing():
    kb = dongle()
    for args in [((256, 0, 0),), ((1, 2, 3), 10)]:
        with pytest.raises(ValueError):
            kb.set_color(*args)
    assert not kb.h.frames(4) and not kb.h.frames(9)


def test_wireless_color_write_sends_the_whole_table():
    kb = dongle()
    kb.set_effect_color(1, (9, 9, 9))
    frames = kb.h.frames(9)
    assert len(frames) == 37 and all(f[1] == 37 for f in frames)
    assert kb.h.mem["colors"][490:] == aula.COLOR_TABLE_TAIL  # the bytes wireless reads do not return


# Per-key planes


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_key_planes(make):
    kb = make()
    kb.set_key_color("ESC", (10, 20, 30))  # light position 8: index 0 of each plane
    kb.set_key_colors({"RIGHT": (1, 2, 3)})  # light position 97: index 89
    planes = kb.h.mem["planes"]
    assert (planes[0], planes[126], planes[252]) == (10, 20, 30)
    assert (planes[89], planes[215], planes[341]) == (1, 2, 3)
    assert kb.get_key_colors()["ESC"] == (10, 20, 30) and len(kb.get_key_colors()) == 80
    with pytest.raises(ValueError):
        kb.set_key_color("NOPE", (1, 2, 3))


@pytest.mark.parametrize("make", [dongle, ble])
def test_fill(make):
    kb = make()
    kb.fill((7, 8, 9))
    planes, lit = kb.h.mem["planes"], {p - 8 for _, p in aula.KEYS.values()}
    for i in range(126):
        assert (planes[i], planes[126 + i], planes[252 + i]) == ((7, 8, 9) if i in lit else (0, 0, 0))
    assert len(kb.h.frames(2)) == 37  # padded to 512 bytes, like the driver


# Keymap


def test_key_values():
    assert aula.key_value("LCTRL+C") == 0x00010006 and aula.key_name(0x00010006) == "LCTRL+C"
    assert aula.key_value("mute") == 0x020000E2 and aula.key_name(0x020000E2) == "MUTE"
    assert aula.key_value("MACRO 0 repeat 1") == 0x03040100 == aula.macro_key(0, "repeat", 1)
    assert aula.key_name(0x03040100) == "MACRO 0 repeat 1"
    assert aula.key_value("0x0004002B") == 0x0004002B and aula.key_name(0x12345678) == "0x12345678"
    for value in aula.KEYCODES.values():
        assert aula.key_value(aula.key_name(value)) == value
    for bad in ("A+B", "NOPE", "LCTRL+MUTE", 1 << 32):
        with pytest.raises(ValueError):
            aula.key_value(bad)


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_remap(make):
    kb = make()
    kb.remap(2, "ESC", "LCTRL+C")  # keymap position 8: bytes 0-3, big endian
    layer = kb.h.mem["keymap"][2]
    assert layer[:4] == [0, 1, 0, 6] and layer[4:504] == [(i + 2) % 256 for i in range(4, 504)]
    assert kb.keymap(2)["ESC"] == "LCTRL+C"
    assert kb.h.mem["keymap"][0][:4] == [0, 1, 2, 3]  # other layers untouched


def test_wireless_keymap_frames_carry_the_layer():
    kb = dongle()
    kb.remap(1, "A", "B")
    frames = kb.h.frames(1)
    assert len(frames) == 37 and all(f[3] >> 4 == 1 for f in frames)
    assert frames[-1][4 : 4 + (frames[-1][3] & 0x0F)][-2:] == [0x5A, 0xA5]  # 512 bytes ending with the marker


@pytest.mark.parametrize("make", [dongle, ble])
def test_reset_layer(make):
    kb = make()
    kb.reset_layer(0)
    assert kb.keymap(0) == {name: name for name in aula.KEYS}
    kb.reset_layer(2)
    assert not any(kb.h.mem["keymap"][2])
    with pytest.raises(ValueError):
        kb.reset_layer(3)


# Macros


def test_encode_macros_bytes():
    table = aula.encode_macros([("ab", [("A", "down", 10), ("A", "up", 0x12345)])])
    assert table == [4, 0, 11, 0, 2, ord("a"), ord("b"), 0x00, 0x00, 0x0A, 0x04, 0x81, 0x23, 0x45, 0x04]


def test_macros_round_trip():
    macros = [("copy", [("LCTRL", "down", 5), ("C", "down", 5), ("C", "up", 5), ("LCTRL", "up", 0)]),
              ("click", [("MOUSE_RIGHT", "down", 0), ("MOUSE_RIGHT", "up", 1048575)]), ("", [])]
    assert aula.decode_macros(aula.encode_macros(macros)) == macros
    assert aula.decode_macros([0] * 512) == []
    for bad in ([("x", [("MUTE", "down", 0)])], [("x", [("A", "press", 0)])], [("x", [("A", "down", 1 << 20)])],
                [("x", [("A", "down", 0)] * 151)]):
        with pytest.raises(ValueError):
            aula.encode_macros(bad)


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_set_macros(make):
    kb = make()
    macros = [(f"m{i}", [("A", "down", i), ("A", "up", 0)] * 20) for i in range(5)]  # 2 pages
    kb.set_macros(macros)
    if make is usb:
        pages = {f[5] for f in kb.h.features if f[1] == 5}
        assert {f[5] for f in kb.h.features if f[1] == 0x85} == {0, 1}  # reads page by page
    else:
        pages = {f[3] >> 4 for f in kb.h.frames(3)}
    assert pages == {0, 1} and kb.macros() == macros
    kb.set_macros([])
    assert kb.macros() == [] and not any(kb.h.mem["macros"][:512])


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_failed_macro_write_never_leaves_a_mixed_table(make):
    kb = make()
    old = [(f"old{i}", [("B", "down", i)] * 30) for i in range(5)]  # 2 pages
    kb.set_macros(old)
    if make is usb:
        send = kb.h.send_feature_report

        def fail_page_1(data):
            if data[1] == 5 and data[5] == 1:
                raise OSError("write error")
            send(data)

        kb.h.send_feature_report = fail_page_1
    else:
        write = kb.h.write
        kb.h.write = lambda data: None if data[1] == 3 and data[4] >> 4 == 1 else write(data)  # page 1: no echo
    with pytest.raises(aula.AulaError):
        kb.set_macros([(f"new{i}", [("A", "down", i)] * 40) for i in range(5)])  # 2 pages
    assert kb.macros() == []  # page 0 was cleared first; the new header goes last


def test_macro_page_write_order():
    kb = dongle()
    kb.set_macros([(f"m{i}", [("A", "down", i)] * 40) for i in range(5)])  # 2 pages
    starts = [(f[3] >> 4, f[4:18]) for f in kb.h.frames(3) if f[2] == 0]
    assert [page for page, _ in starts] == [0, 1, 0] and not any(starts[0][1]) and any(starts[2][1])
    kb.set_macros([])
    assert [f[3] >> 4 for f in kb.h.frames(3)][111:] == [0] * 37  # one page: written once


def test_invalid_macro_headers():
    with pytest.raises(aula.AulaError):
        aula.decode_macros([0xFF] * 512)
    for header in ([6, 0, 1, 0], [4, 0, 0xFF, 0x7F], [8, 0, 1, 0, 2, 0, 1, 0]):
        with pytest.raises(aula.AulaError):  # offset not 4n, length past 16 pages, macro inside the header
            aula.decode_macros(header + [0] * 504)
    assert aula.decode_macros([2, 0] + [0] * 510) == []  # no macro
    with pytest.raises(aula.AulaError):
        aula.decode_macros(aula.encode_macros([("x", [("A", "down", 0)] * 150)])[:512])  # cut short


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_macro_reads_stop_at_the_table_end(make):
    kb = make()

    def pages_read():
        if make is usb:
            return {f[5] for f in kb.h.features if f[1] == 0x85}, sum(f[1] == 0x85 for f in kb.h.features)
        return {f[3] >> 4 for f in kb.h.frames(0x43)}, 0

    kb.h.mem["macros"][:] = [0xFF] * 8192  # a garbage table: page 0 only, and macros() refuses it
    assert kb.get_macro_table() == [0xFF] * 512 and pages_read()[0] == {0}
    with pytest.raises(aula.AulaError):
        kb.macros()
    for name, pages in (("abc", 1), ("abcd", 2)):  # 4 + 1 + len(name) + 4 * 126: 512 or 513 bytes
        table = aula.encode_macros([(name, [("A", "down", 0)] * 126)])
        kb.h.mem["macros"][:] = table + [0] * (8192 - len(table))
        assert len(kb.get_macro_table()) == 512 * pages and len(table) == 511 + pages
        assert kb.macros()[0][0] == name


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_raw_setters_refuse_values_that_are_not_bytes(make):
    kb = make()
    for bad in (256, -1, True, 1.0):
        with pytest.raises(ValueError):
            kb.set_keymap(1, [bad] + [0] * 503)
        with pytest.raises(ValueError):
            kb.set_color_table([bad] + [0] * 511)
        with pytest.raises(ValueError):
            kb.set_key_planes([0] * 377 + [bad])
        with pytest.raises(ValueError):
            kb.set_macro_table([4, 0, 1, 0, bad])
    assert not sent(kb) and uuid_reads(kb) == 0


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_assign_macro(make):
    kb = make()
    kb.assign_macro(2, "CAPS", 3, "button")
    assert kb.keymap(2)["CAPS"] == "MACRO 3 button 1"
    with pytest.raises(ValueError):
        aula.macro_key(0, "twice")


def test_effect_enum_matches_effects():
    assert {e.value for e in aula.Effect} == set(aula.EFFECTS)
    assert aula.Effect.RAINBOW == 3 and aula.EFFECTS[aula.Effect.RAINBOW] == "rainbow"


# Safety: model check and the Fn key of layer 0

F75_D = list((3298534884188).to_bytes(6, "big"))  # the driver's AULA_F75_D: same USB IDs, another UUID

WRITES = [
    lambda kb: kb.set_mac_mode(True), lambda kb: kb.restore(settings_block()),
    lambda kb: kb.set_effect_color(1, (1, 2, 3)), lambda kb: kb.set_color((1, 2, 3)), lambda kb: kb.fill((1, 2, 3)),
    lambda kb: kb.remap(2, "A", "B"),
    lambda kb: kb.reset_layer(0), lambda kb: kb.set_macros([]), lambda kb: kb.assign_macro(1, "A", 0),
    lambda kb: kb.set_keymap(1, [0] * 504), lambda kb: kb.factory_reset(0, confirm=True),
]


def sent(kb, cmd=None):
    """The write requests sent (feature reports over USB, frames over wireless), optionally only those of `cmd`."""
    if isinstance(kb, aula.Usb):
        return [f[1:] for f in kb.h.features if not f[1] & 0x80 and cmd in (None, f[1])]
    return [w[1:] for w in kb.h.writes if w[1] in (1, 2, 3, 4, 6, 9) and cmd in (None, w[1])]


def uuid_reads(kb):
    return sum(f[1] == 0x82 for f in kb.h.features) if isinstance(kb, aula.Usb) else len(kb.h.frames(5))


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_uuid_is_checked_once_before_the_first_write(make):
    kb = make()
    assert kb.uuid() == aula.F75_UUID and uuid_reads(kb) == 1
    kb.settings()
    assert uuid_reads(kb) == 1  # reads do not check it
    kb.set_mac_mode(True)
    kb.set_win_lock(True)
    assert uuid_reads(kb) == 2 and kb.h.mem["settings"][0] == 1


@pytest.mark.parametrize("make", [usb, dongle, ble])
@pytest.mark.parametrize("write", WRITES)
def test_another_model_is_never_written(make, write):
    kb = make()
    kb.h.mem["uuid"] = F75_D
    mem = copy.deepcopy(kb.h.mem)
    with pytest.raises(aula.AulaError, match="not an AULA F75"):
        write(kb)
    assert not sent(kb) and kb.h.mem == mem
    assert kb.settings().polling_rate == 1000 and kb.keymap(0) and kb.macros() == []  # reads still work


@pytest.mark.parametrize("cls", [aula.Dongle, aula.Ble])
def test_no_uuid_answer_means_no_write(cls):
    kb = cls(FakeWireless(online=False, drop=cls is aula.Ble))  # the hello/UUID frame never comes
    with pytest.raises(aula.AulaError, match="not an AULA F75"):
        kb.set_mac_mode(True)
    assert not sent(kb)


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_model_check_opt_out(make, monkeypatch):
    kb = type(make())(make().h, check_model=False)
    kb.h.mem["uuid"] = F75_D
    kb.set_mac_mode(True)
    assert kb.h.mem["settings"][0] == 1 and uuid_reads(kb) == 0
    fake = FakeWireless()
    monkeypatch.setattr(aula, "_open", lambda vid, pid, page: fake if pid == aula.Dongle.PID else None)
    assert aula.connect(check_model=False)._model_ok and not aula.connect()._model_ok


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_layer_0_keeps_a_fn_key(make):
    kb = make()
    for layer in aula.LAYERS:
        kb.h.mem["keymap"][layer] = aula._keymap_bytes(0)  # the factory layer 0: one Fn key, at FN
    with pytest.raises(aula.AulaError, match="Fn key"):
        kb.remap(0, "FN", "A")
    with pytest.raises(aula.AulaError, match="Fn key"):
        kb.assign_macro(0, "FN", 0)
    no_fn = aula._keymap_bytes(0)
    no_fn[212:216] = [0] * 4  # FN (position 220) cleared
    fn_off_key = list(no_fn)
    fn_off_key[400:404] = [0x0D, 0, 0, 0]  # Fn at offset 400, where no key is
    for table in ([0] * 504, [0] * 512, no_fn, fn_off_key):
        with pytest.raises(aula.AulaError, match="Fn key"):
            kb.set_keymap(0, table)
    assert not sent(kb, 1 if not isinstance(kb, aula.Usb) else 3) and kb.keymap(0)["FN"] == "FN"
    for layer in (1, 2):  # the other layers may lose it
        kb.remap(layer, "FN", "A")
        assert kb.keymap(layer)["FN"] == "A"
    kb.remap(0, "RCTRL", "FN1")  # with a second Fn key, the first one can go
    kb.remap(0, "FN", "A")
    assert kb.keymap(0)["FN"] == "A" and kb.keymap(0)["RCTRL"] == "FN1"
    with pytest.raises(aula.AulaError, match="Fn key"):
        kb.remap(0, "RCTRL", "B")
    kb.reset_layer(0)
    assert kb.keymap(0)["FN"] == "FN"


# Writes that change nothing: every write stops the keyboard for about a second, also an identical one

UNCHANGED = [
    lambda kb: kb.set_win_lock(bool(kb.h.mem["settings"][15])),
    lambda kb: kb.set_effect_brightness(3, kb.h.mem["settings"][62]),
    lambda kb: kb.set_light_effect(kb.h.mem["settings"][9] * 256 + kb.h.mem["settings"][10]),
    lambda kb: kb.set_settings(kb.settings()),
    lambda kb: kb.set_effect_color(1, kb.get_effect_color(1)),
    lambda kb: kb.set_key_color("ESC", kb.get_key_colors()["ESC"]),
    lambda kb: kb.remap(1, "F10", kb.keymap(1)["F10"]),
]


@pytest.mark.parametrize("make", [usb, dongle, ble])
@pytest.mark.parametrize("setter", UNCHANGED)
def test_unchanged_setters_write_nothing(make, setter):
    kb = make()
    setter(kb)
    assert not sent(kb)


def settings_and_color_writes(kb):
    usb = isinstance(kb, aula.Usb)
    writes = (len(sent(kb, 0x04 if usb else 4)), len(sent(kb, 0x0A if usb else 9)))
    kb.h.features.clear() if usb else kb.h.writes.clear()
    return writes


@pytest.mark.parametrize("make", [usb, dongle, ble])
def test_set_color_writes_only_what_changes(make):
    kb = make()
    kb.set_color((1, 2, 3), brightness=9)
    settings, colors = settings_and_color_writes(kb)
    assert settings and colors
    kb.set_color((1, 2, 3), brightness=9)  # already shown: nothing
    assert settings_and_color_writes(kb) == (0, 0)
    kb.set_color((1, 2, 4))  # only the color: the settings block is already right
    settings, colors = settings_and_color_writes(kb)
    assert not settings and colors
    kb.set_color((1, 2, 4), brightness=3)  # only the brightness: the color table is already right
    settings, colors = settings_and_color_writes(kb)
    assert settings and not colors
