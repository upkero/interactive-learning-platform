#!/bin/sh
set -eu
# Only ASCII hostnames and ports are accepted; never interpolate arbitrary text
# into either the nginx configuration or JavaScript.
valid_origin() {
    case "$1" in *[!A-Za-z0-9:./-]*) return 1;; esac
    printf '%s\n' "$1" | grep -Eq '^https?://[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?(:[0-9]{1,5})?$'
}
valid_origin "${APP_ORIGIN:-}" || { echo 'APP_ORIGIN must be an HTTP(S) origin' >&2; exit 1; }
[ -n "${VITE_PARENT_ORIGINS:-}" ] || { echo 'VITE_PARENT_ORIGINS must not be empty' >&2; exit 1; }
case "$VITE_PARENT_ORIGINS" in ,*|*,|*,,*) echo "Empty origin" >&2; exit 1;; esac
old_ifs=$IFS
IFS=,
set -- $VITE_PARENT_ORIGINS
IFS=$old_ifs
for origin do
    valid_origin "$origin" || { echo 'Invalid origin in VITE_PARENT_ORIGINS' >&2; exit 1; }
done
printf 'window.__GRASP_PARENT_ORIGINS__="%s";\n' "$VITE_PARENT_ORIGINS" > /usr/share/nginx/html/assets/config.js
