"""Factory reset, notifications and battery status against a fake HID device: no keyboard needed, nothing is sent.

Run: .venv/bin/python -m pytest
"""
import pytest
from fakehid import FakeHid, FakeUsb, FakeWireless, frame

import open_aula_f75_api as aula


def test_factory_reset_refuses_without_confirm():
    for kb in (aula.Usb(FakeHid()), aula.Dongle(FakeHid()), aula.Ble(FakeHid())):
        for confirm in (False, 1, "yes"):
            with pytest.raises(aula.AulaError):
                kb.factory_reset(0, confirm=confirm)
        assert not kb.h.writes and not kb.h.features


def test_factory_reset_bytes():
    usb = aula.Usb(FakeHid(), check_model=False)  # bytes only: the model check is tested in test_protocol.py
    assert usb.factory_reset(0, confirm=True)
    assert len(usb.h.features) == 1 and len(usb.h.features[0]) == 520
    assert usb.h.features[0][:8] == [6, 0x11, 0, 0, 1, 0, 1, 0] and not any(usb.h.features[0][8:])
    dongle = aula.Dongle(FakeHid([frame(6, 1, 0, 0)]), check_model=False)
    assert dongle.factory_reset(0, confirm=True)
    assert dongle.h.writes == [[0x13] + frame(6, 1, 0, 0)]
    for mode in (1, 256):  # the driver only sends mode 0
        with pytest.raises(ValueError):
            dongle.factory_reset(mode, confirm=True)


def test_notifications():
    battery = frame(0x0A, 1, 0, 4, 5, 100, 1)  # as received from the dongle
    kb = aula.Dongle(FakeHid())
    kb.h.write = lambda data: kb.h.reports.extend([battery, frame(0x4A, 1, 0, 2, 100, 1), frame(0x0A, 1, 0, 2, 2, 0)])
    assert kb.battery_status() == (100, 1)  # the 0x0A frame that arrived during the read does not confuse it
    assert kb.notification(0.2) == {"type": "battery", "level": 100, "status": 1}
    assert kb.notification(0.2) == {"type": "online", "online": False}
    assert kb.notification(0.1) is None
    with pytest.raises(aula.AulaError):  # USB has no notifications
        aula.Usb(FakeHid()).notification(0.1)


def test_notifications_are_bounded():
    kb = aula.Dongle(FakeHid([frame(0x0A, 1, 0, 2, 5, i, 1) for i in range(100)]))
    while kb._read(0):
        pass
    assert len(kb._notes) == 64 and kb.notification(0)["level"] == 36  # the oldest are dropped


def test_usb_battery_status():
    reply = [6, 0x87, 0, 0, 1, 0, 2, 0, 57, 1]  # like the keyboard: header echo, then only the 2 bytes asked for
    kb = aula.Usb(FakeHid(feature=reply))
    assert kb.battery_status() == (57, 1) and kb.battery() == 57


@pytest.mark.parametrize("reply", [None, [], [6, 0x87, 0, 0, 1, 0, 2, 0, 57], [6, 0x84, 0, 0, 1, 0, 2, 0, 57, 1]])
def test_usb_refuses_short_or_mismatched_replies(reply):
    kb = aula.Usb(FakeHid(feature=reply))  # a failed read returns None, as over wireless
    assert kb.battery_status() == (None, None) and kb.uuid() is None and kb.get_basic() is None
    assert kb.get_keymap(0, timeout=0) is None and kb.get_macro_table() is None
    with pytest.raises(aula.AulaError, match="could not read settings"):
        kb.info()


def test_usb_wraps_hidapi_errors():
    kb = aula.Usb(FakeUsb(), check_model=False)

    def gone(data):
        raise OSError("read error")

    kb.h.send_feature_report = gone
    assert kb.get_basic() is None
    with pytest.raises(aula.AulaError, match="USB transfer of command 0x04 failed"):
        kb.set_basic(kb.h.mem["settings"])


@pytest.mark.parametrize("fake", [FakeUsb, FakeWireless])
@pytest.mark.parametrize("status, cable", [(1, False), (0x10, True), (0x11, True), (None, None)])
def test_info_cable_bit(fake, status, cable):
    kb = (aula.Usb if fake is FakeUsb else aula.Dongle)(fake())
    if status is None:
        del kb.h.mem["battery"]  # the keyboard does not answer the battery read
    else:
        kb.h.mem["battery"] = [100, status]
    assert kb.info()["cable"] is cable
