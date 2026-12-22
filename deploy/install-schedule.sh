#!/bin/sh
# Install the monthly condaenvs schedule for the current user.
#   install-schedule.sh          install this OS's units
#   install-schedule.sh --print  print every unit, install nothing
set -eu

here=$(cd "$(dirname "$0")" && pwd)
repo=$(dirname "$here")
home=${HOME:?HOME is not set}

git_bin=$(command -v git || true)
if [ -n "$git_bin" ]; then
    path_dir="$(dirname "$git_bin"):/usr/bin:/bin"
else
    path_dir="/usr/bin:/bin"
fi

plist_name=io.github.esba1ley.condaenvs.plist

render() {
    sed -e "s|@REPO@|$repo|g" -e "s|@HOME@|$home|g" \
        -e "s|@PATH@|$path_dir|g" "$1"
}

if [ "${1:-}" = "--print" ]; then
    echo "=== $plist_name ==="
    render "$here/launchd/$plist_name.in"
    echo "=== condaenvs.service ==="
    render "$here/systemd/condaenvs.service.in"
    echo "=== condaenvs.timer ==="
    render "$here/systemd/condaenvs.timer"
    exit 0
elif [ $# -gt 0 ]; then
    echo "usage: $0 [--print]" >&2
    exit 2
fi

case $(uname -s) in
Darwin)
    dest="$home/Library/LaunchAgents"
    mkdir -p "$dest" "$home/Library/Logs"
    render "$here/launchd/$plist_name.in" > "$dest/$plist_name"
    domain="gui/$(id -u)"
    launchctl bootout "$domain/io.github.esba1ley.condaenvs" \
        2>/dev/null || true
    launchctl bootstrap "$domain" "$dest/$plist_name"
    echo "Installed $dest/$plist_name"
    ;;
Linux)
    dest="$home/.config/systemd/user"
    mkdir -p "$dest"
    render "$here/systemd/condaenvs.service.in" > "$dest/condaenvs.service"
    render "$here/systemd/condaenvs.timer" > "$dest/condaenvs.timer"
    systemctl --user daemon-reload
    systemctl --user enable --now condaenvs.timer
    echo "Installed units in $dest"
    echo "Run 'loginctl enable-linger \$USER' so the timer fires" \
        "while you are logged out."
    ;;
*)
    echo "unsupported OS: $(uname -s)" >&2
    exit 1
    ;;
esac
