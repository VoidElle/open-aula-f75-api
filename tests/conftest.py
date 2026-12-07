import pytest

import open_aula_f75_api as aula


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """The fake devices answer at once: skip the waits the library keeps for the real keyboard."""
    monkeypatch.setattr(aula.time, "sleep", lambda seconds: None)
