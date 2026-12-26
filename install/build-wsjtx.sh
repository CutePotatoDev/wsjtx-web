#!/bin/bash
# Download the WSJT-X 3.0.2 source, apply the web patch, build and install it.
#
#   install/build-wsjtx.sh [extra cmake options]
#
# Source and build go to $WSJTX_BUILD (default ~/wsjtx-build), the program to
# $WSJTX_PREFIX (default ~/wsjtx-prefix). Needs the packages of setup-debian.sh.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
BUILD="${WSJTX_BUILD:-$HOME/wsjtx-build}"
PREFIX="${WSJTX_PREFIX:-$HOME/wsjtx-prefix}"
URL=https://github.com/WSJTX/wsjtx/releases/download/v3.0.2/wsjtx-3.0.2-src.tar.gz
SHA256=574aee4a36c58c4dfeda4f2d659e74542212d4d9c25bfc040feba47c9f2b15d7
PATCH="$HERE/wsjtx-patch/wsjtx-3.0.2-web.patch"

mkdir -p "$BUILD/dl"
cd "$BUILD"
if [ ! -f dl/wsjtx-3.0.2-src.tar.gz ]; then
  curl -fL -o dl/wsjtx-3.0.2-src.tar.gz "$URL"
fi
echo "$SHA256  dl/wsjtx-3.0.2-src.tar.gz" | sha256sum -c -
if [ ! -d wsjtx-3.0.2 ]; then
  tar -xzf dl/wsjtx-3.0.2-src.tar.gz
  git -C wsjtx-3.0.2 init -q 2>/dev/null || true       # so that later changes can be seen
  git -C wsjtx-3.0.2 add -A >/dev/null
  git -C wsjtx-3.0.2 -c user.name=build -c user.email=build@localhost commit -q -m "WSJT-X 3.0.2 unmodified source"
fi
cd wsjtx-3.0.2
if git apply --check "$PATCH" 2>/dev/null; then
  git apply "$PATCH"
  echo "web patch applied"
elif git apply --reverse --check "$PATCH" 2>/dev/null; then
  echo "web patch already applied"
else
  echo "the patch does not fit this source tree" >&2; exit 1
fi
cd "$BUILD"
cmake -S wsjtx-3.0.2 -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" -DWSJT_GENERATE_DOCS=OFF \
  -DWSJT_SKIP_MANPAGES=ON -DWSJT_BUILD_TESTS=OFF -DWSJT_SKIP_MAP65=ON "$@"
cmake --build build -j"$(nproc)"
cmake --install build
"$PREFIX/bin/wsjtx_app_version" -v
