"""Fixed values of the F75 protocol: effects, settings choices, table tails and macro limits."""


# Effects the official driver offers for the F75 (other codes are accepted but stay dark).
EFFECTS = {
    0: "off", 1: "always on", 2: "breathing", 3: "rainbow", 4: "reactive burst", 5: "rain",
    7: "ripple", 8: "starry", 10: "continuous flow", 11: "go with the flow", 12: "shadow",
    13: "sine wave", 15: "windmill", 16: "waterfall", 17: "blooming flowers", 277: "custom (per key)",
}


# The F75's UUID in the driver (read over Bluetooth); the driver's AULA_F75_D shares the USB IDs with 3298534884188.
F75_UUID = 3298534883533

POLLING_RATES = {250: 1, 500: 2, 1000: 3}  # Hz -> settings byte 1
# seconds (0 = never) -> settings byte 24, the driver's list
SLEEP_TIMES = {30: 1, 60: 2, 90: 3, 120: 4, 180: 6, 300: 10, 600: 20, 900: 30, 1200: 40, 1800: 60, 3600: 120, 0: 0}
LEVELS = (1, 2, 3, 4)  # effect speed in the official driver
# Effect brightness: the driver offers 1-4, the keyboard's own Fn shortcuts step through 0 (minimum) to 9 (maximum).
BRIGHTNESS_LEVELS = tuple(range(10))
COLOR_EFFECTS = (1, 2, 4, 5, 7, 8, 10, 11, 12, 13)  # effects with their own color in the driver
# Bytes 490-511 of the color table, which wireless reads do not return: the driver always writes these.
COLOR_TABLE_TAIL = [0] * 16 + [0x5A, 0xA5, 0, 0, 0, 0]


# Macro key (type 3): [3, mode, count, slot], with the driver's mode names: "circle" plays the macro `count` times,
# "repeat" loops it while the key is held, "button" loops it until any key is pressed.
MACRO_MODES = {"circle": 1, "button": 2, "repeat": 4}
MACRO_MAX_EVENTS = 150  # per macro, the driver's limit
MACRO_PAGES = 16  # 512-byte pages; wireless writes carry the page number in 4 bits


LAYERS = (0, 1, 2)  # default, Fn1, Fn2
# Keymap tail: reads return 504 bytes, writes send 512 ending with the 0x5A 0xA5 marker, like the driver.
KEYMAP_TAIL = [0] * 6 + [0x5A, 0xA5]
