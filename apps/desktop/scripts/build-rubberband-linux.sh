#!/usr/bin/env bash
# Build the Rubber Band command-line tool for Linux x86_64 (there is no official Linux binary).
#
# libsndfile is built static and WAV-only (the app only ever hands Rubber Band WAV files), then Rubber Band
# is built static against it with its built-in FFT and resampler. The result depends only on glibc, so it runs
# on any distro at least as new as the build machine (CI uses ubuntu-22.04).
#
# Requirements: a C/C++ compiler, cmake, ninja and Python (for meson; installed with pip if missing).
# Usage: scripts/build-rubberband-linux.sh [output-dir]   (default: resources/bin)
set -euo pipefail

RB_VERSION=4.0.0
RB_SHA256=af050313ee63bc18b35b2e064e5dce05b276aaf6d1aa2b8a82ced1fe2f8028e9
SNDFILE_VERSION=1.2.2
SNDFILE_SHA256=3799ca9924d3125038880367bf1468e53a1b7e3686a934f098b7e1d286cdb80e
MESON_VERSION=1.5.2

here="$(cd "$(dirname "$0")" && pwd)"
out_dir="${1:-$here/../resources/bin}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
prefix="$work/prefix"

fetch() { # url sha256 dest (retries: GitHub's release CDN occasionally returns transient errors)
  curl -sSfL --retry 5 --retry-all-errors --retry-delay 5 "$1" -o "$3"
  echo "$2  $3" | sha256sum -c --quiet -
}

if ! command -v meson >/dev/null || ! meson --version | grep -q "^$MESON_VERSION$"; then
  python3 -m venv "$work/venv"
  "$work/venv/bin/pip" install --quiet "meson==$MESON_VERSION"
  export PATH="$work/venv/bin:$PATH"
fi

echo "→ libsndfile $SNDFILE_VERSION (static, WAV only)"
fetch "https://github.com/libsndfile/libsndfile/releases/download/$SNDFILE_VERSION/libsndfile-$SNDFILE_VERSION.tar.xz" \
  "$SNDFILE_SHA256" "$work/sndfile.tar.xz"
tar -xJf "$work/sndfile.tar.xz" -C "$work"
cmake -S "$work/libsndfile-$SNDFILE_VERSION" -B "$work/sndfile-build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" -DCMAKE_INSTALL_LIBDIR=lib \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DBUILD_SHARED_LIBS=OFF \
  -DENABLE_EXTERNAL_LIBS=OFF -DENABLE_MPEG=OFF -DBUILD_PROGRAMS=OFF -DBUILD_EXAMPLES=OFF \
  -DBUILD_TESTING=OFF -DENABLE_CPACK=OFF -DINSTALL_MANPAGES=OFF >/dev/null
cmake --build "$work/sndfile-build" >/dev/null
cmake --install "$work/sndfile-build" >/dev/null

echo "→ Rubber Band $RB_VERSION (static, built-in FFT/resampler)"
fetch "https://breakfastquay.com/files/releases/rubberband-$RB_VERSION.tar.bz2" "$RB_SHA256" "$work/rb.tar.bz2"
tar -xjf "$work/rb.tar.bz2" -C "$work"
PKG_CONFIG_PATH="$prefix/lib/pkgconfig" meson setup "$work/rb-build" "$work/rubberband-$RB_VERSION" \
  --buildtype=release --default-library=static --prefer-static \
  -Dfft=builtin -Dresampler=builtin -Dcmdline=enabled \
  -Djni=disabled -Dladspa=disabled -Dlv2=disabled -Dvamp=disabled -Dtests=disabled \
  -Dcpp_link_args="-static-libstdc++ -static-libgcc" >/dev/null
ninja -C "$work/rb-build" rubberband >/dev/null

mkdir -p "$out_dir"
install -m 755 "$work/rb-build/rubberband" "$out_dir/rubberband"
echo "→ Built $out_dir/rubberband"
"$out_dir/rubberband" --version
echo "Shared libraries:"
ldd "$out_dir/rubberband"
if ldd "$out_dir/rubberband" | grep -qE "sndfile|stdc\+\+|fftw|samplerate"; then
  echo "error: unexpected shared dependency" >&2
  exit 1
fi
