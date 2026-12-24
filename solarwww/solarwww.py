import os
import socket
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from renogy import Renogy
from solarlogger import SolarLogger
from solarrelay import SolarRelay
from solarcache import SolarCache
import settings


app = FastAPI(title="Solar Shed API")
api = APIRouter(prefix="/api")

cors_origins = [
    origin.strip()
    for origin in os.getenv("SOLAR_CORS_ORIGINS", "").split(",")
    if origin.strip()
]
if cors_origins:
    app.add_middleware(CORSMiddleware, allow_origins=cors_origins)


@api.get("/renogystatus")
def renogystatus():
    r = Renogy()
    data = {}
    data["batteryCapacity"] = r.batteryCapacity
    data["batteryVoltage"] = r.batteryVoltage
    data["solarPower"] = r.solarPower
    data["solarVolts"] = r.solarVolts
    data["solarAmps"] = r.solarAmps
    data["outputPower"] = r.outputPower
    data["outputVoltage"] = r.outputVoltage
    data["outputCurrent"] = r.outputCurrent
    data["chargingMode"] = r.chargingMode
    data["chargingModeDesc"] = r.chargingModeDesc
    return data


def history_bounds(start, end):
    now = int(time.time())
    return (
        now - (24 * 60 * 60) if start is None else int(start),
        now if end is None else int(end),
    )


@api.get("/renogyhistory/{start}/{end}")
@api.get("/renogyhistory/{start}")
@api.get("/renogyhistory")
def renogyhistory(start: Optional[str] = None, end: Optional[str] = None):
    try:
        start_time, end_time = history_bounds(start, end)
    except ValueError:
        return PlainTextResponse("Start/End values not integer(s).", status_code=400)
    log = SolarLogger().getLogData(start_time, end_time)
    data = []
    for entry in log.splitlines():
        fields = entry.split("\t")
        if len(fields) >= 4:
            data.append([int(fields[0]), float(fields[1]), float(fields[2]), float(fields[3])])
    return data


@api.get("/panelhistory/{start}/{end}")
@api.get("/panelhistory/{start}")
@api.get("/panelhistory")
def panelhistory(start: Optional[str] = None, end: Optional[str] = None):
    try:
        start_time, end_time = history_bounds(start, end)
    except ValueError:
        return PlainTextResponse("Start/End values not integer(s).", status_code=400)
    log = SolarLogger().getLogData(start_time, end_time)
    data = []
    for entry in log.splitlines():
        fields = entry.split("\t")
        if len(fields) == 8:
            data.append([int(fields[0]), float(fields[5]), float(fields[6]), float(fields[7])])
    return data


@api.get("/webcam/{state}", response_class=PlainTextResponse)
def webcam(state: str):
    if state not in ("on", "off"):
        return PlainTextResponse("Webcam value must be on or off", status_code=400)
    sr = SolarRelay()
    if state == "on":
        sr.webcamOn(True)
    else:
        sr.webcamOff()
    return ""


@api.get("/rig/{state}", response_class=PlainTextResponse)
def rig(state: str):
    if state not in ("on", "off"):
        return PlainTextResponse("Rig value must be on or off", status_code=400)
    sr = SolarRelay()
    if state == "on":
        rigState = sr.rigOn(True)
        if rigState:
            return PlainTextResponse(rigState, status_code=400)
    else:
        sr.rigOff()
    return ""


@api.get("/mumble/{state}", response_class=PlainTextResponse)
def mumble(state: str):
    if state not in ("on", "off"):
        return PlainTextResponse("Mumble value must be on or off", status_code=400)
    sr = SolarRelay()
    if state == "on":
        mumbleState = sr.mumbleOn()
        if mumbleState:
            return PlainTextResponse(mumbleState, status_code=400)
    else:
        sr.mumbleOff()
    return ""


@api.get("/mumble", response_class=PlainTextResponse)
def mumbleState():
    sr = SolarRelay()
    return sr.getMumbleState()


@api.get("/cache")
def cache():
    sc = SolarCache()
    data = {}
    data["powerSaveLevel"] = sc.powerSaveLevel
    data["webcamRunAtNight"] = sc.webcamRunAtNight
    data["webcamTurnOffTime"] = sc.webcamTurnOffTime
    data["webcamExpiryMinutes"] = sc.webcamExpiryMinutes
    data["webcamExpiry"] = sc.webcamExpiry
    data["webcamOn"] = sc.webcamOn
    data["rigExpiryMinutes"] = sc.rigExpiryMinutes
    data["rigExpiry"] = sc.rigExpiry
    data["rigOn"] = sc.rigOn
    return data


@api.get("/cache/powerSaveLevel/{value}", response_class=PlainTextResponse)
def powerSaveLevel(value: str):
    try:
        _value = int(value)
    except ValueError:
        return PlainTextResponse("Value is not integer.", status_code=400)
    if _value < 0 or _value > 100:
        return PlainTextResponse("Invalid Value: Must be 0-100", status_code=400)
    sc = SolarCache()
    sc.powerSaveLevel = _value
    sc.writeCache()
    return ""


@api.get("/cache/webcamTurnOffTime/{value}", response_class=PlainTextResponse)
def webcamTurnOffTime(value: str):
    if value == "None":
        # Special value to reset the value
        sc = SolarCache()
        sc.webcamTurnOffTime = None
        sc.writeCache()
        return ""
    try:
        _value = int(value)
    except ValueError:
        return PlainTextResponse("Value is not integer.", status_code=400)
    if _value < 0 or (_value > 6 and _value < 18) or _value > 23:
        return PlainTextResponse(
            "Invalid Value: Must be an hour between 6PM and 6AM (18-23 or 0-6)",
            status_code=400,
        )
    sc = SolarCache()
    sc.webcamTurnOffTime = _value
    sc.writeCache()
    return ""


@api.get("/cache/webcamRunAtNight/{value}", response_class=PlainTextResponse)
def webcamRunAtNight(value: str):
    if value not in ("True", "False"):
        return PlainTextResponse("Value is not True or False.", status_code=400)
    sc = SolarCache()
    sc.webcamRunAtNight = value == "True"
    sc.writeCache()
    return ""


@api.get("/cache/webcamExpiryMinutes/{value}", response_class=PlainTextResponse)
def webcamExpiryMinutes(value: str):
    try:
        _value = int(value)
    except ValueError:
        return PlainTextResponse("Value is not integer.", status_code=400)
    if _value <= 0 or _value > 180:
        return PlainTextResponse("Invalid Value: Must be 1-180 minutes", status_code=400)
    sc = SolarCache()
    sc.webcamExpiryMinutes = _value
    sc.writeCache()
    return ""


@api.get("/cache/rigExpiryMinutes/{value}", response_class=PlainTextResponse)
def rigExpiryMinutes(value: str):
    try:
        _value = int(value)
    except ValueError:
        return PlainTextResponse("Value is not integer.", status_code=400)
    if _value <= 0 or _value > 180:
        return PlainTextResponse("Invalid Value: Must be 1-180 minutes", status_code=400)
    sc = SolarCache()
    sc.rigExpiryMinutes = _value
    sc.writeCache()
    return ""


@api.get("/rigctl/{operation}", response_class=PlainTextResponse)
def rigctl(operation: str):
    try:
        with socket.create_connection((settings.HOST, 4532), timeout=5) as connection:
            connection.sendall(("\\" + operation).encode("utf-8"))
            connection.shutdown(socket.SHUT_WR)
            reply = connection.recv(4096)
        if reply:
            return reply.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        pass
    return PlainTextResponse("rigctl failed:", status_code=500)


app.include_router(api)

ui_directory = Path(__file__).resolve().parents[1] / "solarui"
if ui_directory.is_dir():
    app.mount("/", StaticFiles(directory=ui_directory, html=True), name="solarui")
