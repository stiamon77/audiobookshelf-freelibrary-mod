#!/bin/bash
# What goes into the image, from a folder with a signed release:  build.sh RELEASE ABS_VERSION OUT
set -euo pipefail
release=$1 abs=$2 out=$3 here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$out/image/release" "$out/image/module"
cp "$here/Dockerfile" "$here/abs-free-library" "$out/"
chmod 755 "$out/abs-free-library"
# the publisher's public key is in the install script of the same release
sed -n '/^-----BEGIN PUBLIC KEY-----$/,/^-----END PUBLIC KEY-----$/p' "$release/install.sh" > "$out/image/publisher.pem"
openssl pkeyutl -verify -pubin -inkey "$out/image/publisher.pem" -rawin -in "$release/manifest.json" -sigfile "$release/manifest.sig"
files=$(python3 -c 'import json, sys; m = json.load(open(sys.argv[1])); print(m["server"]["file"], m["clients"][sys.argv[2]]["file"])' "$release/manifest.json" "$abs")
for f in manifest.json manifest.sig $files; do cp "$release/$f" "$out/image/release/"; done
tar -xzf "$release/${files%% *}" -C "$out/image/module"
chmod -R a+rX "$out/image"
