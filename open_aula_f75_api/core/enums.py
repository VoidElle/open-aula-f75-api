"""Names for the light effect codes."""
from enum import IntEnum


class Effect(IntEnum):
    """Names for the codes of EFFECTS; any method that takes an effect code also takes these (they are ints)."""

    OFF = 0
    ALWAYS_ON = 1
    BREATHING = 2
    RAINBOW = 3
    REACTIVE_BURST = 4
    RAIN = 5
    RIPPLE = 7
    STARRY = 8
    CONTINUOUS_FLOW = 10
    GO_WITH_THE_FLOW = 11
    SHADOW = 12
    SINE_WAVE = 13
    WINDMILL = 15
    WATERFALL = 16
    BLOOMING_FLOWERS = 17
    CUSTOM = 277
