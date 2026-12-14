#!/usr/bin/env bash
set -euo pipefail
dir="$HOME/Applications/Killzone"
app="$dir/Killzone.AppImage"
sha=3b1e2cb78fa7a8f2cbbf8270acf92f14eae11a50b37372283e8b0b8b6e0396a8
url=https://github.com/HilistonGit/killzone-shadowfall-steam-deck/releases/download/deck-preview-1/KillzoneShadowFall-Deck-hud-release.AppImage
fail() {
  echo "$1" >&2
  if command -v kdialog >/dev/null; then kdialog --error "$1"; fi
  exit 1
}
mkdir -p "$dir" || fail "Не удалось создать $dir"
valid() { [[ -f "$1" ]] && [[ $(sha256sum < "$1" | cut -d ' ' -f1) == "$sha" ]]; }
if ! valid "$app"; then
  tmp=$(mktemp "$dir/.download.XXXXXXXX") || fail "Проверьте свободное место"
  trap 'rm -f -- "$tmp"' EXIT
  echo "Загрузка Killzone для Steam Deck…"
  curl -fL --proto '=https' --proto-redir '=https' --retry 3 -o "$tmp" "$url" || fail "Ошибка загрузки. Проверьте сеть и свободное место."
  valid "$tmp" || fail "SHA-256 не совпадает. Повторите загрузку."
  chmod 755 "$tmp"
  if [[ -e "$app" ]]; then
    cp -p --backup=numbered -- "$app" "$app.previous"
  fi
  mv -T -- "$tmp" "$app"
  trap - EXIT
fi
chmod u+x "$app"
echo "Установлено в $app"
if command -v dolphin >/dev/null; then dolphin --select "$app" & fi
exec "$app"
