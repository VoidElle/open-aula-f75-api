# Troubleshooting

| Symptom | Fix |
|---|---|
| `AulaError: AULA F75 not found (USB, 2.4G or Bluetooth)` | Check the cable is a data cable and the keyboard is in wired mode, that the switch is on 2.4G with the dongle plugged in, or that it is paired and connected over Bluetooth |
| `AulaError: could not read settings` (also the color table, per-key colors, keymap, macro table) | Over Bluetooth a read gives up after `TIMEOUT` (600 s) without every frame; over 2.4G after 5 s. Retry. Nothing partial is returned or written |
| `AulaError: notifications are only sent over the 2.4G dongle and Bluetooth` | `notification()` has nothing to read over USB |
| `AulaError: factory_reset() erases the keyboard's configuration` / `ValueError: invalid reset mode` | Pass `confirm=True`, and only mode `0`. Take a backup first |
| `AulaError: device UUID ... is not an AULA F75` | The keyboard is another model with the same USB IDs, or (wireless) it did not answer the UUID request (`None`). Nothing was written. If it is an F75 variant you want to try, use `connect(check_model=False)` and take a backup first |
| `AulaError: refusing to write layer 0 without a Fn key` | Layer 0 must keep a Fn key: put `"FN"` on another key first, then remap the old one |
| `AulaError: USB transfer of command 0x.. failed` | hidapi could not reach the keyboard (unplugged, or held by another program). Reconnect the cable and retry. A read that gets no valid reply gives `could not read ...` instead |
