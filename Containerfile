# Kinoite に sway を重ねて、設定を焼き込んだイメージ
#   git lfs pull
#   podman build -t localhost/honden [--build-arg THEME=thinkpad|nothing|y2k] .
FROM quay.io/fedora-ostree-desktops/kinoite:45
ARG THEME=y2k
COPY . /tmp/honden/
RUN /tmp/honden/build.sh "$THEME" && rm -rf /tmp/honden
RUN bootc container lint
