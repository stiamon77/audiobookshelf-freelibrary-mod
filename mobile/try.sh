#!/bin/bash
# On the virtual phone: does the app start and stay alive, and does it update itself?
set -e
id=io.github.stiamon77.freelibrary
new=$(cat mobile/VERSION)

version() { adb shell dumpsys package "$id" | grep -m1 -o 'versionName=.*' | cut -d= -f2 | tr -d '\r'; }
job() { adb shell cmd jobscheduler run -f -u 0 "$id" "$1"; } # 7302 a few times a day, 7303 when the app is free
fail() { echo "::error::$1"; adb exec-out screencap -p > screen-failed.png; adb logcat -d | grep -E "FreeLibrary|PackageInstaller|AndroidRuntime|JobScheduler.*$id" | tail -60; exit 1; }
screen() { # name: a picture, and the text as a screen reader gets it in ui.xml
  adb exec-out screencap -p > "screen-$1.png"
  adb shell 'rm -f /sdcard/ui.xml; uiautomator dump /sdcard/ui.xml' >/dev/null || true # now and then Android kills it: whoever looks for a text tries again
  adb shell 'cat /sdcard/ui.xml 2>/dev/null' > ui.xml || true
}
see() { for _ in $(seq 20); do screen "$2"; grep -q "$1" ui.xml && return; sleep 2; done; grep -o 'text="[^"]\+"' ui.xml | head -40; fail "Not on the screen: $1"; }
tap() { # the middle of the element with this text
  read -r x y < <(python3 - "$1" <<'P'
import re, sys
for node in re.findall(r'<node [^>]*>', open('ui.xml', encoding='utf-8').read()):
    if sys.argv[1] in node:
        a, b, c, d = map(int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node).groups())
        if c > a and d > b: found = (a + c) // 2, (b + d) // 2
print(*found)
P
)
  adb shell input tap "$x" "$y"
}
wait_for() { for _ in $(seq 40); do [ "$(version)" = "$1" ] && return; sleep 2; done; fail "The version is $(version), not $1"; }
confirm() { # so soon after the last installation Android asks; later it does not
  for _ in $(seq 20); do
    [ "$(version)" = "$new" ] && return
    screen question
    if grep -q 'text="Do you want to update this app?"' ui.xml; then tap 'text="Update"'; return; fi
    sleep 2
  done
}
start() { adb shell monkey -p "$id" -c android.intent.category.LAUNCHER 1 >/dev/null; }

# ---------- the app itself ----------
adb install -r -g try.apk # with the permissions: otherwise a question of Android stands before the page
adb logcat -c
start
sleep 25
adb logcat -d | grep -E "FATAL EXCEPTION|AndroidRuntime: |ERR_|Uncaught" | head -40 || true
adb shell pidof "$id" || fail 'The app has stopped'
see 'Free Library' first
! grep -q 'permissioncontroller' ui.xml || fail 'Android asks something first'

# ---------- in the morning: what has come at night ----------
cat > news.py <<'P'
import http.server, json
books, told = [dict(id='b1', title='First book', author='Ann Author'), dict(id='b2', title='Second book', author='Ann Author')], []
class H(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        told.extend(asked['told'])
        good = self.headers['Authorization'] == 'Bearer 0123456789abcdef'
        body = json.dumps(dict(ok=good, data=dict(playlist='p1', books=[b for b in books if b['id'] not in told]))).encode()
        open('told.txt', 'w').write(' '.join(told))
        self.send_response(200 if good else 403)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
http.server.HTTPServer(('', 8124), H).serve_forever()
P
python3 news.py 2> news.log & news=$!
adb root; sleep 3; adb wait-for-device
adb shell am force-stop "$id"
echo '<?xml version="1.0" encoding="utf-8" standalone="yes" ?><map><string name="url">http://10.0.2.2:8124/news</string><string name="key">0123456789abcdef</string></map>' > wishes.xml
adb push wishes.xml /data/local/tmp/wishes.xml
owner=$(adb shell stat -c %u:%g "/data/data/$id" | tr -d '\r')
adb shell "mkdir -p /data/data/$id/shared_prefs; cp /data/local/tmp/wishes.xml /data/data/$id/shared_prefs/free_library_wishes.xml; chown -R $owner /data/data/$id/shared_prefs; restorecon -R /data/data/$id/shared_prefs"
start; sleep 12
adb shell input keyevent HOME; sleep 2
job 7312; sleep 8
adb shell dumpsys notification --noredact > notes.txt
grep -q '2 books came at night' notes.txt && grep -q 'First book, Second book' notes.txt || { cat news.log; adb logcat -d | grep FreeLibraryWishes; fail 'Nobody tells about the books of the night'; }
[ "$(cat told.txt)" = 'b1 b2' ] || fail 'The module does not know that the phone has told about them'
adb shell dumpsys jobscheduler "$id" | grep -q '/7312' || fail 'Nothing looks for news the next morning'
kill $news
adb unroot || true; sleep 3; adb wait-for-device
echo 'OK: in the morning it tells about the books of the night'
adb uninstall "$id"

# ---------- updates: a small GitHub of our own ----------
mkdir -p hub/git/matching-refs/tags hub/releases/tags
echo '[{"ref":"refs/tags/app-v0.0.1"},{"ref":"refs/tags/app-v'"$new"'"},{"ref":"refs/tags/app-v0.0.10"}]' > hub/git/matching-refs/tags/app-v
(cd hub && exec python3 -m http.server 8123 2> ../hub.log) & hub=$!
trap 'kill $hub' EXIT
offer() { # file, sum
  cp "$1" "hub/$1"
  printf '{"body":"**New** in English\\n\\n---\\n\\nNew in Russian","assets":[{"name":"%s","size":%s,"digest":"sha256:%s","browser_download_url":"http://10.0.2.2:8123/%s"}]}' \
    "$1" "$(stat -c %s "$1")" "$2" "$1" > "hub/releases/tags/app-v$new"
}
sum() { sha256sum "$1" | cut -d' ' -f1; }
old() { adb install -r -g try-old.apk; adb shell appops set "$id" REQUEST_INSTALL_PACKAGES allow; }

old
offer try-stranger.apk "$(printf 0%.0s $(seq 64))"
start; sleep 15
adb shell input keyevent HOME; sleep 2
job 7302; sleep 20
adb logcat -d | grep -q 'FreeLibraryUpdates.Failure: file' || fail 'A damaged file was not noticed'
[ "$(version)" = 0.0.1 ] || fail 'A damaged file was installed'
echo 'OK: a damaged file is thrown away'

offer try-stranger.apk "$(sum try-stranger.apk)"
job 7302; sleep 30
adb logcat -d | grep -q 'FreeLibraryUpdates: Android refused' || fail 'A foreign signature was not refused'
[ "$(version)" = 0.0.1 ] || fail 'A foreign file was installed'
echo 'OK: a file with a foreign signature is refused'

offer try.apk "$(sum try.apk)"
start; sleep 8
job 7302; sleep 20
[ "$(version)" = 0.0.1 ] || fail 'The app was updated while it was on the screen'
adb shell dumpsys jobscheduler "$id" | grep -q '/7303' || fail 'The update is not put off'
echo 'OK: on the screen, the update waits'
adb shell input keyevent HOME; sleep 2
job 7303
wait_for "$new"
sleep 5
adb shell dumpsys notification --noredact | grep -q "Updated to version $new" || fail 'Nobody says that it has updated itself'
adb shell dumpsys jobscheduler "$id" | grep -q '/7302' || fail 'After the update nothing looks for the next one'
start; sleep 12
adb shell pidof "$id" || fail 'The updated app has stopped'
echo "OK: updated itself to $new without a question"
adb uninstall "$id"

# ---------- without the permission: a notification, and the window that asks for it ----------
adb install -r -g try-old.apk
start; sleep 12
adb shell input keyevent HOME; sleep 2
job 7302; sleep 15
adb shell dumpsys notification --noredact | grep -q "Version $new is out" || fail 'No notification about the new version'
echo 'OK: a notification about the new version'
adb shell am start -n "$id/com.audiobookshelf.app.MainActivity" --es freeLibraryOpen update >/dev/null
see "Version $new is out" window
grep -q 'New in English' ui.xml || fail 'The window does not say what is new'
tap 'text="Install"'
see 'Allow from this source' permission
adb shell appops set "$id" REQUEST_INSTALL_PACKAGES allow
adb shell input keyevent BACK
confirm
wait_for "$new"
echo "OK: the window asked for the permission and installed $new"
adb uninstall "$id"

# ---------- the same by hand, in the settings ----------
old
adb shell am start -n "$id/com.audiobookshelf.app.MainActivity" --es freeLibraryOpen settings >/dev/null
see 'Check for an update' settings
tap 'Check for an update'
see "Version $new is available" found
tap "Install $new"
confirm
wait_for "$new"
echo "OK: installed $new from the settings"
adb shell am start -n "$id/com.audiobookshelf.app.MainActivity" --es freeLibraryOpen settings >/dev/null
see "Version $new" updated

# ---------- a notification works once: Android brings the same intent again from the list of recent apps ----------
again() { adb shell am force-stop "$id"; adb shell am start -n "$id/com.audiobookshelf.app.MainActivity" --es freeLibraryOpen settings --el freeLibraryMade 77 >/dev/null; }
again; see 'Check for an update' once
again; sleep 25; screen twice
if grep -q 'Check for an update' ui.xml; then fail 'An old notification opens the settings again'; fi
echo 'OK: a notification works once'
