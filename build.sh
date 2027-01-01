#!/bin/bash
# イメージの中身を作る (Containerfile から実行する)。引数は既定のテーマ名
set -euo pipefail
theme=$1
src=$(dirname "$(readlink -f "$0")")
share=/usr/share/kannabi
[ -d "$src/themes/$theme" ] || { echo "不明なテーマ: $theme" >&2; exit 1; }

cp -r --no-preserve=ownership "$src/rootfs/." /
curl -fsSL -o /etc/pki/rpm-gpg/RPM-GPG-KEY-insync https://d2t3ff60b2tol4.cloudfront.net/repomd.xml.key
# 弱い依存関係は rpm-ostree と同じく入れる
dnf -y install $(grep -v '^#' "$src/packages.list")
# 再配布できない insync と openh264 は入れず、起動後に rpm-ostree で重ねる (kannabi-extras)。
# rpm-ostree は /etc/yum.repos.d しか読まないが、このベースは空なので Fedora の定義を置く
cp /usr/share/dnf5/repos.d/{fedora,fedora-updates,fedora-cisco-openh264}.repo /etc/yum.repos.d/
# パッケージを重ねると bootc upgrade は使えないので、更新は rpm-ostree で取得して次の再起動で適用する
sed -i 's/^#\?AutomaticUpdatePolicy=.*/AutomaticUpdatePolicy=stage/' /etc/rpm-ostreed.conf
grep -q '^AutomaticUpdatePolicy=stage' /etc/rpm-ostreed.conf

# digital テーマの見た目は、入っている Plasma と Breeze の部品から作る
python3 "$src/digital/mkplasmatheme.py" /usr/share/plasma/desktoptheme/kannabi-digital
python3 "$src/digital/mkicons.py" /usr/share/icons/kannabi-digital

mkdir -p $share /usr/share/fonts/kannabi
cp -r "$src/home" "$src/wallpapers" "$src/flatpaks.list" $share/
cp -r "$src/themes" $share/
echo "$theme" > $share/default-theme
# 配るのは一般ユーザーなので、元の権限に依らず読めるようにする
chmod -R a+rX $share
cp "$src"/fonts/* /usr/share/fonts/kannabi/
fc-cache -f
/usr/bin/kannabi-user-setup --merge $share/themes/$theme/plasmalogin.conf /etc/plasmalogin.conf
echo 'LANG=ja_JP.UTF-8' > /etc/locale.conf
# 中身が変わった時だけ、ホームに配り直すための目印
(cd $share && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16) > /tmp/version
mv /tmp/version $share/version

systemctl enable acpi-gpe-mask.service kannabi-theme.service kannabi-flatpaks.service kannabi-extras.service rpm-ostreed-automatic.timer kannabi-flatpak-update.timer
systemctl --global enable kannabi-user.service kannabi-session.service claude-code.service \
    app-dev.lizardbyte.app.Sunshine.service apk-to-pcloud.timer

# 焼き込んだ設定が参照するものが揃っているか
"$src/ci/check.py"

dnf clean all
rm -rf /var/cache/* /var/log/* /var/lib/dnf /run/dnf
