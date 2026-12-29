#!/bin/bash
# Sets up the maintainer's CI runner on a Mac (docs/ci-runner.md): its own user without a password, its own folder, started at boot.
# Run it with sudo. The registration token (valid one hour) comes from a file, which is deleted at once:
#   sudo bash ci_runner_setup.sh TOKEN_FILE RUNNER_NAME
# Running it again is safe: what is there already stays.
set -euo pipefail
cd /

TOKEN_FILE=${1:?token file}
NAME=${2:?runner name}
[ "$(id -u)" = 0 ] || { echo "run this with sudo"; exit 1; }
TOKEN=$(cat "$TOKEN_FILE")
rm -f "$TOKEN_FILE"
[ -n "$TOKEN" ] || { echo "the token file is empty"; exit 1; }

WHO=paintpilot-ci
NUMBER=550
ROOM=/opt/paintpilot-ci
RUNNER=$ROOM/runner
SERVICE=local.paintpilot-ci
PLIST=/Library/LaunchDaemons/$SERVICE.plist
VERSION=2.339.1
SHA256=7858ee3f0b31047857e4d2a5ab1858ac57dc585152033cc3c806434376826962
URL=https://github.com/waldo1001/waldo.PaintPilot

as_ci() { sudo -u "$WHO" env -i HOME="$ROOM" USER="$WHO" LOGNAME="$WHO" SHELL=/bin/zsh LANG=en_US.UTF-8 PATH=/usr/bin:/bin:/usr/sbin:/sbin "$@"; }

echo "1. The user $WHO"
if ! dscl . -read "/Users/$WHO" UniqueID >/dev/null 2>&1; then
  if [ -n "$(dscl . -search /Users UniqueID $NUMBER)$(dscl . -search /Groups PrimaryGroupID $NUMBER)" ]; then
    echo "number $NUMBER is taken"; exit 1
  fi
  # A group of its own: members of staff can read parts of other people's home folders.
  dscl . -create "/Groups/$WHO"
  dscl . -create "/Groups/$WHO" PrimaryGroupID $NUMBER
  dscl . -create "/Users/$WHO"
  dscl . -create "/Users/$WHO" PrimaryGroupID $NUMBER
  dscl . -create "/Users/$WHO" RealName "PaintPilot CI"
  dscl . -create "/Users/$WHO" NFSHomeDirectory "$ROOM"
  dscl . -create "/Users/$WHO" UserShell /usr/bin/false
  dscl . -create "/Users/$WHO" Password '*'
  dscl . -create "/Users/$WHO" IsHidden 1
  dscl . -create "/Users/$WHO" UniqueID $NUMBER
  dscacheutil -flushcache
  sleep 2
fi
mkdir -p "$ROOM"
chown "$WHO:$WHO" "$ROOM"
chmod 700 "$ROOM"

echo "2. It must not reach the files of others"
id "$WHO"
if id -Gn "$WHO" | tr ' ' '\n' | grep -qxE 'admin|staff'; then echo "STOP: $WHO is in admin or staff"; exit 1; fi
if as_ci sudo -n true 2>/dev/null; then echo "STOP: $WHO can use sudo"; exit 1; fi
for home in /Users/*; do
  [ "${home##*/}" = Shared ] && continue
  if as_ci ls "$home" >/dev/null 2>&1; then echo "STOP: $WHO can read $home"; exit 1; fi
done
for folder in /Applications /opt/homebrew /Library/LaunchDaemons; do
  if as_ci test -w "$folder"; then echo "STOP: $WHO can write in $folder"; exit 1; fi
done
echo "   ok"

echo "3. The runner"
if [ ! -f "$RUNNER/.runner" ]; then
  as_ci mkdir -p "$RUNNER"
  as_ci curl -fsSL --retry 3 -o "$ROOM/runner.tar.gz" \
    "https://github.com/actions/runner/releases/download/v$VERSION/actions-runner-osx-arm64-$VERSION.tar.gz"
  echo "$SHA256  $ROOM/runner.tar.gz" | shasum -a 256 -c -
  as_ci tar -xzf "$ROOM/runner.tar.gz" -C "$RUNNER"
  rm -f "$ROOM/runner.tar.gz"
  # The token goes through the environment and standard input, never into the arguments of a program.
  # shellcheck disable=SC2016
  printf '%s\n' "$TOKEN" | as_ci /bin/bash -c 'read -r ACTIONS_RUNNER_INPUT_TOKEN; export ACTIONS_RUNNER_INPUT_TOKEN
    cd "$1" && ./config.sh --unattended --url "$2" --name "$3" --labels paintpilot --work _work </dev/null' - "$RUNNER" "$URL" "$NAME"
fi

echo "4. Start it, now and at every boot"
cat > "$PLIST" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$SERVICE</string>
  <key>UserName</key><string>$WHO</string>
  <key>GroupName</key><string>$WHO</string>
  <key>WorkingDirectory</key><string>$RUNNER</string>
  <key>ProgramArguments</key><array><string>$RUNNER/run.sh</string></array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key><string>$ROOM</string>
    <key>SHELL</key><string>/bin/zsh</string>
    <key>LANG</key><string>en_US.UTF-8</string>
    <key>PATH</key><string>/usr/bin:/bin:/usr/sbin:/sbin</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$ROOM/runner.log</string>
  <key>StandardErrorPath</key><string>$ROOM/runner.log</string>
</dict>
</plist>
P
chown root:wheel "$PLIST"
chmod 644 "$PLIST"
plutil -lint "$PLIST"
launchctl print "system/$SERVICE" >/dev/null 2>&1 || launchctl bootstrap system "$PLIST"
for _ in $(seq 1 20); do
  if grep -q "Listening for Jobs" "$ROOM/runner.log" 2>/dev/null; then echo "DONE: the runner waits for jobs"; exit 0; fi
  sleep 2
done
echo "The runner did not report in within 40 seconds. Its log:"
tail -20 "$ROOM/runner.log" || true
exit 1
