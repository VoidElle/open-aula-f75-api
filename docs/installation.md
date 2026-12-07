# Installation

## 1. What you need

- Python 3.10 or later, on macOS (tested), Windows or Linux (untested).
- The AULA F75, connected with a USB **data** cable, the 2.4G dongle, or paired over Bluetooth.

## 2. Get the code

```bash
git clone https://github.com/VoidElle/open-aula-f75-api.git
cd open-aula-f75-api
```

## 3. Create the environment

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
```

This installs the `open_aula_f75_api` package (the `open-aula-f75-api` project, not on PyPI) and its only dependency, [hidapi](https://pypi.org/project/hidapi/). On Windows, use `py -m venv .venv` and `.venv\Scripts\pip install -e .`, then use `.venv\Scripts\python` wherever this guide says `.venv/bin/python`.

On Linux, give your user access to the keyboard's hidraw nodes, then unplug and replug it:

```bash
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", TAG+="uaccess"
KERNEL=="hidraw*", KERNELS=="*3554:FA07*", TAG+="uaccess"
KERNEL=="hidraw*", KERNELS=="*3554:FA09*", TAG+="uaccess"' | sudo tee /etc/udev/rules.d/70-aula-f75.rules
sudo udevadm control --reload-rules
```

## 4. Check the connection

```bash
.venv/bin/python examples/info.py
```

```
connection     2.4G
battery        100
battery_status 1
cable          False
mac_mode       False
polling_rate   1000
low_latency    False
light_effect   1
effect name    always on
```

## 5. Take a backup

```bash
.venv/bin/python examples/backup_restore.py backup backup.json
```

Over Bluetooth a backup takes many minutes. The file can be restored over any connection with `backup_restore.py restore backup.json`.
