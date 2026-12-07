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

Each request is a 519-byte feature report: a 7-byte header followed by data. The answer to a read is read back with a get-feature on the same report ID: it echoes the 7-byte header, then carries only the bytes the header asks for (header bytes 5–6, 16-bit LE, at most 512), so the reply length depends on the command (on macOS hidapi returns 1 + 7 + 128 bytes for a settings read, 1 + 7 + 2 for the battery). A write gets no echo: a get-feature after it returns unrelated bytes, so the library reads nothing after a write and checks it by reading the data back (verified on the test keyboard over USB).

| Command | Header | Answer at offset 7 |
|---|---|---|
| Read UUID | `82 01 00 01 00 06 00` | 6 bytes, big endian (verified on the keyboard over USB: `3298534883533`) |
| Read battery | `87 00 00 01 00 02 00` | level (%), status (see [Battery](#battery)) |
| Read settings | `84 00 00 01 00 80` | 128-byte settings block |
| Write settings | `04 00 00 01 00 80` + block at offset 7 | — |
| Read effect colors | `8A 00 00 01 00 80 02` | 512-byte color table (the whole table, bytes 490–511 included) |
| Write effect colors | `0A 00 00 01 00 00 02` + table at offset 7 | — |
| Read per-key colors | `86 00 00 01 00 80 01` | 378 bytes, planes R, G, B, then 6 zero bytes |
| Write per-key colors | `06 00 00 01 00 80 01` + planes at offset 7 | — |
| Read keymap | `83 <layer> 00 01 00 F8 01` | 504 bytes |
| Write keymap | `03 <layer> 00 01 00 F8 01` + 512 bytes at offset 7: the header declares 504 bytes (`F8 01`), the report carries 512, ending with `5A A5` at bytes 510–511 (verified on the keyboard) | — |
| Write macro table | `05 00 00 <pages> <page> <length, 16-bit LE>` + page at offset 7, one report per 512-byte page | — |
| Read macro table | `85 00 00 01 <page> 00 02` (not used by the driver) | the 512 bytes of the page |
| Factory reset | `11 <mode> 00 01 00 01 00` | none: the driver reads no answer (see [Factory reset](#factory-reset)) |

The driver waits 100 ms after a write. A full read or write takes about 20 ms.

## Wireless framing (Bluetooth and 2.4G)

Every packet, in both directions, is 19 bytes:

```
[cmd, total, index, len, d0 … d13, checksum]
checksum = (0x13 + sum(bytes[0:18])) % 256
```

`total` is the number of frames in the transfer, `index` the frame number, and `len` the data length in the low nibble (the high nibble carries a flag, such as the layer in keymap writes). Replies carry the checksum too, and the library drops frames whose checksum is wrong. In a logged settings reply to `44 01 00 10`, `len` was `1E` (`12` in the last frame), so its high nibble matched the request's; the UUID and battery replies to requests with nibble `0` had nibble `0`. No keymap or macro reply was logged, so it is not known whether they echo the layer or page, and the library does not check it.

- **Reads:** send one request. The keyboard answers with `total` frames carrying the same `cmd`.
- **Writes:** split the data into 14-byte chunks. The keyboard echoes each frame unchanged as an acknowledgement, and the next chunk is sent after the echo.

| Command | Request | Reply frames |
|---|---|---|
| UUID | `05 01 00 00` | 1 (data bytes 0–5: the UUID, big endian; the write check verified over 2.4G, not yet over Bluetooth with the current code) |
| Battery | `4A 00 00 00` | 1 (level, status) |
| Read settings | `44 01 00 10` | 10 |
| Write settings | cmd `04`, 128 bytes | echo per frame |
| Read effect colors | `49 01 00 10` | 35 (bytes 0–489 of the table) |
| Write effect colors | cmd `09`, 512 bytes (37 frames) | echo per frame |
| Read per-key colors | `42 01 00 00` | 27 (378 bytes: planes R, G, B) |
| Write per-key colors | cmd `02`, 512 bytes (37 frames; bytes 378–511 zero) | echo per frame |
| Read keymap | `41 01 00 (layer<<4)` | 36 (504 bytes) |
| Write keymap | cmd `01`, 512 bytes (37 frames), layer in the high nibble of every frame's `len` byte | echo per frame |
| Read macro table | `43 01 00 (page<<4)` (not used by the driver) | 37 (the 512 bytes of the page, then 6 bytes that are ignored) |
| Write macro table | cmd `03`, one transfer per 512-byte page (37 frames), page number in the high nibble of every frame's `len` byte | echo per frame |
| Factory reset | `06 01 00 <mode>` | 1 (see [Factory reset](#factory-reset)) |

The keyboard also sends unsolicited frames with `cmd = 0x0A`, see [Notifications](#notifications).

### Frame loss on long replies

The keyboard produces the reply frames about 4 ms apart, faster than it can push them over BLE, where one frame arrives about every 15 ms: in a 35-frame color table reply, frames 0, 4, 8, 12, … arrived, the first about 45 ms after the request and the last about 180 ms after it. Most frames are lost, and the losses are not random: frames 1–3 and 6 of the settings block arrive in roughly one request out of thirty. Asking for a starting frame does not work: requests with index byte 5 or 9, or with a total of 6 or 10, got the same frames as `44 01 00 10`, and the driver always repeats the same request. The only way to read a whole block is to repeat the request and merge the frames. The library re-asks right after each reply ends (0.15 s + 4 ms per frame): interleaved on the test keyboard, settings reads took 3–65 s (23 s on average) this way, against 21–105 s (57 s) with a 0.9 s interval; asking every 0.1 s, during the reply, was slower. The other long replies behave the same: with the library, the color table took 141 s, the per-key colors 29 s, the keymap layers 23–304 s and the macro table 243 s in one backup, identical to the 2.4G reads. The time varies widely from one read to the next. Writes are not affected, because each frame is acknowledged on its own. The 2.4G dongle uses the same framing without this loss: a full read of the settings block takes about 50 ms.

### Partial settings writes

A write declared as a one-frame transfer (`04 01 00 0E` + bytes 0–13) updates the first 14 bytes of the settings block and leaves the other 114 untouched (verified with a full read over the 2.4G dongle). A transfer declared with 10 frames that stops after the first one is ignored.

The keyboard stores a transfer when its last frame arrives (`index = total - 1`), and only the frames that were sent are changed. So any frame k can be written on its own as `04 (k+1) k 0E` + bytes 14k–14k+13: the other 114 bytes stay untouched (verified with full reads over the 2.4G dongle for frames 1 and 4). A frame sent with `index >= total` (for example `04 01 01 0E`) is acknowledged but ignored, and so is frame 1 of a declared 10-frame transfer.

This holds only while the last transfer the keyboard received was a settings write. After a color table write, a one-frame settings write (`04 02 01 0E` + bytes 14–27, unchanged) stored a different, older settings block instead (light effect 11, sleep level 2, bytes 56–57 `FF FF`, the same block each time), and the frame sent was not in it. A full settings read in between did not help; a full settings write did, after which one-frame writes worked again. The firmware probably assembles every transfer in one shared buffer and stores the whole buffer, checking it in some way for settings.

A per-key color write has the same effect: right after one, a one-frame settings write (`04 02 01 0E` + bytes 14–27, unchanged) changed 12 bytes of the block, among them the light effect and the sleep timer. A full settings write restored it, and full settings writes after a per-key write keep the block intact.

The per-key tests below explain this: a one-frame write patches a buffer that still holds the data of the last write transfer, whatever its command, and stores that buffer.

The rule for one-frame writes: they are safe only while the keyboard's last write transfer was a settings write. Any other write leaves its data in the buffer (color table, per-key colors, keymap, macros), in this session or an earlier one, also from the official driver. Reads do not refresh the buffer. A write left by an earlier session cannot be detected before a one-frame write stores it; a full settings write makes one-frame writes safe again.

Verified over Bluetooth on the keyboard: one-frame writes of frames 0, 1 and 4 (20 of frame 4 in a row) stored exactly the frame sent, and full reads before and after found the rest of the block unchanged.

The library does not use one-frame writes. On every connection a setter reads the whole block, changes the field, writes the whole block (a full transfer replaces the whole buffer, so nothing stale can be stored) and reads it back. Over Bluetooth this is slower than a one-frame write, but it does not depend on what an earlier session left in the buffer.

A write sent while the keyboard is still sending the frames of a read reply is ignored (no echo). After a read that stops early, read until no more reply frames arrive before writing (without this, the first write on the dongle took about 1.5 s, the time of one retry).

## Battery

The battery reply carries two bytes: the level in % and a status byte (wireless: data bytes 0 and 1 of the `4A` reply; USB: bytes 7 and 8). The driver stores the status as `battery_status` but never decodes or shows it for this keyboard (for other mice it reads bit 7 of the level as "charging", which does not apply here: the level byte was `0x64`). The test keyboard reported `64 01`, level 100 and status `1`, over the 2.4G dongle, with no USB data connection to the computer. Over USB, with the cable connected, the same keyboard reported level `0` and status `0x10` (`00 10`). Over Bluetooth it reported level 100 with status `0x10`, and `0x11` later in the same day. Unplugged, over Bluetooth, it reported status `1` again (three reads). So bit 4 (`0x10`) means the USB cable is plugged in, whatever the connection; the library reports it as `info()["cable"]`. Bit 0 was set without the cable at 100 % and once with it; its meaning (full or charged, perhaps) is not known. Over USB the level reads `0`, so the cable alone does not zero it.

## Notifications

The wireless keyboard and the dongle send unsolicited frames with `cmd = 0x0A`, in the usual 19-byte framing. The first data byte is the type:

| Frame | Meaning |
|---|---|
| `0A .. .. .. 02 ss` | keyboard online (`ss = 01`) or offline (any other value) on the dongle. The only type the driver handles: it emits "online changed" and, when online, identifies the keyboard again |
| `0A 01 00 04 05 ll ss 00` | battery level `ll` (%) and status `ss`, as in the battery reply. Not handled by the driver; seen on the dongle after the first request of a session (`0A 01 00 04 05 64 01 00`) |

Over 5 minutes of listening on the dongle, with the keyboard on and in use, no other notification came; the online/offline frame was not observed, since the keyboard could not be turned off during the test. Every reply reader of the library filters frames by `cmd`, so notifications arriving during a read are skipped there and queued for `notification()`. Over Bluetooth, nothing arrived in 15 s of listening. USB has no notifications.

## Factory reset

The driver's `reset_factory(mode)` sends `06 01 00 <mode>` over wireless and waits for a one-frame `06` answer; over USB it sends the feature report `11 <mode> 00 01 00 01 00` and reads nothing. Its only caller, the generic Device page ("Restore the device to the factory settings"), passes no argument, so the mode is always the default `0`; no other mode appears in the driver, and it does not say what the reset clears. The F75's own settings page does not use this command: its "restore" writes the driver's default keymap layer, colors and macros and a sleep timer from the computer. `factory_reset()` sends the driver's bytes only with `confirm=True`. It was never run on the test keyboard, in any mode: its bytes were checked against a fake HID device only.

## Settings block

128 bytes, the same layout on both connections.

| Offset | Meaning |
|---|---|
| 0 | macOS mode (`1` = on) |
| 1 | polling rate: `1` 250 Hz, `2` 500 Hz, `3` 1000 Hz |
| 3 | low latency (`3` = on, `1` = off; the keyboard was found with `2`, which the driver reads as off) |
| 9–10 | light effect, big endian |
| 14 | current connection: `0` USB, `1` 2.4G, `2` Bluetooth |
| 15 | Win key lock (`1` = locked) |
| 24 | sleep timer: `1` 30 s, `2` 1 min, `3` 90 s, `4` 2 min, `6` 3 min, `10` 5 min, `20` 10 min, `30` 15 min, `40` 20 min, `60` 30 min, `120` 60 min, `0` never |
| 56–57 | `0x83 0xFF` (the driver writes `0xFF 0xFF`) |
| 58 + 2k | brightness, speed of effect k + 1 (34 slots; the custom effect `277` has none) |
| 126–127 | end marker `0x5A 0xA5` |

The driver fills the other bytes with constants. This library never builds a block from scratch: it reads the current one, changes the fields it needs and writes it back.

The driver offers brightness and speed 1–4 on the F75. The keyboard's own Fn shortcuts step the brightness from 0 (minimum) to 9 (maximum), verified over USB on effect 1; the library accepts 0–9. The speed byte packs the speed in the high nibble and a color flag in the low nibble (for example `0x37`, speed 3, flag 7). The driver writes flag `7` when the effect uses its built-in colors and `0` when it uses its own color from the color table.

The keyboard's own shortcuts store other values: on the test keyboard the brightness bytes held 7–9 (finer steps of the 0–9 scale) and some flags were `4` or `6`. The meaning of those flags is not known yet (probably preset colors chosen on the keyboard).

## Color table

512 bytes, written by the driver whenever an effect color changes. The table holds 7 RGB presets per effect slot, in the order red, green, blue, yellow, magenta, cyan, white (`FF 00 00`, `00 FF 00`, … `FF FF FF`), for slots 0–22 (effect k at bytes 21k–21k+20). The driver's `offset_color` of effect k is 21k + 7 (the USB payload offset), so the effect's own color is the first preset, at bytes 21k–21k+2. Only effects 1, 2, 4, 5, 7, 8, 10, 11, 12 and 13 have one in the driver.

| Offset | Meaning |
|---|---|
| 21k – 21k+20 | 7 RGB presets of effect k; the first is the effect's own color |
| 483–489 | `03 00 00 00 00 77 01` in the driver (the test keyboard had `CD` instead of `77`; meaning unknown) |
| 490–505 | zeros |
| 506–507 | `5A A5`, as at the end of the settings block |
| 508–511 | zeros |

Wireless reads return 35 frames, bytes 0–489. The driver writes the whole table (37 frames), filled with its defaults plus the current colors, so a driver write resets the other presets. This library reads the table, changes the requested color and writes it back, with the driver's bytes 490–511 over wireless.

A one-frame write (`09 02 01 0E` + bytes 14–27) does not keep the other bytes: the keyboard stored the settings block in bytes 0–127, zeros after it and the sent frame in bytes 14–27. Color writes must send the whole table.

The color flag in the low nibble of an effect's speed byte selects what the effect shows: `7` its built-in colors, `0` its own color (the driver writes only these two). The keyboard's own shortcuts stored `4` and `6`, so `0`–`6` probably pick one of the 7 presets (not checked visually).

Over USB the read reply holds the whole 512-byte table at offset 7, after the echoed header, like every other USB read: on the test keyboard its bytes 0–489 matched the 2.4G read byte for byte, and bytes 490–511 held the driver's tail (`5A A5` at 506–507). The driver writes the table at report offset 7 too (`set_light_color` puts the color of effect k at report offset `offset_color` = 21k + 7, table byte 21k). Its USB read is wrong: `get_light_color` returns the reply without removing the header, and its store reads effect k at `reply[offset_color - 7]` = `reply[21k]`, 7 bytes early. The library reads and writes the table at offset 7 (an effect color write over USB changed exactly table bytes 21k–21k+2 and was restored).

## Per-key colors

The custom effect (`277`) shows one color per key, stored as 378 bytes: three 126-byte planes R, G, B. The key with light position p (from the key table below) has its color at bytes p − 8, 126 + p − 8 and 252 + p − 8. Wireless reads return 27 frames (378 bytes). The driver writes 512 bytes over wireless (37 frames, zeros after byte 377) and zeros for every position without a key, and reads the USB reply from offset 7. The USB headers ask for `0x0180` (384) bytes; the reply holds the 378 bytes, then 6 zeros. Verified over USB: reads match the 2.4G reads, and a write was read back.

The keys' own colors survive a change of effect: the test keyboard had ESC, WASD and the arrows in blue while it showed effect 1.

A one-frame write (`02 02 01 0E` + bytes 14–27) stores the frame and keeps the other bytes only when the last write transfer was also a per-key write. After a settings write, the other bytes of the first frames held the settings block (`00 03 03 02 00 00 04 04 07 00 01 20 01 00` …); after a color table write, they held the color table. So the firmware keeps the last write in one buffer, whatever its command, patches the frame into it and stores the whole buffer. The library always writes the whole planes, and a per-key write leaves the settings block untouched.

## Key table

The driver's `AULA_F75` layout (the F75 has device type `K2` and UUID `3298534883533` in the driver) lists 80 visible keys plus three hidden entries: two ISO keys (`0x32` at position 308, light 83; `0x64` at 312, light 84) and the knob (`0x0700001D` at 344, light 92). Each key has a keymap position and a light position. In the keymap, a key's 4 bytes start at position − 8; in the per-key colors, its color at light position − 8. For every key, position = 4 × light position − 24.

Two entries of the driver's layout are wrong: `0` has position 360 (that of End) and `' "` has position 328 and value `0x31` (those of `\`). The keymap read from the keyboard (`41 01 00 00`) has `0x27` at 252 and `0x34` at 284, as the formula gives. `aula.KEYS` uses the corrected positions.

## Keymap

Three layers: `0` default, `1` Fn1, `2` Fn2. Each holds 4 bytes per key, big endian, the key with keymap position p (from the key table) at bytes p − 8 to p − 5. Reads return 504 bytes, over USB (`0x01F8` in the header, layer in byte 1) and wireless (36 frames). Writes send 512 bytes: the layer, zeros for every position without a key, and `5A A5` at bytes 510–511. Over USB the write header still declares 504 bytes (`F8 01`, as in the read header) while the report carries all 512 at offset 7, like the driver; this was verified on the keyboard. Over wireless the layer goes in the high nibble of the `len` byte of every frame (`01 25 00 2E` … for layer 2). The USB commands were verified on the test keyboard: reads match the 2.4G reads byte for byte, and a write to layer 2 was read back.

Key values (byte 0 is the type):

| Type | Value | Meaning |
|---|---|---|
| `00` | `00 mm 00 uu` | HID keyboard usage `uu` with the modifier bits `mm` (`01` LCtrl, `02` LShift, `04` LAlt, `08` LWin, `10` RCtrl, `20` RShift, `40` RAlt, `80` RWin). A modifier alone is `00 mm 00 00`, a combination both, for example `00 04 00 2B` Alt+Tab. The driver's preset combinations put the key in byte 2 (`00 01 06 00` Ctrl+C), the keyboard's own in byte 3 |
| `01` | `01 bb 01 00` | mouse button `bb`: `1` left, `2` right, `3` middle, `4` back, `5` forward |
| `02` | `02 00 uu uu` | consumer (media) usage, for example `E2` mute, `E9` volume up, `CD` play/pause, `223` browser |
| `03` | `03 mm cc ss` | macro slot `ss`, played in mode `mm` (driver names: `1` circle, `cc` times; `4` repeat, while the key is held; `2` button, until any key is pressed), see [Macros](#macros) |
| `07`, `08` | — | keyboard functions in the Fn1 layer (for example `08 03 02 00` on F5, `07 00 00 04` on Esc); probably lighting and connection controls, not decoded |
| `0D` | `0D 00 00 00`, `0D 01 00 00` | Fn keys (`Fn` and `Fn1` in the driver) |

The default layer of the test keyboard is the 80 keys of the key table with their usual usages, plus the hidden ISO keys (`32` at 308, `64` at 312) and the knob (`07 00 00 1D` at 344). Fn1 holds the browser on F1, email on F2, Alt+Tab on F3, Win+E on F4, keyboard functions on F5 and F6, media keys on F7–F12 (previous, play/pause, next, mute, volume down, volume up), PrtSc, ScrLk and Pause on U, I and O, Insert on Del, Home on End and other keyboard functions. Fn2 is empty, and no key of the other layers switches to it.

The driver has no reset command for the keymap (the only reset is the [factory reset](#factory-reset), `06` wireless, `11` over USB). Its reset writes its own default table for the layer. For Fn1 that table differs from the keyboard's (no PrtSc, ScrLk, Pause, Insert or Home, and functions on keys that have none on the keyboard), and its default layer has the two wrong key positions above. `reset_layer()` writes the keymap read from the test keyboard instead (`aula.DEFAULT_KEYMAP`).

Keymap writes leave the settings block, color table and per-key colors untouched, and full settings writes after a keymap write work (verified over the 2.4G dongle). A write to one layer leaves the other two unchanged. A layer write over the dongle takes about 1 s (37 acknowledged frames).

## Macros

The driver keeps the macros on the computer and writes the whole table to the keyboard after every keymap write that has macros (none when the list is empty). Macro k of its list is slot k; a key plays it with the value `03 mm cc ss` above.

The table starts with a header of 4 bytes per macro, `[offset, length]` as 16-bit little endian numbers, offsets counted from the start of the table (the first is 4 × the number of macros). Each macro is `[name length, name in UTF-8, events]`, and its length covers all of it. A zeroed table has no macros. The library treats a header as invalid when it lists more than 256 macros, its first offset is not a multiple of 4, or a macro starts inside the header or ends past 16 pages: it then reads page 0 only and `decode_macros()` raises.

Each event takes 4 bytes:

| Byte | Meaning |
|---|---|
| 0 | high nibble: `0` key down, `8` key up, `1` modifier down, `9` modifier up, `2` mouse button down, `A` mouse button up; low nibble: delay bits 16–19 |
| 1–2 | delay bits 8–15 and 0–7 |
| 3 | HID usage for keys; `E0`–`E7` for modifiers (LCtrl, LShift, LAlt, LWin, RCtrl, RShift, RAlt, RWin); a bit mask for mouse buttons (`1` left, `2` right, `4` middle, `8` back, `10` forward) |

The delay (20 bits, in milliseconds) is the pause after the event: the driver's recorder stores the time until the next event. The driver allows 150 events per macro and sets no limit on the number of macros. Its playback modes are "loop until the key is released" (`repeat`, `4`), "loop until any key is pressed" (`button`, `2`) and "loop times" (`circle`, `1`, played `cc` times); new macros default to `circle` once.

The table is written in 512-byte pages. Over wireless each page is a cmd `03` transfer with the page number in the high nibble of every frame's `len` byte, so at most 16 pages (8192 bytes). The driver sends the last page with its true length; the library pads it to 512 bytes with zeros. With no macros the driver writes nothing, while `set_macros([])` writes one zeroed page, which clears the table. The driver writes the pages in order. For a table of more than one page the library writes a zeroed page 0 first (an empty table), then pages 1 and up, then the real page 0, so a write that fails partway leaves the old or an empty table, never the new header over old pages. Writing the pages last to first would save a write, but no log shows that the keyboard accepts pages out of order; the extra page-0 write was tested only against fake devices. Over USB each page is one report with header `05 00 00 <pages> <page> <length LE>`; the driver does not wait for an answer.

The driver never reads the macros back. Following the pattern of the other reads (`41`, `42`, `44`, `49` for writes `01`, `02`, `04`, `09`), `43 01 00 (page<<4)` returns 37 frames: the 512 bytes of the page, then 6 bytes that the library ignores. The test keyboard returned zeros for pages 0–2 before any macro was written. After writing a one-page and a two-page table, both pages read back as written, also after a keymap and a settings write in between, so the read returns the stored table and not the last write buffer (verified over the 2.4G dongle).

Over USB, `85 00 00 01 <page> 00 02` (the read counterpart of `05`, like `83` for `03`) returns the stored page named by header byte 4 at offset 7 of the reply, after the echoed header. Before any USB macro write, page 0 of the empty table read as zeros. A one-page table (25 bytes) and a two-page table (632 bytes) written with `05` read back byte for byte as written; byte 1 (`00` or `01`) and the page total in byte 3 (`01` or `02`) did not change the reply. Pages past the end of the table keep older data: page 1 held 144 non-zero bytes before any USB write, so the library, like the wireless read, stops reading at the end of the macros the header lists. Writing an empty table read back as one zeroed page. The settings block, color table, per-key colors and keymap layers were unchanged afterwards.

Macro writes leave the settings block, color table, per-key colors and the three keymap layers untouched (verified over the 2.4G dongle). A one-page write takes about 0.8 s, a two-page write about 1.4 s. The macros were not played, so the playback modes and delays were not checked on the keyboard.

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
