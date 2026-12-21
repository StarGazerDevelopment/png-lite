# png-lite

Zero-dependency **PNG image reader/writer and transforms** in pure Python
(3.8+ stdlib only: `zlib` + `struct`). Read and write real PNG files without
Pillow, verify every chunk CRC, and apply common transforms on small images.

## Usage

```bash
python -m png_lite make gradient.png --width 64 --height 32
python -m png_lite info gradient.png
python -m png_lite crop gradient.png left.png --x 0 --y 0 --width 16 --height 16
python -m png_lite resize gradient.png small.png --width 16 --height 8
python -m png_lite rotate gradient.png rot.png --turns 1
python -m png_lite flip gradient.png flipped.png --axis h
python -m png_lite togray gradient.png gray.png
python -m png_lite ascii gradient.png
```

```python
from png_lite import Image, read_png, write_png, decode_png, encode_png

img = read_png("gradient.png")
print(img.width, img.height, img.color_type)
small = img.resize_nearest(16, 8)
write_png("small.png", small)

raw = encode_png(img)            # bytes
img2 = decode_png(raw)           # CRC-checked
```

## Formats

- **Read**: PNG 8-bit, non-interlaced, color types 0 (grayscale), 2 (RGB),
  3 (indexed palette, expanded to RGB or RGBA when `tRNS` is present),
  4 (gray + alpha), 6 (RGBA). All five scanline filters (None, Sub, Up,
  Average, Paeth) are decoded.
- **Write**: 8-bit non-interlaced, color types 0 (gray), 2 (RGB), 6 (RGBA),
  filter type 0, single IDAT chunk, zlib level 9.
- `Image` stores rows of tuples: `(g,)`, `(r, g, b)`, or `(r, g, b, a)`;
  `color_type` is `"gray"`, `"rgb"`, or `"rgba"`.
- Transforms: `crop(x, y, w, h)`, `resize_nearest(w, h)`, `flip_h()`,
  `flip_v()`, `rotate90()` (clockwise), `to_grayscale()` (BT.601 luma
  `0.299R + 0.587G + 0.114B`, rounded), `to_rgb()` (drops alpha),
  `to_rgba()` (alpha defaults to 255).
- `decode_png` verifies every chunk's CRC-32 and raises `PngError` on
  corruption; `PNG_SIGNATURE` is the standard 8-byte header.
- CLI `ascii` prints a luminance ramp (` .:-=+*#%@`) preview.

## Honest scope

- 8-bit only: 1/2/4-bit and 16-bit PNGs, interlaced (Adam7) images, and
  animated APNG are rejected with a clear `PngError` rather than decoded
  incorrectly.
- Only critical chunks are used (`IHDR`, `PLTE`, `tRNS`, `IDAT`, `IEND`);
  `gAMA`, `iCCP`, `sRGB`, `tEXt` and other ancillary chunks are skipped, not
  interpreted or preserved.
- No compression filter heuristics on write (always filter 0) and no palette
  output — files are larger than optimized PNGs.
- Pure-Python pixel loops: fine for icons/thumbnails/synthetic images, not
  for megapixel photos in bulk.

## Interop check

Cross-checked on Windows with Python 3.12 + Tk 8.6 `PhotoImage` as an
independent PNG implementation:

- a 16×8 RGB gradient written by `png-lite` decoded in Tk with identical
  pixel values (`(15,0)=(255,0,173)`, `(0,7)=(0,255,81)`);
- a PNG written by Tk (four flat colour blocks) decoded by `png-lite` to the
  exact expected pixels `[(255,0,0), (0,255,0), (0,0,255), (255,255,255)]`.

## Tests

```bash
python -m unittest discover -s tests -v
```

Tests cover the PNG signature and a hand-checked minimal 1×1 PNG byte
stream, encode/decode round-trips (gray/RGB/RGBA), CRC corruption detection,
bad zlib stream detection, all four non-trivial scanline filters decoded
against hand-built filtered data (including the Paeth predictor), palette
PNG reading, every transform (rotate 4× = identity, double flip = identity,
crop bounds, grayscale luma), nearest resize, error handling for unsupported
bit depth/color type/interlace, and the CLI.

## License

MIT
