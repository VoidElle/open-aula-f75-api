"""Factory reset, notifications and battery status against a fake HID device: no keyboard needed, nothing is sent.

Run: .venv/bin/python -m pytest
"""
import pytest
from fakehid import FakeHid, frame

import open_aula_f75_api as aula


def test_factory_reset_refuses_without_confirm():
    for kb in (aula.Usb(FakeHid()), aula.Dongle(FakeHid()), aula.Ble(FakeHid())):
        for confirm in (False, 1, "yes"):
            with pytest.raises(aula.AulaError):
                kb.factory_reset(0, confirm=confirm)
        assert not kb.h.writes and not kb.h.features


def test_factory_reset_bytes():
    usb = aula.Usb(FakeHid())
    assert usb.factory_reset(0, confirm=True)
    assert len(usb.h.features) == 1 and len(usb.h.features[0]) == 520
    assert usb.h.features[0][:8] == [6, 0x11, 0, 0, 1, 0, 1, 0] and not any(usb.h.features[0][8:])
    dongle = aula.Dongle(FakeHid([frame(6, 1, 0, 0)]))
    assert dongle.factory_reset(0, confirm=True)
    assert dongle.h.writes == [[0x13] + frame(6, 1, 0, 0)]
    with pytest.raises(ValueError):
        dongle.factory_reset(256, confirm=True)


def test_notifications():
    battery = frame(0x0A, 1, 0, 4, 5, 100, 1)  # as received from the dongle
    kb = aula.Dongle(FakeHid([battery, frame(0x4A, 1, 0, 2, 100, 1), frame(0x0A, 1, 0, 2, 2, 0)]))
    assert kb.battery_status() == (100, 1)  # the 0x0A frame that arrived during the read does not confuse it
    assert kb.notification(0.2) == {"type": "battery", "level": 100, "status": 1}
    assert kb.notification(0.2) == {"type": "online", "online": False}
    assert kb.notification(0.1) is None
    with pytest.raises(aula.AulaError):  # USB has no notifications
        aula.Usb(FakeHid()).notification(0.1)


def test_usb_battery_status():
    reply = [6] + [0] * 519
    reply[1:8] = [0x87, 0, 0, 1, 0, 2, 0]
    reply[8:10] = [57, 1]
    kb = aula.Usb(FakeHid(feature=reply))
    assert kb.battery_status() == (57, 1) and kb.battery() == 57
