# kannabi

Kinoite に sway を重ね、設定を焼き込んだ bootc イメージ。
定義はこのリポジトリが持つ (ansible の `sericea-kinoite_hybrid` から移した。以後は別々に育てる)。

## 中身

| 場所 | 内容 |
|---|---|
| `packages.list` | 入れる RPM |
| `rootfs/` | そのまま `/` に置くファイル (ユニット、udev ルール、スクリプト、dnf リポジトリ) |
| `home/`、`themes/<名前>/home/` | ホームに配る設定。`replace/` は置き換え、`merge/` は書いてあるキーだけ、`once/` は無い時だけ |
| `themes/<名前>/` | ログイン画面、壁紙の指定、gsettings |
| `digital/` | digital テーマの部品。選択を白い枠にする Qt スタイル、Plasma テーマ (タスクバー、一覧、ボタン) と灰色のフォルダアイコンを作るスクリプト |
| `flatpaks.list` | 入れる Flatpak |

## 起動後にすること

焼き込めないものだけをスクリプトで行う。ansible は使わない。

| いつ | 中身 | スクリプト |
|---|---|---|
| ネットワーク接続後 (root) | Flatpak の導入 | `kannabi-flatpaks` |
| ネットワーク接続後 (root) | insync と openh264 を重ねる (次の再起動で有効) | `kannabi-extras` |
| 毎日 (root) | システムの Flatpak の更新と、使わなくなったランタイムの削除 | `kannabi-flatpak-update.timer` |
| デスクトップ開始前 (ユーザー) | ホームへの設定の配布、ホームのディレクトリ名を英語に | `kannabi-user-setup` |
| ログイン後 (ユーザー) | Plasma の壁紙、Steam へのリンク、pCloud と Claude Code (superpowers プラグイン入り) の導入 | `kannabi-session-setup` |
| 5分ごと (ユーザー) | `~/Sources` でビルドした APK/AAB を pCloud の `apk/<プロジェクト>/` へコピー | `apk-to-pcloud.timer` |
| Claude Code の作業終了時 (ユーザー) | 同じコピーをすぐ行う (Stop hook。登録は `kannabi-session-setup`) | `apk-to-pcloud` |

設定の配布は、イメージの中身が変わった時だけ。置き換える前の内容は
`~/.local/state/kannabi/backup/` に残る。手動では `kannabi-user-setup --force`。

CharacterChat は公開版 (<https://nord1441.github.io/flatpak/>) を Flatpak として入れる。
入れないもの: desktop-mascot (非公開リポジトリからのビルド)。

初回は Flatpak の取得に時間がかかる。進み具合は `journalctl -fu kannabi-flatpaks`。

## ビルド

```bash
podman build -t localhost/kannabi .        # --build-arg THEME=thinkpad|nothing|y2k|y2k-dark|digital (既定は y2k-dark)
python3 -m unittest discover -s tests
```

`--build-arg THEME` は既定のテーマ。全テーマがイメージに入るので、各機で切り替えられる。

```bash
kannabi-theme              # 今のテーマと一覧
kannabi-theme y2k          # 切り替え (ログイン画面の分は sudo)。全体の反映はログインし直した後
```

## 更新で壊れた時に気付く仕組み

- ビルドの最後に `ci/check.py` が、設定の参照するコマンド、ファイル、KDE のテーマ、sway の設定の読み込みを調べる。
  欠けていればビルドが失敗し、各機には前のイメージが残る
- 起動まで確かめる `ci/smoke.sh` は Actions では走らせない。テーマやスクリプトを大きく変えた時に手元で流す
  (約10分。VM でログイン画面、Plasma、sway が立ち上がるかを見る。作業ディレクトリは tmpfs でない場所)

  ```bash
  sudo podman build -t localhost/kannabi . && ci/smoke.sh localhost/kannabi ~/tmpvm/smoke
  ```

- 配った後に壊れていたら `sudo rpm-ostree rollback` して再起動し、直してから配り直す

ベースは `kinoite:45` に固定している。次の Fedora へは `Containerfile` を書き換えて上げる。

## イメージに入れないもの (再配布の権利のため)

pCloud、insync、openh264 は各機が配布元から取得する。取得できるまで、また反映の再起動までは使えない。

Claude Code は確認なし (bypassPermissions) と Remote Control を有効にして常駐する。
このイメージを使うと、ログインした人の環境がそうなる。

## クリーンインストール (インストーラー ISO)

```bash
sudo iso/make-iso.sh                      # レジストリのイメージから
sudo iso/make-iso.sh localhost/kannabi     # 手元でビルドしたもの (sudo podman build が要る)
```

ディスクとユーザーは画面で選ぶ。インストーラーの画面は英語でキーボード配列は us (記号を含むパスワードは注意)。
入れた後の言語は日本語、時刻は Asia/Tokyo で固定。

## 今の Kinoite から切り替える

```bash
systemctl --user disable --now ansible-auto.timer   # 定期実行がパッケージを重ね直さないように
# ansible が置いたユニットは、イメージのものより優先されるので消す
rm -f ~/.config/systemd/user/{ansible-auto.{service,timer},claude-code.service,connectPan@.{service,timer}}
sudo rm -f /etc/sudoers.d/90-ansible-auto
sudo ostree admin pin 0                             # 今の OS を戻り先にする
sudo rpm-ostree reset                               # 重ねたパッケージを外す
sudo podman build -t localhost/kannabi .
sudo bootc switch --transport containers-storage localhost/kannabi
systemctl reboot
```

戻すときは `sudo rpm-ostree rollback` して再起動。

`localhost/kannabi` を参照したままだと、自動更新はレジストリ `localhost` に取りに行って失敗する。
切り替えた後は、下の「週次ビルド」の `rpm-ostree rebase` で参照先を ghcr.io に向ける。

insync と openh264 を重ねた後は `bootc switch` / `bootc upgrade` が使えないので、
参照先の変更は `rpm-ostree rebase`、手動の更新は `rpm-ostree upgrade` で行う。

## 週次ビルド

GitHub Actions が金曜の夜 (22:00 JST) と `main` への push で `ghcr.io/nord1441/kannabi:latest` を作る。
土曜に結果を確認し、失敗していたら直す (失敗した週は、各機は前のイメージのまま)。secret の登録は要らない。

- 各機がレジストリから取得する場合は、パッケージを公開するか、`/etc/ostree/auth.json` に認証情報を置く。
  公開するとイメージに焼き込んだ設定も誰でも読めるようになる

```bash
sudo rpm-ostree rebase ostree-unverified-registry:ghcr.io/nord1441/kannabi:latest
```

以後は更新を自動で取得し、次の再起動で適用する。
