#!/bin/sh
# Build libpb3ko.so for arm64-v8a with plain clang + lld (no NDK needed).
# Usage: native/pb3ko/build.sh [output.so]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$here/prebuilt/arm64-v8a/libpb3ko.so"}
CC=${CC:-clang-18}
command -v "$CC" >/dev/null 2>&1 || CC=clang
LDFLAGS_LLD="-fuse-ld=lld"
command -v ld.lld >/dev/null 2>&1 || { command -v ld.lld-18 >/dev/null 2>&1 && LDFLAGS_LLD="-fuse-ld=$(command -v ld.lld-18)"; }
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$here/../../tools/pb3kpatch/__init__.py")
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
T="--target=aarch64-linux-android28"
for lib in c dl log OpenSLES; do
  $CC $T -O0 -fPIC -nostdlib -shared $LDFLAGS_LLD -Wl,-soname,lib$lib.so \
     -o "$tmp/lib$lib.so" "$here/stubs/lib$lib.c" -w
done
CFLAGS="$T -O2 -fPIC -ffreestanding -fno-stack-protector -fvisibility=hidden \
 -fno-asynchronous-unwind-tables -fno-unwind-tables -fno-ident \
 -ffile-prefix-map=$here=. -Wall -Wextra -Wno-unused-parameter \
 -DPB3KO_VERSION=\"$VERSION\""
$CC $CFLAGS -c "$here/src/pb3ko.c" -o "$tmp/pb3ko.o"
$CC $CFLAGS -c "$here/src/kotext.c" -o "$tmp/kotext.o"
$CC $T -c "$here/src/tramp.S" -o "$tmp/tramp.o"
mkdir -p "$(dirname "$out")"
$CC $T -nostdlib -shared $LDFLAGS_LLD -Wl,-soname,libpb3ko.so \
  -Wl,-z,max-page-size=16384 -Wl,-z,now -Wl,-z,relro -Wl,--hash-style=both \
  -Wl,--build-id=none -Wl,--no-undefined -Wl,--no-as-needed -Wl,-z,noexecstack \
  -o "$out" "$tmp/pb3ko.o" "$tmp/kotext.o" "$tmp/tramp.o" \
  -L"$tmp" -lOpenSLES -llog -ldl -lc
llvm-strip-18 --strip-unneeded "$out" 2>/dev/null || llvm-strip --strip-unneeded "$out" 2>/dev/null || true
echo "built $out"
