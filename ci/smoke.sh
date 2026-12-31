#!/bin/bash
# イメージを VM で起動して、ログイン画面、Plasma、sway、Enlightenment が立ち上がることを確かめる。
# 使い方: ci/smoke.sh <イメージ> <作業ディレクトリ>
#   イメージは root の podman にあること (sudo を使う)。/dev/kvm が要る。
#   作業ディレクトリは tmpfs でない場所 (約15GB 使う)。画面は <作業ディレクトリ>/*.png に残す
set -euo pipefail
[ $# -eq 2 ] || { echo "使い方: $0 <イメージ> <作業ディレクトリ>" >&2; exit 1; }
image=$1
mkdir -p "$2"
work=$(readlink -f "$2")
port=${PORT:-2299}
for fw in /usr/share/edk2/ovmf/OVMF_CODE.fd /usr/share/OVMF/OVMF_CODE_4M.fd /usr/share/OVMF/OVMF_CODE.fd; do
    [ -f "$fw" ] && break
done

cd "$work"
rm -rf key key.pub disk.raw mon ./*.png
ssh-keygen -q -t ed25519 -N '' -f key
# 試験用の層: ssh を開け、試験用ユーザーを作り、初期設定の画面を飛ばし、大きい flatpak の取得は止める
cat > Containerfile <<CONF
FROM $image
COPY key.pub /tmp/key.pub
RUN useradd -m -G wheel tester \\
    && install -d -m 700 -o tester -g tester /var/home/tester/.ssh \\
    && install -m 600 -o tester -g tester /tmp/key.pub /var/home/tester/.ssh/authorized_keys \\
    && rm /tmp/key.pub && systemctl enable sshd.service && systemctl mask kannabi-flatpaks.service \\
    && touch /etc/plasma-setup-done
CONF
sudo podman build -q -t localhost/kannabi-smoke -f Containerfile . > /dev/null
# ディスクはファイルに直接作る (bootc-image-builder は出力時に丸ごと複製するので、Actions では容量が足りない)
truncate -s 40G disk.raw
sudo podman run --rm --privileged --pid=host --security-opt label=type:unconfined_t \
    -v /dev:/dev -v /var/lib/containers:/var/lib/containers -v "$work:/output" \
    localhost/kannabi-smoke bootc install to-disk --via-loopback --generic-image --filesystem btrfs \
    --root-ssh-authorized-keys /output/key.pub /output/disk.raw > install.log 2>&1 \
    || { tail -50 install.log >&2; exit 1; }
sudo podman rmi -f localhost/kannabi-smoke > /dev/null

vssh() {
    ssh -i "$work/key" -p "$port" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        -o LogLevel=ERROR -o ConnectTimeout=5 "$@"
}
root() { vssh root@127.0.0.1 "$@"; }
tester() { vssh tester@127.0.0.1 "$@"; }

qemu-system-x86_64 -enable-kvm -machine q35 -cpu host -smp 2 -m 4096 \
    -drive "if=pflash,format=raw,readonly=on,file=$fw" \
    -drive "file=$work/disk.raw,format=raw,if=virtio" \
    -vga virtio -display none -monitor "unix:$work/mon,server,nowait" \
    -nic "user,model=virtio-net-pci,hostfwd=tcp:127.0.0.1:$port-:22" &
qemu=$!
trap 'kill $qemu 2>/dev/null || true' EXIT

screenshot() {
    python3 - "$work" "$1" <<'PY'
import socket, sys, time
s = socket.socket(socket.AF_UNIX)
s.connect(f"{sys.argv[1]}/mon")
time.sleep(0.3)
s.send(b"sendkey shift\n")  # 画面が暗くなっていたら起こす
time.sleep(3)
s.send(f"screendump {sys.argv[1]}/{sys.argv[2]}.png -f png\n".encode())
time.sleep(2)
PY
}
# 条件が成り立つまで待つ: wait_for 説明 コマンド...
wait_for() {
    local what=$1
    shift
    for _ in $(seq 60); do
        if "$@" > /dev/null 2>&1; then echo "ok: $what"; return 0; fi
        kill -0 $qemu
        sleep 5
    done
    echo "失敗: $what" >&2
    screenshot failed || true
    root 'systemctl --failed --no-legend; journalctl -b -p err --no-pager | tail -30' >&2 || true
    tester 'journalctl --user -b --no-pager | grep -iE "kannabi|error|fail" | tail -40' >&2 || true
    exit 1
}
autologin() { # セッション名で自動ログインさせて再起動する
    root "sed -i '/^# smoke/,\$d' /etc/plasmalogin.conf
          printf '# smoke\n[Autologin]\nUser=tester\nSession=$1\n' >> /etc/plasmalogin.conf
          systemctl reboot" || true
    sleep 20
    wait_for "再起動 ($1)" root true
}
succeeded() { tester "test \"\$(systemctl --user show $1 -p Result --value)\" = success && test -n \"\$(systemctl --user show $1 -p ExecMainStartTimestamp --value)\""; }

wait_for "起動" root true
wait_for "ログイン画面" root 'loginctl --no-legend | grep -q greeter'
sleep 20
screenshot login
# 重ねるパッケージは次の再起動で有効になる。途中で再起動しないように待つ
wait_for "insync と openh264 の予約" root 'test "$(systemctl show kannabi-extras -p ActiveState --value)" = inactive && test "$(systemctl show kannabi-extras -p Result --value)" = success'

autologin plasma
wait_for "insync と openh264" root 'rpm -q insync openh264'
wait_for "plasmashell" tester 'pgrep -x plasmashell'
wait_for "設定の配布" succeeded kannabi-user.service
wait_for "ログイン後の処理" succeeded kannabi-session.service
wait_for "pCloud の取得" tester 'test -x ~/.local/bin/pCloud.AppImage'
wait_for "壁紙の適用" tester 'test -f ~/.local/state/kannabi/wallpaper'
sleep 30
screenshot plasma
# テーマの切り替え (kannabi-theme が sudo でする分は root で行う)
root 'install -d /etc/kannabi && echo y2k > /etc/kannabi/theme && systemctl restart kannabi-theme.service'
wait_for "ログイン画面のテーマ切り替え" root 'test "$(readlink /var/lib/kannabi/theme)" = /usr/share/kannabi/themes/y2k'
wait_for "ユーザーのテーマ切り替え" tester 'kannabi-user-setup && gsettings get org.gnome.desktop.interface color-scheme | grep -q prefer-light'

autologin sway
wait_for "sway" tester 'pgrep -x sway'
wait_for "waybar" tester 'pgrep -x waybar'
wait_for "fcitx5" tester 'pgrep -x fcitx5'
sleep 20
screenshot sway
# Enlightenment は X11 版だけを確かめる (Wayland 版は上流が実験扱い)
autologin enlightenment
wait_for "Enlightenment" tester 'pgrep -x enlightenment'
sleep 30
screenshot enlightenment
root poweroff || true
echo "起動テスト成功。画面: $work/{login,plasma,sway,enlightenment}.png"
