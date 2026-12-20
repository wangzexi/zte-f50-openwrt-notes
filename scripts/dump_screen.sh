#!/bin/sh
# The F50 has no physical screen, but Android still renders its UI to an
# internal framebuffer (that's what every screen-less Android device, TV
# box, or car unit relies on). This dumps the current screen's clickable
# elements as text, via `adb shell uiautomator dump`, so you can navigate
# Magisk / Settings purely from text without ever taking a screenshot.
#
# Usage: ANDROID_SERIAL=<serial> ./dump_screen.sh [tap X Y] [key KEYCODE]
#   dump_screen.sh                 # just dump the current screen
#   dump_screen.sh tap 390 506     # tap then dump
#   dump_screen.sh key KEYCODE_BACK

export PATH=/opt/homebrew/bin:$PATH
S="${ANDROID_SERIAL:?set ANDROID_SERIAL}"

if [ "$1" = tap ]; then
  adb -s "$S" shell input tap "$2" "$3"
  sleep "${4:-2}"
elif [ "$1" = key ]; then
  adb -s "$S" shell input keyevent "$2"
  sleep 2
fi

adb -s "$S" shell uiautomator dump /sdcard/u.xml >/dev/null
adb -s "$S" shell cat /sdcard/u.xml | python3 -c '
import sys, re
for node in re.findall(r"<node [^>]*>", sys.stdin.read()):
    g = lambda k: (re.search(k + "=\"([^\"]*)\"", node) or [0, ""])[1]
    text = (g("text") or g("content-desc"))[:70]
    if text or g("clickable") == "true":
        checked = "checked" if g("checked") == "true" else ""
        print(repr(text), g("bounds"), checked)
'
