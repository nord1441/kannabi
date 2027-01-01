# Kinoite に sway を重ねて、設定を焼き込んだイメージ
#   git lfs pull
#   podman build -t localhost/kannabi [--build-arg THEME=thinkpad|nothing|y2k|y2k-dark|digital] .
# digital テーマの Qt スタイル。開発用のパッケージをイメージに残さないよう、別の段で作る
FROM quay.io/fedora-ostree-desktops/kinoite:45 AS style
COPY digital/ /src/
RUN dnf -y install gcc-c++ cmake qt6-qtbase-devel \
    && cmake -S /src -B /build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    && cmake --build /build && DESTDIR=/out cmake --install /build

FROM quay.io/fedora-ostree-desktops/kinoite:45
ARG THEME=y2k-dark
COPY --from=style /out/ /
COPY . /tmp/kannabi/
RUN /tmp/kannabi/build.sh "$THEME" && rm -rf /tmp/kannabi
RUN bootc container lint
