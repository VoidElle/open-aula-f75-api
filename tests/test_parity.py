"""The same public calls give the same results over USB, the 2.4G dongle and Bluetooth (fake devices).

Every scenario runs on 3 fresh fakes holding the same state and the observations must be equal. The differences
the hardware causes (README, Limitations) are asserted on their own, not hidden: notification() raises on USB, the
USB battery level is 0 on the keyboard, the color table is 512 bytes on USB and 490 on wireless, settings byte 14
holds the connection.

Run: .venv/bin/python -m pytest tests/test_parity.py
"""
import copy
import inspect

import pytest
from fakehid import FakeUsb, FakeWireless

import open_aula_f75_api as aula

CLASSES = (aula.Usb, aula.Dongle, aula.Ble)
MACROS = [("one", [("A", "down", 10), ("A", "up", 20)]), ("two", [("LCTRL", "down", 0), ("C", "down", 5)])]
TWO_PAGES = [(f"m{i}", [("A", "down", i)] * 40) for i in range(5)]  # more than 512 bytes encoded


def fakes():
    """Fresh keyboards in the same state: layer 0 has its Fn key (the fake memory starts with filler)."""
    kbs = {
        "USB": aula.Usb(FakeUsb()),
        "2.4G": aula.Dongle(FakeWireless()),
        "Bluetooth": aula.Ble(FakeWireless(drop=True)),  # loses most frames, like the keyboard over Bluetooth
    }
    for kb in kbs.values():
        kb.reset_layer(0)
    return kbs


def attempt(call):
    """The result of a call, or the type of the exception it raised."""
    try:
        return call()
    except Exception as e:  # noqa: BLE001
        return type(e).__name__


def same(scenario):
    """Run scenario(kb) on the 3 fakes; the observations must be equal."""
    got = {name: scenario(kb) for name, kb in fakes().items()}
    assert got["2.4G"] == got["USB"], "2.4G differs from USB"
    assert got["Bluetooth"] == got["USB"], "Bluetooth differs from USB"
    return got


def read_all(kb):
    return {
        "settings": kb.settings(),
        "basic": kb.get_basic()[:14] + kb.get_basic()[15:],  # byte 14 is the connection
        "planes": kb.get_key_planes(),
        "colors": kb.get_color_table()[:490],
        "keymaps": [kb.get_keymap(n) for n in aula.LAYERS],
        "keymap": [kb.keymap(n) for n in aula.LAYERS],
        "macro_table": kb.get_macro_table(),
        "macros": kb.macros(),
        "key_colors": kb.get_key_colors(),
        "effect_colors": {c: kb.get_effect_color(c) for c in aula.COLOR_EFFECTS},
        "uuid": kb.uuid(),
        "status": kb.battery_status()[1],
    }


# Reads


def test_reads():
    same(read_all)


def test_info():
    got = {n: kb.info() for n, kb in fakes().items()}
    for name, info in got.items():
        assert info.pop("connection") == name
    assert got["2.4G"] == got["USB"] == got["Bluetooth"]


def test_connection_byte():
    """restore() stamps settings byte 14 with the connection: 0 USB, 1 2.4G, 2 Bluetooth."""
    got = {}
    for n, kb in fakes().items():
        kb.restore(kb.get_basic())
        got[n] = kb.get_basic()[14]
    assert got == {"USB": 0, "2.4G": 1, "Bluetooth": 2}


def test_battery():
    got = {n: kb.battery_status() for n, kb in fakes().items()}
    assert got["2.4G"] == got["Bluetooth"] == (100, 1)
    assert got["USB"][1] == 1  # the real USB level reads 0 (the fake has no such quirk): only the status is compared


def test_color_table_sizes():
    kbs = fakes()
    assert len(kbs["USB"].get_color_table()) == 512 and len(kbs["2.4G"].get_color_table()) == 490
    assert kbs["USB"].get_color_table()[:490] == kbs["2.4G"].get_color_table() == kbs["Bluetooth"].get_color_table()
    # the fake keeps filler where the keyboard has aula.COLOR_TABLE_TAIL
    assert kbs["USB"].get_color_table()[490:] == [i % 256 for i in range(490, 512)]


def test_notification():
    kbs = fakes()
    with pytest.raises(aula.AulaError):
        kbs["USB"].notification(0.01)
    for n in ("2.4G", "Bluetooth"):
        assert kbs[n].notification(0.01) is None  # works, nothing queued


# Writes, then read back


SETTERS = [
    lambda kb: kb.set_polling_rate(500), lambda kb: kb.set_low_latency(False), lambda kb: kb.set_win_lock(True),
    lambda kb: kb.set_sleep_timer(600), lambda kb: kb.set_effect_brightness(3, 9),
    lambda kb: kb.set_effect_speed(3, 2), lambda kb: kb.set_effect_multicolor(1, False),
    lambda kb: kb.set_light_effect(aula.Effect.RAINBOW), lambda kb: kb.set_mac_mode(True),
    lambda kb: kb.set_effect_color(1, (1, 2, 3)), lambda kb: kb.set_key_color("A", (9, 8, 7)),
    lambda kb: kb.fill((5, 6, 7)), lambda kb: kb.set_key_colors({"W": (255, 0, 0), "S": (0, 255, 0)}),
    lambda kb: kb.remap(2, "CAPS", "LCTRL+C"), lambda kb: kb.reset_layer(2),
    lambda kb: kb.set_macros(TWO_PAGES), lambda kb: kb.assign_macro(2, "F11", 0, "button"),
    lambda kb: kb.set_macros([]), lambda kb: kb.restore(aula_block(kb)),
]


def aula_block(kb):
    d = kb.get_basic()
    d[1] = 1
    return d


def test_each_write_reads_back_the_same():
    def run(kb):
        out = []
        for write in SETTERS:
            write(kb)
            out.append(read_all(kb))
        return out

    same(run)


def test_two_page_macro_table():
    def run(kb):
        kb.set_macros(TWO_PAGES)
        table = kb.get_macro_table()
        return len(table), table[512:1024] != [0] * 512, kb.macros()

    got = same(run)
    assert got["USB"][0] > 512 and got["USB"][1]


def test_macro_round_trip_and_slots():
    def run(kb):
        kb.set_macros(MACROS)
        kb.assign_macro(2, "F11", 1, "repeat", 3)
        return kb.macros(), kb.keymap(2)["F11"]

    same(run)


def test_final_memory_equal():
    """What each fake stores after the writes, not only what the API reads back."""
    kbs = fakes()
    for kb in kbs.values():
        for write in SETTERS:
            write(kb)
    mems = {n: kb.h.mem for n, kb in kbs.items()}
    for name in ("2.4G", "Bluetooth"):
        for part in ("settings", "colors", "planes", "keymap", "macros"):
            a, b = list(mems[name][part]), list(mems["USB"][part])
            if part == "settings":  # byte 14 is the connection
                a[14] = b[14] = 0
            if part == "colors":  # the last 22 bytes are aula.COLOR_TABLE_TAIL on wireless
                a, b = a[:490], b[:490]
            assert a == b, (name, part)


# Errors: the same exception type for the same invalid input


BAD = {
    "effect code": lambda kb: kb.set_light_effect(200),
    "brightness 10": lambda kb: kb.set_effect_brightness(3, 10),
    "speed 9": lambda kb: kb.set_effect_speed(3, 9),
    "polling 123": lambda kb: kb.set_polling_rate(123),
    "sleep 7": lambda kb: kb.set_sleep_timer(7),
    "byte 300": lambda kb: kb.set_keymap(2, [300] * 504),
    "keymap length": lambda kb: kb.set_keymap(2, [0] * 10),
    "layer 3": lambda kb: kb.get_keymap(3),
    "color 300": lambda kb: kb.set_effect_color(1, (300, 0, 0)),
    "color table length": lambda kb: kb.set_color_table([0] * 100),
    "unknown key": lambda kb: kb.remap(2, "NOPE", "A"),
    "FN away on layer 0": lambda kb: kb.remap(0, "FN", "A"),
    "FN away, set_keymap": lambda kb: kb.set_keymap(0, [0] * 504),
    "bad settings block": lambda kb: kb.restore([0] * 128),
    "macro key": lambda kb: kb.set_macros([("x", [("NOPE", "down", 0)])]),
    "factory reset unconfirmed": lambda kb: kb.factory_reset(),
}


@pytest.mark.parametrize("name", BAD)
def test_errors(name):
    got = {n: attempt(lambda kb=kb: BAD[name](kb)) for n, kb in fakes().items()}
    assert isinstance(got["USB"], str), "the call must be refused"
    assert got["2.4G"] == got["USB"] and got["Bluetooth"] == got["USB"], got


def snapshot(kb):
    return {k: copy.deepcopy(v) for k, v in kb.h.mem.items()}


def test_errors_never_write():
    """A refused call changes nothing, on every connection."""
    for name, bad in BAD.items():
        for conn, kb in fakes().items():
            before = snapshot(kb)
            attempt(lambda kb=kb, bad=bad: bad(kb))
            assert snapshot(kb) == before, (name, conn)


def test_wrong_uuid_with_check_model():
    got = {}
    for n, kb in fakes().items():
        kb.h.mem["uuid"] = list((3298534884188).to_bytes(6, "big"))
        kb._model_ok = False
        got[n] = attempt(lambda kb=kb: kb.set_mac_mode(True))
    assert set(got.values()) == {"AulaError"}, got


# Failure contract: a getter returns None when the keyboard does not answer


def silence(kb):
    """The keyboard answers nothing."""
    if isinstance(kb, aula.Usb):
        kb.h.get_feature_report = lambda report_id, size: None
    else:
        kb.h.mem.clear()


GETTERS = {
    "get_basic": lambda kb: kb.get_basic(timeout=0.05), "get_color_table": lambda kb: kb.get_color_table(timeout=0.05),
    "get_key_planes": lambda kb: kb.get_key_planes(timeout=0.05),
    "get_keymap": lambda kb: kb.get_keymap(0, timeout=0.05),
    "get_macro_table": lambda kb: kb.get_macro_table(timeout=0.05), "uuid": lambda kb: kb.uuid(0.05),
    "battery_status": lambda kb: kb.battery_status(), "battery": lambda kb: kb.battery(), "head": lambda kb: kb.head(),
}


@pytest.mark.parametrize("name", GETTERS)
def test_silent_keyboard_returns_none(name):
    got = {}
    for n, kb in fakes().items():
        silence(kb)
        got[n] = attempt(lambda kb=kb: GETTERS[name](kb))
    assert got["2.4G"] == got["USB"] and got["Bluetooth"] == got["USB"], got
    assert got["USB"] in (None, (None, None)), got


def test_silent_keyboard_high_level_errors():
    for call in (lambda kb: kb.settings(), lambda kb: kb.macros(), lambda kb: kb.keymap(0), lambda kb: kb.info()):
        got = {}
        for n, kb in fakes().items():
            silence(kb)
            kb.TIMEOUT = 0.05
            got[n] = attempt(lambda kb=kb, call=call: call(kb))
        assert set(got.values()) == {"AulaError"}, got


# Same public methods, same signatures


def public(cls):
    return {n: inspect.signature(f) for n, f in inspect.getmembers(cls, inspect.isfunction) if not n.startswith("_")}


@pytest.mark.parametrize("cls", CLASSES[1:])
def test_same_public_methods(cls):
    assert set(public(cls)) == set(public(aula.Usb))


UUID_DEFAULT = pytest.mark.xfail(strict=True, reason="uuid(timeout) defaults to 5 (float) on Dongle/Ble but to None "
                                 "(float | None) on Usb: same call, same effect, different signature")


@pytest.mark.parametrize("cls", CLASSES[1:])
@pytest.mark.parametrize("method", [pytest.param(m, marks=UUID_DEFAULT) if m == "uuid" else m
                                    for m in sorted(public(aula.Usb))])
def test_same_signatures(cls, method):
    assert public(cls)[method] == public(aula.Usb)[method]
