#!/bin/bash
# On the virtual phone: does the app install, start and stay alive?
set -e
id=io.github.stiamon77.freelibrary
adb install -r try.apk
adb logcat -c
adb shell monkey -p "$id" -c android.intent.category.LAUNCHER 1 >/dev/null
sleep 25
adb exec-out screencap -p > screen.png
adb logcat -d | grep -E "FATAL EXCEPTION|AndroidRuntime: |ERR_|Uncaught" | head -40 || true
adb shell pidof "$id" || { echo 'The app has stopped'; exit 1; }
# the page inside is drawn: its text is what a screen reader would get
adb shell uiautomator dump /sdcard/ui.xml >/dev/null
adb shell cat /sdcard/ui.xml > ui.xml
grep -o 'text="[^"]\+"' ui.xml | head -30
grep -q 'Free Library' ui.xml || { echo 'The first screen is not there'; exit 1; }
