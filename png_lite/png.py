"""PNG encoder/decoder (8-bit, non-interlaced) using only zlib and struct."""
from __future__ import annotations

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

_COLOR_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_TYPE_BY_NAME = {"gray": 0, "rgb": 2, "rgba": 6}
_NAME_BY_TYPE = {0: "gray", 2: "rgb", 6: "rgba"}


class PngError(ValueError):
    pass


def paeth_predictor(a, b, c):
    """PNG Paeth predictor (spec section 9.4)."""
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _chunk(chunk_type, data):
    if len(chunk_type) != 4:
        raise PngError(f"invalid chunk type {chunk_type!r}")
    body = chunk_type + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def _validate_color(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255:
        raise PngError(f"color component out of range 0-255: {value!r}")


class Image:
    def __init__(self, width, height, pixels, color_type="rgb"):
        if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
            raise PngError("width must be a positive integer")
        if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
            raise PngError("height must be a positive integer")
        if color_type not in _TYPE_BY_NAME:
            raise PngError(f"unsupported color_type {color_type!r} (use 'gray', 'rgb' or 'rgba')")
        channels = _TYPE_BY_NAME[color_type] == 0 and 1 or (3 if color_type == "rgb" else 4)
        if not isinstance(pixels, (list, tuple)) or len(pixels) != height:
            raise PngError("pixels must be a list of height rows")
        rows = []
        for y, row in enumerate(pixels):
            if not isinstance(row, (list, tuple)) or len(row) != width:
                raise PngError(f"row {y} must have width {width}")
            out_row = []
            for x, pixel in enumerate(row):
                if not isinstance(pixel, (list, tuple)) or len(pixel) != channels:
                    raise PngError(f"pixel ({x},{y}) must have {channels} components for {color_type}")
                comps = []
                for c in pixel:
                    _validate_color(c)
                    comps.append(int(c))
                out_row.append(tuple(comps))
            rows.append(out_row)
        self.width = width
        self.height = height
        self.color_type = color_type
        self.pixels = rows

    @property
    def channels(self):
        return {"gray": 1, "rgb": 3, "rgba": 4}[self.color_type]

    def get_pixel(self, x, y):
        if not (0 <= x < self.width and 0 <= y < self.height):
            raise PngError(f"pixel ({x},{y}) out of bounds ({self.width}x{self.height})")
        return self.pixels[y][x]

    def crop(self, x, y, width, height):
        if width <= 0 or height <= 0:
            raise PngError("crop width/height must be positive")
        if x < 0 or y < 0 or x + width > self.width or y + height > self.height:
            raise PngError(f"crop rectangle ({x},{y},{width},{height}) exceeds image {self.width}x{self.height}")
        rows = [list(self.pixels[yy][x:x + width]) for yy in range(y, y + height)]
        return Image(width, height, rows, self.color_type)

    def resize_nearest(self, width, height):
        if width <= 0 or height <= 0:
            raise PngError("resize width/height must be positive")
        rows = []
        for yy in range(height):
            src_y = min(self.height - 1, (yy * self.height) // height)
            row = []
            for xx in range(width):
                src_x = min(self.width - 1, (xx * self.width) // width)
                row.append(self.pixels[src_y][src_x])
            rows.append(row)
        return Image(width, height, rows, self.color_type)

    def flip_h(self):
        return Image(self.width, self.height, [list(reversed(row)) for row in self.pixels], self.color_type)

    def flip_v(self):
        return Image(self.width, self.height, [list(row) for row in reversed(self.pixels)], self.color_type)

    def rotate90(self):
        # clockwise: new[y][x] = old[height-1-x][y]
        rows = []
        for y in range(self.width):
            row = []
            for x in range(self.height):
                row.append(self.pixels[self.height - 1 - x][y])
            rows.append(row)
        return Image(self.height, self.width, rows, self.color_type)

    def to_grayscale(self):
        rows = []
        for row in self.pixels:
            out = []
            for pixel in row:
                if self.color_type == "gray":
                    out.append(pixel)
                elif self.color_type == "rgb":
                    r, g, b = pixel
                    out.append((int(0.299 * r + 0.587 * g + 0.114 * b + 0.5),))
                else:
                    r, g, b, _a = pixel
                    out.append((int(0.299 * r + 0.587 * g + 0.114 * b + 0.5),))
            rows.append(out)
        return Image(self.width, self.height, rows, "gray")

    def to_rgb(self):
        if self.color_type == "rgb":
            return Image(self.width, self.height, [list(r) for r in self.pixels], "rgb")
        rows = []
        for row in self.pixels:
            if self.color_type == "gray":
                rows.append([(p[0], p[0], p[0]) for p in row])
            else:
                rows.append([(p[0], p[1], p[2]) for p in row])
        return Image(self.width, self.height, rows, "rgb")

    def to_rgba(self):
        if self.color_type == "rgba":
            return Image(self.width, self.height, [list(r) for r in self.pixels], "rgba")
        rows = []
        for row in self.pixels:
            if self.color_type == "gray":
                rows.append([(p[0], p[0], p[0], 255) for p in row])
            else:
                rows.append([(p[0], p[1], p[2], 255) for p in row])
        return Image(self.width, self.height, rows, "rgba")

    def to_dict(self):
        return {
            "width": self.width,
            "height": self.height,
            "color_type": self.color_type,
            "pixels": [[list(p) for p in row] for row in self.pixels],
        }


def encode_png(image, level=9):
    """Encode an Image to PNG bytes (filter 0, 8-bit, non-interlaced)."""
    if not isinstance(image, Image):
        raise PngError("encode_png expects an Image")
    color_type = _TYPE_BY_NAME[image.color_type]
    raw = bytearray()
    for row in image.pixels:
        raw.append(0)  # filter: None
        for pixel in row:
            raw.extend(pixel)
    ihdr = struct.pack(">IIBBBBB", image.width, image.height, 8, color_type, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level)
    return PNG_SIGNATURE + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _unfilter(raw, width, height, channels, stride):
    """Undo per-scanline PNG filters. Returns a list of bytearrays, one per row."""
    rows = []
    prev = bytearray(stride)
    offset = 0
    for y in range(height):
        if offset + 1 + stride > len(raw):
            raise PngError("truncated decompressed image data")
        filter_type = raw[offset]
        offset += 1
        scan = bytearray(raw[offset:offset + stride])
        offset += stride
        if filter_type == 0:
            pass
        elif filter_type == 1:  # Sub
            for i in range(channels, stride):
                scan[i] = (scan[i] + scan[i - channels]) & 0xFF
        elif filter_type == 2:  # Up
            for i in range(stride):
                scan[i] = (scan[i] + prev[i]) & 0xFF
        elif filter_type == 3:  # Average
            for i in range(stride):
                left = scan[i - channels] if i >= channels else 0
                scan[i] = (scan[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filter_type == 4:  # Paeth
            for i in range(stride):
                left = scan[i - channels] if i >= channels else 0
                up = prev[i]
                upper_left = prev[i - channels] if i >= channels else 0
                scan[i] = (scan[i] + paeth_predictor(left, up, upper_left)) & 0xFF
        else:
            raise PngError(f"unknown scanline filter type {filter_type}")
        rows.append(scan)
        prev = scan
    return rows


def decode_png(data):
    """Decode PNG bytes (8-bit, non-interlaced, types 0/2/3/4/6) into an Image."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise PngError("decode_png expects bytes")
    data = bytes(data)
    if not data.startswith(PNG_SIGNATURE):
        raise PngError("not a PNG file (bad signature)")
    offset = len(PNG_SIGNATURE)
    width = height = None
    bit_depth = color_type = interlace = None
    palette = None
    trns = None
    idat_parts = []
    seen_ihdr = False
    seen_iend = False
    while offset < len(data):
        if offset + 8 > len(data):
            raise PngError("truncated chunk header")
        length, chunk_type = struct.unpack(">I4s", data[offset:offset + 8])
        start = offset + 8
        end = start + length
        if end + 4 > len(data):
            raise PngError(f"truncated chunk {chunk_type!r}")
        chunk_data = data[start:end]
        stored_crc = struct.unpack(">I", data[end:end + 4])[0]
        actual_crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        if stored_crc != actual_crc:
            raise PngError(f"CRC mismatch in {chunk_type.decode('latin-1')} chunk "
                           f"(stored {stored_crc:08x}, computed {actual_crc:08x})")
        name = chunk_type.decode("latin-1")
        if name == "IHDR":
            if len(chunk_data) != 13:
                raise PngError("invalid IHDR length")
            width, height, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(
                ">IIBBBBB", chunk_data)
            if width == 0 or height == 0:
                raise PngError("image dimensions must be positive")
            if bit_depth != 8:
                raise PngError(f"unsupported bit depth {bit_depth} (only 8-bit PNGs are supported)")
            if color_type not in _COLOR_CHANNELS:
                raise PngError(f"unsupported color type {color_type}")
            if compression != 0 or filter_method != 0:
                raise PngError("unsupported compression/filter method")
            if interlace != 0:
                raise PngError("interlaced (Adam7) PNGs are not supported")
            seen_ihdr = True
        elif name == "PLTE":
            if len(chunk_data) % 3 != 0 or not chunk_data:
                raise PngError("invalid PLTE length")
            palette = [tuple(chunk_data[i:i + 3]) for i in range(0, len(chunk_data), 3)]
        elif name == "tRNS":
            trns = bytes(chunk_data)
        elif name == "IDAT":
            idat_parts.append(chunk_data)
        elif name == "IEND":
            seen_iend = True
            break
        elif name in ("IHDR",) or (chunk_type[0] & 0x20) == 0 and name not in ("PLTE", "tRNS", "IDAT", "IEND"):
            raise PngError(f"unsupported critical chunk {name!r}")
        # ancillary chunks are skipped
        offset = end + 4
    if not seen_ihdr:
        raise PngError("missing IHDR chunk")
    if not idat_parts:
        raise PngError("missing IDAT chunk")
    if not seen_iend:
        raise PngError("missing IEND chunk")
    try:
        raw = zlib.decompress(b"".join(idat_parts))
    except zlib.error as exc:
        raise PngError(f"corrupt compressed image data: {exc}")
    if color_type == 3:
        if palette is None:
            raise PngError("indexed PNG missing PLTE chunk")
        channels = 1
        stride = width
    else:
        channels = _COLOR_CHANNELS[color_type]
        stride = width * channels
    rows = _unfilter(raw, width, height, channels, stride)
    if len(rows[0]) != stride:
        raise PngError("scanline length mismatch")
    pixels = []
    for scan in rows:
        row = []
        if color_type == 3:
            has_alpha = trns is not None
            for index in scan:
                if index >= len(palette):
                    raise PngError(f"palette index {index} out of range")
                r, g, b = palette[index]
                if has_alpha:
                    alpha = trns[index] if index < len(trns) else 255
                    row.append((r, g, b, alpha))
                else:
                    row.append((r, g, b))
        elif color_type == 0:
            for i in range(0, stride, 1):
                row.append((scan[i],))
        elif color_type == 2:
            for i in range(0, stride, 3):
                row.append((scan[i], scan[i + 1], scan[i + 2]))
        elif color_type == 4:
            for i in range(0, stride, 2):
                gray = scan[i]
                row.append((gray, gray, gray, scan[i + 1]))
        else:  # 6
            for i in range(0, stride, 4):
                row.append((scan[i], scan[i + 1], scan[i + 2], scan[i + 3]))
        pixels.append(row)
    if color_type == 3 and trns is not None:
        return Image(width, height, pixels, "rgba")
    if color_type == 3:
        return Image(width, height, pixels, "rgb")
    if color_type == 4:
        return Image(width, height, pixels, "rgba")
    return Image(width, height, pixels, _NAME_BY_TYPE[color_type])


def read_png(path):
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise PngError(f"cannot read {path}: {exc}")
    return decode_png(data)


def write_png(path, image, level=9):
    data = encode_png(image, level=level)
    try:
        with open(path, "wb") as fh:
            fh.write(data)
    except OSError as exc:
        raise PngError(f"cannot write {path}: {exc}")
    return len(data)
