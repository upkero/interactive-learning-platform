#!/bin/sh
set -eu
exec node /usr/local/lib/grasp/scripts/configure-widget-host.mjs /usr/share/nginx/html/assets/config.js
