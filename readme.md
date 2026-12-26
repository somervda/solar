# Solar Shed

Solar Shed runs on a Raspberry Pi connected to a Renogy charge controller. It monitors battery charge and solar generation, logs hourly readings, and manages power to a webcam and an amateur radio rig. A FastAPI service exposes readings, power controls, and settings over HTTP. See the [project videos](https://www.lupincorp.com/blogs?panel=solarShed).

## Major modules

| Module | Role |
| --- | --- |
| [`solarwww/solarwww.py`](solarwww/solarwww.py) | FastAPI application served by Uvicorn. |
| [`solardaemon/solardaemon.py`](solardaemon/solardaemon.py) | Polls the charge controller each minute, writes hourly summaries, and applies power-management rules. |
| [`shared/renogy.py`](shared/renogy.py) | Reads the Renogy controller using Modbus RTU over `/dev/serial0`. |
| [`shared/solarrelay.py`](shared/solarrelay.py) | Controls GPIO relays for the webcam and radio and manages the Mumble client and Hamlib's `rigctld` process. |
| [`shared/solarcache.py`](shared/solarcache.py) | Reads and writes the settings and device state shared by the API and daemon in `shared/solarcache.json`. |
| [`shared/solarlogger.py`](shared/solarlogger.py) | Reads and writes daily telemetry files in `logs/`. |
| [`shared/settings.py`](shared/settings.py) | Configures the host used by `rigctld` and Mumble and the default X display. |
| [`working/`](working/) | Hardware experiments and Raspberry Pi setup notes. |

## Set up a Raspberry Pi

1. Follow the [Raspberry Pi setup notes](working/rpi-setup.md) to enable the hardware serial port without a serial login shell and to configure the daemon and optional Mumble and radio hardware. Run the daemon and API as the same user, with access to the serial port and GPIO. Then add the power-saving settings in [Reduce power demand](#reduce-power-demand) to `/boot/firmware/config.txt`.
2. Clone the repository to `/home/pi/solar`. If you already have a checkout there, update it with `git -C /home/pi/solar pull --ff-only` so it includes the FastAPI code and the top-level `requirements.txt`. The shared cache and log modules currently use absolute paths under `/home/pi/solar`. If you deploy elsewhere, update those paths as well as the commands below.
3. Install the Python dependencies and create the log directory as the service user. The virtual environment uses the Raspberry Pi OS GPIO package.

   ```sh
   sudo apt update && sudo apt install python3-venv python3-rpi.gpio
   ```

   Continue once both APT commands succeed:

   ```sh
   cd /home/pi/solar &&
   python3 -m venv --system-site-packages .venv &&
   .venv/bin/python -m pip install -r requirements.txt &&
   mkdir -p logs
   ```

4. Set `HOST` in `shared/settings.py` to the hostname used by your radio and Mumble setup. If you are migrating an existing installation, make sure the service user can write `shared/solarcache.json` and `logs/`.

### Reduce power demand

Edit `/boot/firmware/config.txt` (on older Raspberry Pi OS releases this is `/boot/config.txt`) and add the following settings to the `[all]` section:

```
[all]
enable_uart=1
# Disable Blue Tooth
dtoverlay=disable-bt

# Disable the red Power LED (Rev 1.2)
dtparam=pwr_led_trigger=none
dtparam=pwr_led_activelow=off

# Disable the green Activity LED
dtparam=act_led_trigger=none
dtparam=act_led_activelow=off

# Disable the Ethernet port LEDs
dtparam=eth_led0=14
dtparam=eth_led1=14
```

These settings keep the serial port enabled for the Renogy controller, turn off Bluetooth, and switch off the on-board LEDs, which reduces power demand. Reboot to apply them.

### If APT says a release file is not valid yet

Check the Pi's clock with `date -u` and `timedatectl status`. If it is behind, enable network time with `sudo timedatectl set-ntp true` and wait for the clock to show the correct date and time. If network time is unavailable, set the clock from a trusted time source before retrying APT.

Rerun `sudo apt update` before installing `python3-venv`. A failed update can leave old package lists that point to a package version the repository no longer serves. Once `python3-venv` is installed, rerun the virtual environment command; it can reuse the `.venv` directory left by the failed attempt.

### If Git refuses to overwrite a local `requirements.txt`

The FastAPI update adds a tracked `requirements.txt`. If Git reports that a local untracked copy blocks the update, move that copy to a backup outside the checkout and pull again:

```sh
cd /home/pi/solar &&
backup_dir=$(mktemp -d "$HOME/solar-requirements.XXXXXX") &&
mv -- requirements.txt "$backup_dir/" &&
printf 'Saved local requirements to %s/requirements.txt\n' "$backup_dir" &&
git pull --ff-only &&
.venv/bin/python -m pip install -r requirements.txt
```

## Run the API

From `/home/pi/solar`, start Uvicorn:

```sh
.venv/bin/python -m uvicorn --app-dir shared solarwww.solarwww:app --interface asgi3 --lifespan on --host 0.0.0.0 --port 8000
```

In another shell on the Pi:

```sh
curl http://127.0.0.1:8000/api/cache
curl http://127.0.0.1:8000/api/renogystatus
curl http://127.0.0.1:8000/api/renogyhistory
```

Interactive API docs are at `http://127.0.0.1:8000/docs`. The API keeps the `/api` prefix used by the old deployment. History endpoints (`renogyhistory` and `panelhistory`) accept optional `/start` or `/start/end` segments as Unix epoch seconds and default to the last 24 hours. The existing webcam, radio, Mumble, and cache-setting controls still use GET.

### If Uvicorn reports a missing `start_response` argument

`start_response` is a WSGI argument. This error means Uvicorn loaded a WSGI application, which can happen if the Pi still has the old Flask version of `solarwww.py`. Stop the running server and check the app that Python imports from the checkout:

```sh
cd /home/pi/solar &&
git pull --ff-only &&
PYTHONPATH=shared .venv/bin/python -c 'import solarwww.solarwww as module; print(module.__file__); print(type(module.app))'
```

This should print `/home/pi/solar/solarwww/solarwww.py` and `<class 'fastapi.applications.FastAPI'>`. If you see a Flask app at that path even after pulling, check `git status --short` for a local copy of the old file before replacing it. Once the import is correct, restart Uvicorn using the command above. It requires the ASGI lifespan protocol so an incompatible app fails at startup.

### Serve the web UI

Copy the built Angular files into `/home/pi/solar/solarui/` so `index.html` is at `/home/pi/solar/solarui/index.html` and its CSS, JavaScript, and other assets are alongside it or in their original subdirectories. The UI build is maintained separately and is not tracked in this repository. Set the UI's API base URL to `/api` so the page and API use the same origin.

Restart `solarwww.service` after deploying the UI, then open `http://solar.local:8000/`. If the `solarui/` directory is absent at startup, the API and `/docs` are still available and `/` returns HTTP 404.

The example command and service use `--host 0.0.0.0` to listen on all IPv4 interfaces. Clients use the Pi's hostname or actual IP address. For a UI served from a different origin, set `SOLAR_CORS_ORIGINS` to a comma-separated list of allowed origins (for example, `http://localhost:4200`). The API has no authentication, so restrict direct access to a trusted network.

If you previously installed the service with `--host 127.0.0.1`, run `sudo systemctl edit --full solarwww.service` and change it to `--host 0.0.0.0` in `ExecStart`. Run `sudo systemctl daemon-reload` and `sudo systemctl restart solarwww.service`. Check that `sudo ss -ltnp 'sport = :8000'` shows `0.0.0.0:8000`, then try `curl -4 -i http://solar.local:8000/api/cache` from another machine.

To keep the existing port 80 URL (`http://solar.local/`), configure its web server to forward requests to Uvicorn on port 8000, preserving the request path. When migrating from Apache, remove the old `WSGIScriptAlias /api` and associated mod_wsgi configuration from the active site. Request logs go to Uvicorn's output.

If Angular reports HTTP status `0` but the API works with `curl`, check the page origin in the browser console with `window.location.origin`. `http://solar.local` (port 80) and `http://solar.local:8000` are different origins. Open the UI on port 8000 and use `/api` as the API base URL, or set `SOLAR_CORS_ORIGINS` to the exact origin of the separately served page. For example, use `http://solar.local` for the port 80 site. Restart the service after changing the environment variable.

### Start at boot

After testing the foreground command, stop it and save the following as `/etc/systemd/system/solarwww.service`. This unit assumes the checkout is owned by `pi`.

```ini
[Unit]
Description=Solar Shed API
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/solar
ExecStart=/home/pi/solar/.venv/bin/python -m uvicorn --app-dir shared solarwww.solarwww:app --interface asgi3 --lifespan on --host 0.0.0.0 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

For a separate UI, add `Environment="SOLAR_CORS_ORIGINS=http://localhost:4200"` under `[Service]`, using your UI's origin.

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now solarwww.service
sudo journalctl -u solarwww.service -f
```

If Uvicorn reports `address already in use`, check the listener with `sudo ss -ltnp 'sport = :8000'`. If the foreground test server is still running, stop it with `Ctrl+C` in its own terminal, then run `sudo systemctl restart solarwww.service` and `systemctl is-active solarwww.service`. Pressing `Ctrl+C` in `journalctl -f` only stops the log viewer. If another application needs port 8000, choose a different port in the unit and update any clients or proxy to match.

Run `solardaemon` separately to collect history and apply the automatic rules. See the [daemon service setup](working/rpi-setup.md#set-up-solardaemon).
