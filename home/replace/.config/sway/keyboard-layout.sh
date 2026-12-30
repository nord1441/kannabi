#!/bin/bash
# waybar からキーボード配列を切り替える。
#
# 配列は sway 側で2つ固定宣言してある (config.d/keyboard.conf)。ここでは
# xkb_switch_layout で巡回させ、選んだ「レイアウト名」を状態ファイルに残す。
# 番号ではなく名前で保存するのは、宣言の並びを入れ替えたときに状態ファイルの
# 指す配列が変わらないようにするため。
#
# 設計: docs/superpowers/specs/2026-08-01-appearance-and-keyboard-design.md
#       docs/superpowers/specs/2026-08-02-drop-keyboard-autodetect-design.md
set -u

STATE_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/sway-keyboard-layout"

# 最初のキーボードデバイスの情報。`input type:keyboard` は type=keyboard の
# デバイス全部 (実機では Power_Button や Video_Bus などの非入力デバイスも含め
# 7個) に一括適用されるので、宣言されている xkb_layout_names はどれも同じ。
# ただし各デバイスのアクティブな添字は独立しているため、トグル後にデバイスが
# 新規に繋がった (ホットプラグされた) 場合、そのデバイスは index 0 から始まり
# 既存デバイスの選択と一時的に食い違いうる。
keyboard_json() {
    swaymsg -t get_inputs | jq -c '[.[] | select(.type == "keyboard")][0] // empty'
}

active_layout() {
    keyboard_json | jq -r '.xkb_active_layout_name // empty'
}

# $1 のレイアウト名が xkb_layout_names の何番目かを返す。無ければ空。
layout_index() {
    keyboard_json | jq -r --arg name "$1" '(.xkb_layout_names | index($name)) // empty'
}

case "${1:-}" in
    toggle)
        swaymsg input type:keyboard xkb_switch_layout next >/dev/null
        name=$(active_layout)
        if [ -n "$name" ]; then
            mkdir -p "$(dirname "$STATE_FILE")"
            printf '%s\n' "$name" > "$STATE_FILE"
        fi
        ;;
    restore)
        [ -f "$STATE_FILE" ] || exit 0
        name=$(head -n1 "$STATE_FILE")
        [ -n "$name" ] || exit 0
        index=$(layout_index "$name")
        # 名前が今の宣言に無い = keyboard.conf の宣言を変えた。何もせず、
        # 宣言の先頭にある既定にそのまま従う。
        [ -n "$index" ] || exit 0
        swaymsg input type:keyboard xkb_switch_layout "$index" >/dev/null
        ;;
    *)
        echo "usage: $(basename "$0") {toggle|restore}" >&2
        exit 2
        ;;
esac
