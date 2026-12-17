#!/bin/bash
# tests/desktop.sh COMMAND ...: runs it in a GNOME desktop of its own that nobody sees, with a home, settings and
# shortcuts of its own, and ends that desktop afterwards. Needs gnome-shell, gnome-settings-daemon and xwayland.
set -u
HOME=$(mktemp -d) XDG_RUNTIME_DIR=$(mktemp -d)
export HOME XDG_RUNTIME_DIR LANG=C.UTF-8 XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_TYPE=wayland LIBGL_ALWAYS_SOFTWARE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME DBUS_SESSION_BUS_ADDRESS
mkdir -p "$HOME/.config" "$HOME/.local/bin"
cp /etc/skel/.profile /etc/skel/.bashrc "$HOME"
# What all the services of a desktop have to say goes into a file, what the command says comes out here.
PATH="$HOME/.local/bin:$PATH" exec dbus-run-session -- bash -c '
ask() { gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.gnome.Shell.Eval "$1" 2>/dev/null; }
# GNOME wants a system bus too. This one is empty, so that nothing here reaches the computer around it.
dbus-daemon --session --nofork --address="unix:path=$XDG_RUNTIME_DIR/system" & bus=$!
export DBUS_SYSTEM_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/system"; sleep 0.5
gsettings set org.gnome.desktop.background picture-options none
gsettings set org.gnome.desktop.background primary-color "#f7f2ec"
gsettings set org.gnome.desktop.notifications show-banners false
gsettings set org.gnome.desktop.interface enable-hot-corners false
gsettings set org.gnome.shell enabled-extensions "['"'"'ubuntu-appindicators@ubuntu.com'"'"']" # the tray, as Ubuntu has it
gnome-shell --headless --unsafe-mode --wayland --virtual-monitor 1600x1000 > "$XDG_RUNTIME_DIR/shell.log" 2>&1 & shell=$!
# Until its first picture is complete, GNOME hides all windows behind a pane that takes every click.
for i in $(seq 120); do sleep 0.5; [[ $(ask "Main.layoutManager._startingUp ? 0 : 88") == *88* ]] && break; done
[[ $i != 120 ]] || { echo "GNOME did not start:"; tail -30 "$XDG_RUNTIME_DIR/shell.log"; kill $shell $bus; exit 1; }
ask "Main.wm._startX11Services = async t => t.return_boolean(true); Main.overview.hide()" > /dev/null
export WAYLAND_DISPLAY=wayland-0 DISPLAY=$(grep -oE "X11 display :[0-9]+" "$XDG_RUNTIME_DIR/shell.log" | grep -oE ":[0-9]+" | head -1)
export XAUTHORITY=$(ls "$XDG_RUNTIME_DIR"/.mutter-Xwaylandauth.* | head -1)
/usr/libexec/gsd-xsettings > /dev/null 2>&1 & settings=$!
/usr/libexec/gsd-media-keys > /dev/null 2>&1 & keys=$!
sleep 2
"$@" 2>&3; came=$?
[ $came = 0 ] || grep -v "^dbus-daemon" "$XDG_RUNTIME_DIR/shell.log" | tail -40 >&3
kill $settings $keys $shell $bus 2>/dev/null; wait 2>/dev/null
exit $came' _ "$@" 3>&2 2> "$XDG_RUNTIME_DIR/desktop.log"
