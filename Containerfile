# Kinoite に sway を重ねて、設定を焼き込んだイメージ
#   git lfs pull
#   podman build -t localhost/kannabi [--build-arg THEME=thinkpad|nothing|y2k|y2k-dark|digital] .
FROM quay.io/fedora-ostree-desktops/kinoite:45
ARG THEME=y2k-dark
COPY . /tmp/kannabi/
RUN /tmp/kannabi/build.sh "$THEME" && rm -rf /tmp/kannabi
RUN bootc container lint
