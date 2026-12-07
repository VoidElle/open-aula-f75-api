"""Factory reset, notifications and battery status against a fake HID device: no keyboard needed, nothing is sent.

Run: .venv/bin/python -m pytest
"""
import pytest
from fakehid import FakeHid, FakeWireless, frame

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
    kb = aula.Usb(FakeHid(feature=reply))
    with pytest.raises(aula.AulaError):
        kb.battery_status()
    with pytest.raises(aula.AulaError):
        kb.info()


@pytest.mark.parametrize("status, cable", [(1, False), (0x10, True), (0x11, True), (None, None)])
def test_info_cable_bit(monkeypatch, status, cable):
    kb = aula.Dongle(FakeWireless())
    monkeypatch.setattr(kb, "battery_status", lambda: (100, status))
    assert kb.info()["cable"] is cable
