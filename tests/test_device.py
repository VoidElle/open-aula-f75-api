"""Factory reset, notifications and battery status against a fake HID device: no keyboard needed, nothing is sent.

Run: .venv/bin/python tests/test_device.py   (or with pytest)
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import aula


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


def frame(*head):
    p = [0] * 19
    p[: len(head)] = head
    p[-1] = (0x13 + sum(p[:-1])) % 256
    return p


def test_factory_reset_refuses_without_confirm():
    for kb in (aula.Usb(FakeHid()), aula.Dongle(FakeHid()), aula.Ble(FakeHid())):
        for confirm in (False, 1, "yes"):
            try:
                kb.factory_reset(0, confirm=confirm)
            except aula.AulaError:
                pass
            else:
                raise AssertionError("factory_reset ran without confirm=True")
        assert not kb.h.writes and not kb.h.features


def test_factory_reset_bytes():
    usb = aula.Usb(FakeHid())
    assert usb.factory_reset(0, confirm=True)
    assert len(usb.h.features) == 1 and len(usb.h.features[0]) == 520
    assert usb.h.features[0][:8] == [6, 0x11, 0, 0, 1, 0, 1, 0] and not any(usb.h.features[0][8:])
    dongle = aula.Dongle(FakeHid([frame(6, 1, 0, 0)]))
    assert dongle.factory_reset(0, confirm=True)
    assert dongle.h.writes == [[0x13] + frame(6, 1, 0, 0)]
    try:
        dongle.factory_reset(256, confirm=True)
    except ValueError:
        pass
    else:
        raise AssertionError("mode 256 accepted")


def test_notifications():
    battery = frame(0x0A, 1, 0, 4, 5, 100, 1)  # as received from the dongle
    kb = aula.Dongle(FakeHid([battery, frame(0x4A, 1, 0, 2, 100, 1), frame(0x0A, 1, 0, 2, 2, 0)]))
    assert kb.battery_status() == (100, 1)  # the 0x0A frame that arrived during the read does not confuse it
    assert kb.notification(0.2) == {"type": "battery", "level": 100, "status": 1}
    assert kb.notification(0.2) == {"type": "online", "online": False}
    assert kb.notification(0.1) is None
    try:
        aula.Usb(FakeHid()).notification(0.1)
    except aula.AulaError:
        pass
    else:
        raise AssertionError("USB has no notifications")


def test_usb_battery_status():
    reply = [6] + [0] * 519
    reply[1:8] = [0x87, 0, 0, 1, 0, 2, 0]
    reply[8:10] = [57, 1]
    kb = aula.Usb(FakeHid(feature=reply))
    assert kb.battery_status() == (57, 1) and kb.battery() == 57


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
