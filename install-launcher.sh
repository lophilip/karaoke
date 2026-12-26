#!/usr/bin/env bash
# Add "Karaoke Mixer" to the applications menu and pin it to the Ubuntu dock.
# Run as the person who will use it (no sudo). Run again if you move this folder.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

if [ "$(id -u)" = 0 ]; then
    echo "Run this without sudo, logged in as the person who will use the app."
    exit 1
fi

./setup.sh     # do the slow first-time setup now, not on the first click

id=karaoke-mixer.desktop
apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "$apps"
cat > "$apps/$id" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Karaoke Mixer
Name[zh]=卡拉OK混音器
Comment=Sing along through your speakers, with reverb
Exec="$PWD/run.sh"
Icon=$PWD/icon.svg
Terminal=false
StartupNotify=false
Categories=AudioVideo;Audio;
DESKTOP
echo "Added to the applications menu: $apps/$id"

# Pin to the dock (GNOME), keeping whatever is already there.
if favs=$(gsettings get org.gnome.shell favorite-apps 2>/dev/null) &&
   new=$(python3 - "$favs" "$id" <<'PY'
import ast, sys
favs = ast.literal_eval(sys.argv[1].replace("@as ", "", 1))
print(favs if sys.argv[2] in favs else favs + [sys.argv[2]])
PY
   ) && gsettings set org.gnome.shell favorite-apps "$new"; then
    echo "Pinned to the dock."
else
    echo "Couldn't pin it automatically. Open the applications menu, right-click"
    echo "Karaoke Mixer and choose 'Add to Favorites'."
fi
