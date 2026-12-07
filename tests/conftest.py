import time

import pytest


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """The fake devices answer at once: skip the waits the library keeps for the real keyboard, and run its clock
    1 ms per call, so reads that re-ask for dropped frames (FakeWireless(drop=True)) take no real time."""
    now = [0.0]

    def clock():
        now[0] += 0.001
        return now[0]

    monkeypatch.setattr(time, "time", clock)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
