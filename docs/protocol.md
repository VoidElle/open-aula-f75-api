# AULA F75 configuration protocol

These notes come from reading the official AULA web driver (`aulaiso.aulastar.com`, a WebHID app) and from testing against an AULA F75 (device UUID `3298534883533`) on macOS 27.2. They are not official, and other models or firmware versions may differ.

The driver calls the two variants `kb_by_v2_wired` (USB) and `kb_by_v2_wireless` (Bluetooth and the 2.4G dongle). Both carry the same 128-byte settings block.

## HID interfaces

| Connection | VID:PID | Vendor interface | Transport |
|---|---|---|---|
| USB | `0x258A:0x010C` ("Gaming Keyboard") | usage page `0xFF00`, usage `0x01` | feature report `6`, 519 bytes |
| Bluetooth LE | `0x3554:0xFA07` ("AULA-F75 5.0 KB") | usage page `0xFF02`, usage `0x02` | output and input report `0x13`, 19 bytes |
| 2.4G dongle | `0x3554:0xFA09` ("2.4G Wireless Receiver") | usage page `0xFF02`, usage `0x02` (interface 1) | same as Bluetooth |

On macOS, hidapi seizes devices by default, and opening the keyboard then fails because the system already holds it. Call `hid_darwin_set_open_exclusive(0)` before opening.

## USB framing

Each request is a 519-byte feature report: a 7-byte header followed by data. The answer is read back with a get-feature on the same report ID, and the payload starts at offset 7.

| Command | Header | Answer at offset 7 |
|---|---|---|
| Read UUID | `82 01 00 01 00 06 00` | 6 bytes, big endian |
| Read battery | `87 00 00 01 00 02 00` | level (%), status |
| Read settings | `84 00 00 01 00 80` | 128-byte settings block |
| Write settings | `04 00 00 01 00 80` + block at offset 7 | — |
| Read effect colors | `8A 00 00 01 00 80 02` | color table |
| Write effect colors | `0A 00 00 01 00 00 02` | — |

The driver waits 100 ms after a write. A full read or write takes about 20 ms.

## Wireless framing (Bluetooth and 2.4G)

Every packet, in both directions, is 19 bytes:

```
[cmd, total, index, len, d0 … d13, checksum]
checksum = (0x13 + sum(bytes[0:18])) % 256
```

`total` is the number of frames in the transfer, `index` the frame number, and `len` the data length in the low nibble (the high nibble carries a flag, such as the layer in keymap writes).

- **Reads:** send one request. The keyboard answers with `total` frames carrying the same `cmd`.
- **Writes:** split the data into 14-byte chunks. The keyboard echoes each frame unchanged as an acknowledgement, and the next chunk is sent after the echo.

| Command | Request | Reply frames |
|---|---|---|
| UUID | `05 01 00 00` | 1 |
| Battery | `4A 00 00 00` | 1 (level, status) |
| Read settings | `44 01 00 10` | 10 |
| Write settings | cmd `04`, 128 bytes | echo per frame |
| Read effect colors | `49 01 00 10` | 35 |
| Write effect colors | cmd `09`, 512 bytes | echo per frame |
| Read per-key RGB | `42 01 00 00` | 27 |
| Write per-key RGB | cmd `02`, 512 bytes | echo per frame |
| Read keymap | `41 01 00 (layer<<4)` | 36 |
| Write keymap | cmd `01`, 512 bytes, flag = layer | echo per frame |
| Macros | cmd `03` | echo per frame |
| Factory reset | `06 01 00 <mode>` | — (not used by this tool) |

The keyboard also sends unsolicited frames with `cmd = 0x0A`, which are status notifications such as connection changes.

### Frame loss on long replies

The keyboard sends the reply frames back to back, about 15 ms apart, which is faster than it can push them over BLE. Most frames are lost, and the losses are not random: frames 1–3 and 6 of the settings block arrive in roughly one request out of thirty. Asking for a single frame by index does not work, since the request fields are ignored. The only way to read the whole block is to repeat the request and merge the frames, which takes from under a minute to more than two minutes. Writes are not affected, because each frame is acknowledged on its own. The 2.4G dongle uses the same framing without this loss: a full read of the settings block takes about 50 ms.

### Partial settings writes

A write declared as a one-frame transfer (`04 01 00 0E` + bytes 0–13) updates the first 14 bytes of the settings block and leaves the other 114 untouched (verified with a full read over the 2.4G dongle). A transfer declared with 10 frames that stops after the first one is ignored. This makes it possible to change macOS mode, polling and light effect over Bluetooth without a full read.

## Settings block

128 bytes, the same layout on both connections.

| Offset | Meaning |
|---|---|
| 0 | macOS mode (`1` = on) |
| 1 | polling level |
| 3 | low latency (`3` = on, `1` = off) |
| 9–10 | light effect, big endian |
| 14 | current connection: `0` USB, `1` 2.4G, `2` Bluetooth |
| 15 | Win key lock (`1` = locked) |
| 24 | sleep level |
| 56–57 | `0x83 0xFF` (the driver writes `0xFF 0xFF`) |
| 58 + 2k | brightness, speed of effect k + 1 (34 slots) |
| 126–127 | end marker `0x5A 0xA5` |

The driver fills the other bytes with constants. This tool never builds a block from scratch: it reads the current one, changes the fields it needs and writes it back.

The speed byte packs the speed in the high nibble and a flag in the low nibble (for example `0x37`, speed 3, flag 7).

## Light effects

The firmware has 34 effect slots, but the F75 lights up only the effects the driver offers. The other codes are accepted and stored, and the keyboard stays dark.

| Code | Driver name | Code | Driver name |
|---|---|---|---|
| 0 | off | 10 | continuous flow |
| 1 | always on | 11 | go with the flow |
| 2 | breathing | 12 | follow like a shadow |
| 3 | dream rainbow | 13 | sine light wave |
| 4 | on the verge of breaking out | 15 | rotating windmill |
| 5 | walking in the rain | 16 | colorful waterfall |
| 7 | ripple spread | 17 | flowers bloom |
| 8 | starry | 277 (`0x0115`) | custom (per-key colors) |

The names are the driver's English strings, which are machine translated from Chinese. Codes 6, 9, 14 and 18–34 stay dark on the F75.
