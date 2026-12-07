"""Framing, settings, colors, per-key planes, keymap and macros against fake keyboards (tests/fakehid.py).

Run: .venv/bin/python -m pytest
"""
import pytest
from fakehid import FakeHid, FakeUsb, FakeWireless, frame, settings_block

import open_aula_f75_api as aula


def usb():
    return aula.Usb(FakeUsb())


def dongle():
    return aula.Dongle(FakeWireless())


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


def test_connect_order(monkeypatch):
    devices = {aula.Dongle.PID: FakeWireless(online=False), aula.Ble.PID: FakeWireless()}
    monkeypatch.setattr(aula, "_open", lambda vid, pid, page: devices.get(pid) if vid == 0x3554 else None)
    assert isinstance(aula.connect(), aula.Ble)  # the dongle answers nothing when the keyboard is off
    devices[aula.Dongle.PID].online = True
    assert isinstance(aula.connect(), aula.Dongle)
    devices.clear()
    with pytest.raises(aula.AulaError):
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
    (lambda kb: kb.set_effect_speed(3, 1), {63: 0x17}),
    (lambda kb: kb.set_effect_multicolor(3, False), {63: 0x30}),
    (lambda kb: kb.set_light_effect(aula.Effect.CUSTOM), {9: 1, 10: 0x15}),
    (lambda kb: kb.set_light_effect(16), {10: 16}),
    (lambda kb: kb.set_mac_mode(True), {0: 1}),
]


@pytest.mark.parametrize("make", [usb, dongle])
@pytest.mark.parametrize("setter, expected", SETTERS)
def test_setter_bytes(make, setter, expected):
    kb = make()
    before = list(kb.h.mem["settings"])
    setter(kb)
    assert changed(before, kb.h.mem["settings"]) == expected


@pytest.mark.parametrize("setter", [
    lambda kb: kb.set_polling_rate(125), lambda kb: kb.set_sleep_timer(45), lambda kb: kb.set_light_effect(6),
    lambda kb: kb.set_effect_brightness(1, 5), lambda kb: kb.set_effect_speed(0, 1),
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


def test_bluetooth_writes_only_the_frame_of_the_field():
    kb = aula.Ble(FakeWireless())
    kb.set_sleep_timer(60)  # byte 24: frame 1, sent alone as the last frame of a 2-frame transfer
    expected = settings_block()[14:28]
    expected[10] = 2
    assert kb.h.frames(4) == [frame(4, 2, 1, 14, *expected)]
    kb.set_mac_mode(True)  # bytes 0-13: one 1-frame transfer
    assert kb.h.frames(4)[1] == frame(4, 1, 0, 14, 1, *settings_block()[1:14])
    assert changed(settings_block(), kb.h.mem["settings"]) == {0: 1, 24: 2}


def test_restore_sets_the_connection_byte():
    backup = settings_block()
    backup[14], backup[24] = 0, 20  # made over USB
    kb = dongle()
    kb.restore(backup)
    assert changed(settings_block(), kb.h.mem["settings"]) == {24: 20} and backup[14] == 0
    with pytest.raises(aula.AulaError):
        kb.restore(backup[:127])


# Color table


@pytest.mark.parametrize("make", [usb, dongle])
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


def test_wireless_color_write_sends_the_whole_table():
    kb = dongle()
    kb.set_effect_color(1, (9, 9, 9))
    frames = kb.h.frames(9)
    assert len(frames) == 37 and all(f[1] == 37 for f in frames)
    assert kb.h.mem["colors"][490:] == aula.COLOR_TABLE_TAIL  # the bytes wireless reads do not return


# Per-key planes


@pytest.mark.parametrize("make", [usb, dongle])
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


def test_fill():
    kb = dongle()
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


@pytest.mark.parametrize("make", [usb, dongle])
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


def test_reset_layer():
    kb = dongle()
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


def test_set_macros_over_the_dongle():
    kb = dongle()
    macros = [(f"m{i}", [("A", "down", i), ("A", "up", 0)] * 20) for i in range(5)]  # 2 pages
    kb.set_macros(macros)
    pages = {f[3] >> 4 for f in kb.h.frames(3)}
    assert pages == {0, 1} and kb.macros() == macros
    kb.set_macros([])
    assert kb.macros() == [] and not any(kb.h.mem["macros"][:512])


def test_assign_macro():
    kb = dongle()
    kb.assign_macro(2, "CAPS", 3, "button")
    assert kb.keymap(2)["CAPS"] == "MACRO 3 button 1"
    with pytest.raises(ValueError):
        aula.macro_key(0, "twice")


def test_effect_enum_matches_effects():
    assert {e.value for e in aula.Effect} == set(aula.EFFECTS)
    assert aula.Effect.RAINBOW == 3 and aula.EFFECTS[aula.Effect.RAINBOW] == "rainbow"
