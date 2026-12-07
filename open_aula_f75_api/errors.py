"""The library's exception, and the check that refuses invalid argument values."""


class AulaError(Exception):
    """Raised when the keyboard is missing or a settings block cannot be read or written."""


def _check(value, allowed, what):
    if value not in allowed:
        raise ValueError(f"invalid {what} {value!r}; valid: {sorted(allowed)}")
    return value
