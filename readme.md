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

1. Follow the [Raspberry Pi setup notes](working/rpi-setup.md) to enable the hardware serial port without a serial login shell and to configure the daemon and optional Mumble and radio hardware. Run the daemon and API as the same user, with access to the serial port and GPIO.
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
.venv/bin/python -m uvicorn --app-dir shared solarwww.solarwww:app --interface asgi3 --lifespan on --host 127.0.0.1 --port 8000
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

### Connect an existing UI

The Angular UI is maintained separately. Update its API base URL to `http://<pi-host>:8000/api` if it connects directly, and bind Uvicorn to the Pi's LAN IP instead of `127.0.0.1`. For a UI served from a different origin, set `SOLAR_CORS_ORIGINS` to a comma-separated list of allowed origins (for example, `http://localhost:4200`). The API has no authentication, so restrict direct access to a trusted network.

To keep an existing same-origin UI URL, forward `/api/` from its web server to Uvicorn, preserving the `/api/` prefix. When migrating from Apache, remove the old `WSGIScriptAlias /api` and associated mod_wsgi configuration from the active site. Uvicorn listens on port 8000 in this example; update any client or proxy that still points to the old listener. Request logs go to Uvicorn's output.

### Start at boot

After testing the foreground command, stop it and save the following as `/etc/systemd/system/solarwww.service`. This unit assumes the checkout is owned by `pi`.

```ini
[Unit]
Description=Solar Shed API
After=network.target

[Service]
User=pi
WorkingDirectory=/home/pi/solar
ExecStart=/home/pi/solar/.venv/bin/python -m uvicorn --app-dir shared solarwww.solarwww:app --interface asgi3 --lifespan on --host 127.0.0.1 --port 8000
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

Run `solardaemon` separately to collect history and apply the automatic rules. See the [daemon service setup](working/rpi-setup.md#set-up-solardaemon).
