#!/bin/bash
# レジストリの最新イメージを入れるインストーラー ISO を作る (root が要る)
# 使い方: sudo iso/make-iso.sh [イメージ]  → iso/output/bootiso/install.iso
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "使い方: sudo $0 [イメージ]" >&2; exit 1; }
here=$(dirname "$(readlink -f "$0")")
image=${1:-ghcr.io/nord1441/kannabi:latest}
out=$here/output
install -d -o "${SUDO_UID:?}" -g "${SUDO_GID:?}" "$out"

# localhost/ のイメージはビルド済みのものを使う (root の podman にある必要がある)
[[ $image == localhost/* ]] || podman pull "$image"
podman run --rm --privileged --pull=newer --security-opt label=type:unconfined_t \
    -v "$here/config.toml:/config.toml:ro" -v "$out:/output" \
    -v /var/lib/containers/storage:/var/lib/containers/storage \
    quay.io/centos-bootc/bootc-image-builder:latest \
    --type anaconda-iso --rootfs btrfs --chown "$SUDO_UID:$SUDO_GID" "$image"
echo "作成: $out/bootiso/install.iso"
