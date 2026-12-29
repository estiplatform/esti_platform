#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! command -v node >/dev/null; then echo "Node.js is not installed. Get the LTS version from https://nodejs.org and run this file again."; read -r; exit 1; fi
[ -d node_modules ] || npm install || exit 1
(sleep 8; open http://localhost:4310) &
npm start
