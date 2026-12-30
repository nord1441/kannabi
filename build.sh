#!/bin/bash
# イメージの中身を作る (Containerfile から実行する)。引数はテーマ名
set -euo pipefail
theme=$1
src=$(dirname "$(readlink -f "$0")")
share=/usr/share/honden
[ -d "$src/themes/$theme" ] || { echo "不明なテーマ: $theme" >&2; exit 1; }
# git lfs pull を忘れると、ポインタのまま入ってしまう
[ "$(stat -c %s "$src/home/once/.local/bin/pCloud.AppImage")" -gt 1000000 ] \
    || { echo "pCloud.AppImage が LFS のポインタのまま: git lfs pull" >&2; exit 1; }

cp -r --no-preserve=ownership "$src/rootfs/." /
curl -fsSL -o /etc/pki/rpm-gpg/RPM-GPG-KEY-insync https://d2t3ff60b2tol4.cloudfront.net/repomd.xml.key
# 弱い依存関係は rpm-ostree と同じく入れる
dnf -y install $(grep -v '^#' "$src/packages.list")
dnf -y swap noopenh264 openh264 --allowerasing

mkdir -p $share /usr/share/fonts/honden
cp -r "$src/home" "$src/wallpapers" "$src/flatpaks.list" $share/
cp -r "$src/themes/$theme" $share/theme
# 配るのは一般ユーザーなので、元の権限に依らず読めるようにする
chmod -R a+rX $share
cp "$src"/fonts/* /usr/share/fonts/honden/
fc-cache -f
/usr/bin/honden-user-setup --merge $share/theme/plasmalogin.conf /etc/plasmalogin.conf
echo 'LANG=ja_JP.UTF-8' > /etc/locale.conf
# 中身が変わった時だけ、ホームに配り直すための目印
(cd $share && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16) > /tmp/version
mv /tmp/version $share/version

systemctl enable acpi-gpe-mask.service honden-flatpaks.service bootc-fetch-apply-updates.timer
systemctl --global enable honden-user.service honden-session.service claude-code.service \
    app-dev.lizardbyte.app.Sunshine.service

# 焼き込んだ設定が参照するものが揃っているか
"$src/ci/check.py"

dnf clean all
rm -rf /var/cache/* /var/log/* /var/lib/dnf /run/dnf
