#!/bin/bash
# Builds and runs the display simulator on the host.
#
# Runs the same lib/Screen code as the firmware on top of the u8g2 C core,
# and writes the image to sim/out/screens.png. No hardware required.
set -euo pipefail

cd "$(dirname "$0")/.."

U8G2_SRC=".pio/libdeps/nano/U8g2/src"
OUT="sim/out"
OBJ="$OUT/u8g2_objs"

if [ ! -d "$U8G2_SRC" ]; then
  echo "U8g2 not found. Build the firmware first: pio run" >&2
  exit 1
fi

mkdir -p "$OBJ"

# The u8g2 C core is compiled once and cached: there are over a hundred files,
# and the font tables take noticeably longer to compile than everything else.
if [ ! -f "$OBJ/.stamp" ]; then
  echo "compiling u8g2 core (once)..."
  for f in "$U8G2_SRC"/clib/*.c; do
    cc -O1 -w -c "$f" -I "$U8G2_SRC/clib" -o "$OBJ/$(basename "$f" .c).o"
  done
  touch "$OBJ/.stamp"
fi

echo "compiling simulator..."
c++ -std=c++17 -O1 -Wall \
  -I lib/Screen -I lib/Alerts -I "$U8G2_SRC" \
  sim/sim_main.cpp lib/Screen/Screen.cpp lib/Alerts/Alerts.cpp "$OBJ"/*.o \
  -o "$OUT/sim"

"$OUT/sim" "$OUT/screens.bmp"

# BMP is written by hand to avoid dependencies; PNG is easier to view.
if command -v sips >/dev/null 2>&1; then
  sips -s format png "$OUT/screens.bmp" --out "$OUT/screens.png" >/dev/null
  rm -f "$OUT/screens.bmp"
  echo "-> $OUT/screens.png"
fi
