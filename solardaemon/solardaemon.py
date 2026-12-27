from renogy import Renogy
from solarlogger import SolarLogger
from solarrelay import SolarRelay
from solarcache import SolarCache
import time

_lastMainLoop = time.gmtime(time.time())
_loopCnt = 0
_batteryCapacity = 0
_solarPower = 0
_solarVolts = 0
_solarAmps = 0
_outputPower = 0

_modeBoost = 0
_modeFloat = 0

_lastBatteryCapacityRule = True
_lastWebcamRunAtNightRule = True

# If the webcam is cut off because battery capacity is too low, keeping it off for
# this many cycles (one cycle is one minute) stops it flapping back on when the
# controller reports the higher battery level available with the webcam off.
_WEBCAM_LOW_POWER_COOLDOWN = 15
_webcamLowPowerCooldown = 0


def main():
    initialize()
    while True:
        if _lastMainLoop.tm_hour != time.gmtime(time.time()).tm_hour:
            # Hour changed since last loop
            writeLog()
        updateState()
        time.sleep(60)


def initialize():
    print("Initialize")
    # Turn off extra devices when starting up
    sr = SolarRelay()
    sr.webcamOff()
    sr.rigOff()


def writeLog():
    global _lastMainLoop
    global _loopCnt
    global _batteryCapacity
    global _solarPower
    global _solarVolts
    global _solarAmps
    global _outputPower
    global _modeBoost
    global _modeFloat

    print("writeLog {}".format(_lastMainLoop.tm_hour))
    # Write log entry - use running totals averaged over the last hour
    sl = SolarLogger()
    if _loopCnt > 0:
        sl.writeData(round(_batteryCapacity / _loopCnt, 3), round(_solarPower /
                     _loopCnt, 3), round(_outputPower / _loopCnt, 3),
                     round(_solarAmps / _loopCnt,
                           3), round(_solarVolts / _loopCnt, 3),
                     round(_modeBoost * 100/_loopCnt, 0), round(_modeFloat * 100/_loopCnt, 0))
    # Reset data for collection over next hour
    _loopCnt = 0
    _batteryCapacity = 0
    _solarPower = 0
    _outputPower = 0
    _solarAmps = 0
    _solarVolts = 0
    _modeBoost = 0
    _modeFloat = 0
    _lastMainLoop = time.gmtime(time.time())


def updateState():
    # Add renogy power stats to the running totals
    # Check power rules and modify power usage if needed
    global _loopCnt
    global _batteryCapacity
    global _solarPower
    global _solarVolts
    global _solarAmps
    global _outputPower
    global _modeBoost
    global _modeFloat
    global _lastBatteryCapacityRule
    global _lastWebcamRunAtNightRule
    global _webcamLowPowerCooldown

    r = Renogy()
    if _loopCnt > 0:
        print("updateState {} {} {} {} {} {} {} {}".format(time.strftime("%x %X", time.localtime(time.time())),
                                                           _loopCnt, round(r.batteryCapacity, 3), round(
                                                               r.solarPower, 3),
                                                           round(r.outputPower, 3), r.chargingModeDesc,  round(r.solarVolts, 3),  round(r.solarAmps, 3)))
    else:
        print("updateState ")
    # Perform management functions each minute
    _loopCnt += 1
    _batteryCapacity += r.batteryCapacity
    _solarPower += r.solarPower
    _solarVolts += r.solarVolts
    _solarAmps += r.solarAmps
    _outputPower += r.outputPower
    #  Add to the charging mode trackers (Only track float and boast)

    if r.chargingMode == 4:  # Boost
        _modeBoost += 1
    elif r.chargingMode == 5:  # Float
        _modeFloat += 1

    # **** webcam power rules  ***
    sc = SolarCache()
    # Start from the target state of webcam normally on, the rules below
    # adjust it as needed
    webcamTargetState = True
    info = ""
    if r.batteryCapacity < sc.powerSaveLevel:
        # Battery Power is too low, turn off webcam
        info += "batteryCapacity "
        webcamTargetState = False
        # Start (or restart) the low power cooldown. The battery level rises
        # when the webcam is switched off, so without this the webcam would
        # flap back on and off every cycle while the level hovers around the
        # power save threshold.
        _webcamLowPowerCooldown = _WEBCAM_LOW_POWER_COOLDOWN
    elif _webcamLowPowerCooldown > 0:
        # Battery has recovered but the low power cooldown is still running,
        # keep the webcam off until the cooldown expires
        _webcamLowPowerCooldown -= 1
        info += "lowPowerCooldown:" + str(_webcamLowPowerCooldown) + " "
        webcamTargetState = False
    if not sc.webcamRunAtNight and r.chargingMode == 0:
        # Looks like its night time because no power being generated
        info += "webcamRunAtNight "
        webcamTargetState = False
    if sc.webcamTurnOffTime is not None:
        currentHour = time.localtime(time.time()).tm_hour
        # Turn off time only valid between 6PM and 6AM (Note - based on local times, not gmt time)
        if currentHour <= 6 or currentHour >= 18:
            # Some tricky conditions due to hour in scope may role over to next day for turning off in evening
            if (sc.webcamTurnOffTime >= 18 and (currentHour >= sc.webcamTurnOffTime or currentHour <= 6)) \
                    or (sc.webcamTurnOffTime <= 6 and (currentHour >= sc.webcamTurnOffTime)):
                info += "webcamTurnOffTime:" + str(currentHour) + " "
                webcamTargetState = False
    if sc.webcamExpiry is not None:
        if sc.webcamExpiry >= time.time():
            # Webcam expired still in future, overrides any other rules so leave on
            info += "webcamExpiryForcedOn "
            webcamTargetState = True
        else:
            # webcam expiry is expired so clear it out (webcam is no longer being forced on)
            # webcam state is based on the other rules
            sc.webcamExpiry = None
            sc.writeCache()

    # Check if we need to change the webcam state
    sr = SolarRelay()
    if sc.webcamOn != webcamTargetState:
        print("Rule Fired: " + info)
        print(sc.webcamOn)
        print(webcamTargetState)
        if webcamTargetState:
            sr.webcamOn()
        else:
            sr.webcamOff()

    # **** rig power rules  ***
    if sc.rigExpiry is not None:
        if sc.rigExpiry > time.time():
            # Rig expiry still in future, overrides any other rules so leave on
            if sc.rigOn == False:
                print("rig On rule")
                # This shouldn't occur
                sr.rigOn()
        else:
            # Rig is expired
            print("rig Off rule")
            if sc.rigOn:
                sr.rigOff()


# ************ Run solardaemon ************
main()
