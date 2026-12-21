import io
import json
import os
import struct
import tempfile
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout

from png_lite import (
    PNG_SIGNATURE,
    Image,
    PngError,
    decode_png,
    encode_png,
    paeth_predictor,
    read_png,
    write_png,
)
from png_lite.cli import main


def make_chunk(chunk_type, data):
    body = chunk_type + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def make_png(width, height, color_type, raw_rows, bit_depth=8, interlace=0, palette=None, trns=None):
    """raw_rows: list of already-filtered scanline bytes (without filter byte)."""
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, interlace)
    data = PNG_SIGNATURE + make_chunk(b"IHDR", ihdr)
    if palette is not None:
        data += make_chunk(b"PLTE", palette)
    if trns is not None:
        data += make_chunk(b"tRNS", trns)
    data += make_chunk(b"IDAT", zlib.compress(b"".join(raw_rows)))
    data += make_chunk(b"IEND", b"")
    return data


class TestRoundtrip(unittest.TestCase):
    def test_rgb_roundtrip(self):
        pixels = [[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (10, 20, 30)]]
        img = Image(2, 2, pixels, "rgb")
        data = encode_png(img)
        self.assertTrue(data.startswith(PNG_SIGNATURE))
        out = decode_png(data)
        self.assertEqual((out.width, out.height, out.color_type), (2, 2, "rgb"))
        self.assertEqual(out.pixels, [[(255, 0, 0), (0, 255, 0)], [(0, 0, 255), (10, 20, 30)]])

    def test_read_png(self):
        pixels = [[(10, 20, 30, 40), (50, 60, 70, 255)], [(1, 2, 3, 4), (200, 100, 50, 25)]]
        img = Image(2, 2, pixels, "rgba")
        out = decode_png(encode_png(img))
        self.assertEqual(out.color_type, "rgba")
        self.assertEqual(out.pixels, pixels)

    def test_gray_roundtrip(self):
        img = Image(3, 1, [[(0,), (128,), (255,)]], "gray")
        out = decode_png(encode_png(img))
        self.assertEqual(out.color_type, "gray")
        self.assertEqual(out.pixels, [[(0,), (128,), (255,)]])

    def test_1x1_minimal_png_known_bytes(self):
        img = Image(1, 1, [[(255, 0, 0)]], "rgb")
        data = encode_png(img)
        # signature + IHDR(1x1, 8-bit, type 2)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(data[8:16], struct.pack(">I", 13) + b"IHDR")
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        self.assertEqual(data[16:29], ihdr)
        # IDAT payload must be zlib of b"\x00\xff\x00\x00"
        idat_len = struct.unpack(">I", data[33:37])[0]
        self.assertEqual(data[37:41], b"IDAT")
        self.assertEqual(zlib.decompress(data[41:41 + idat_len]), b"\x00\xff\x00\x00")
        self.assertTrue(data.endswith(make_chunk(b"IEND", b"")))
        out = decode_png(data)
        self.assertEqual(out.pixels, [[(255, 0, 0)]])


class TestCrcAndErrors(unittest.TestCase):
    def test_bad_signature(self):
        with self.assertRaises(PngError):
            decode_png(b"not a png at all")

    def test_crc_corruption(self):
        data = bytearray(encode_png(Image(1, 1, [[(1, 2, 3)]], "rgb")))
        # flip a bit inside the IHDR data (offset 20) without fixing CRC
        data[20] ^= 0xFF
        with self.assertRaises(PngError) as ctx:
            decode_png(bytes(data))
        self.assertIn("CRC mismatch", str(ctx.exception))

    def test_bad_zlib(self):
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        data = PNG_SIGNATURE + make_chunk(b"IHDR", ihdr) + make_chunk(b"IDAT", b"garbage") + make_chunk(b"IEND", b"")
        with self.assertRaises(PngError):
            decode_png(data)

    def test_unsupported(self):
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 2, [b"\x00\x00\x00\x00"], bit_depth=16))
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 2, [b"\x00\x00\x00\x00"], interlace=1))
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 5, [b"\x00"]))
        with self.assertRaises(PngError):
            decode_png(PNG_SIGNATURE)
        # missing IEND
        ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
        partial = PNG_SIGNATURE + make_chunk(b"IHDR", ihdr) + make_chunk(b"IDAT", zlib.compress(b"\x00\x00"))
        with self.assertRaises(PngError):
            decode_png(partial)

    def test_image_validation(self):
        with self.assertRaises(PngError):
            Image(0, 1, [], "rgb")
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2)]], "rgb")
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2, 3)]], "gray")
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2, 300)]], "rgb")
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2, 3)]], "cmyk")
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2, 3)]], "rgb").crop(0, 0, 2, 1)
        with self.assertRaises(PngError):
            Image(1, 1, [[(1, 2, 3)]], "rgb").get_pixel(1, 0)


class TestFilters(unittest.TestCase):
    def test_paeth_known(self):
        self.assertEqual(paeth_predictor(10, 20, 15), 15)  # p=15, pc=0 -> c
        self.assertEqual(paeth_predictor(10, 20, 0), 20)   # p=30, pb=10 -> b
        self.assertEqual(paeth_predictor(20, 10, 0), 20)   # p=30, pa=10 -> a
        self.assertEqual(paeth_predictor(0, 0, 0), 0)
        # p = a+b-c; a=1,b=2,c=1 -> p=2, pa=1, pb=0, pc=1 -> b
        self.assertEqual(paeth_predictor(1, 2, 1), 2)
        # tie between a and b: a=5,b=7,c=6 -> p=6, pa=1, pb=1, pc=0 -> c
        self.assertEqual(paeth_predictor(5, 7, 6), 6)

    def test_filters_reconstruct_expected_pixels(self):
        # 2x2 grayscale image: raw pixels [[10, 20], [30, 40]]
        # Row 0 Sub: [10, 10]   (10, 20-10)
        # Row 1 Up:  [20, 20]   (30-10, 40-20)
        sub_row = b"\x01\x0a\x0a"
        up_row = b"\x02\x14\x14"
        data = make_png(2, 2, 0, [sub_row, up_row])
        img = decode_png(data)
        self.assertEqual(img.pixels, [[(10,), (20,)], [(30,), (40,)]])

    def test_average_and_paeth_filters(self):
        # 2x2 grayscale: [[100, 120], [140, 160]]
        # Row 0 Average: first byte 100 (left=0, up=0); second: 120 - floor((100+0)/2) = 70
        avg_row = bytes([3, 100, 70])
        # Row 1 Paeth: first: 140 - paeth(0,100,0)=100 -> 40
        # second: left reconstructs to 140; paeth(140,120,100): p=160, pa=20, pb=40, pc=60 -> 140
        # so filter byte = 160 - 140 = 20
        paeth_row = bytes([4, 40, 20])
        img = decode_png(make_png(2, 2, 0, [avg_row, paeth_row]))
        self.assertEqual(img.pixels, [[(100,), (120,)], [(140,), (160,)]])

    def test_filter_cycle_rgb(self):
        # RGB row with Sub filter: pixels (10,20,30), (15,25,35) -> deltas (10,20,30), (5,5,5)
        data = make_png(2, 1, 2, [bytes([1, 10, 20, 30, 5, 5, 5])])
        img = decode_png(data)
        self.assertEqual(img.pixels, [[(10, 20, 30), (15, 25, 35)]])

    def test_unknown_filter_rejected(self):
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 0, [bytes([9, 0])]))


class TestAncillaryFormats(unittest.TestCase):
    def test_palette(self):
        palette = bytes([255, 0, 0, 0, 255, 0, 0, 0, 255])
        img = decode_png(make_png(3, 1, 3, [b"\x00" + bytes([0, 1, 2])], palette=palette))
        self.assertEqual(img.color_type, "rgb")
        self.assertEqual(img.pixels, [[(255, 0, 0), (0, 255, 0), (0, 0, 255)]])

    def test_palette_with_trns(self):
        palette = bytes([255, 0, 0, 0, 255, 0])
        img = decode_png(make_png(2, 1, 3, [b"\x00" + bytes([0, 1])], palette=palette, trns=bytes([128])))
        self.assertEqual(img.color_type, "rgba")
        self.assertEqual(img.pixels, [[(255, 0, 0, 128), (0, 255, 0, 255)]])

    def test_palette_missing(self):
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 3, [b"\x00\x00"]))

    def test_palette_index_out_of_range(self):
        with self.assertRaises(PngError):
            decode_png(make_png(1, 1, 3, [b"\x00\x05"], palette=bytes([1, 2, 3])))

    def test_gray_alpha(self):
        img = decode_png(make_png(2, 1, 4, [b"\x00\x80\xff\x40\x00"]))
        self.assertEqual(img.color_type, "rgba")
        self.assertEqual(img.pixels, [[(128, 128, 128, 255), (64, 64, 64, 0)]])


class TestTransforms(unittest.TestCase):
    def setUp(self):
        self.img = Image(2, 2, [[(1, 0, 0), (2, 0, 0)], [(3, 0, 0), (4, 0, 0)]], "rgb")

    def test_crop(self):
        out = self.img.crop(1, 0, 1, 2)
        self.assertEqual(out.pixels, [[(2, 0, 0)], [(4, 0, 0)]])

    def test_flips(self):
        self.assertEqual(self.img.flip_h().pixels, [[(2, 0, 0), (1, 0, 0)], [(4, 0, 0), (3, 0, 0)]])
        self.assertEqual(self.img.flip_v().pixels, [[(3, 0, 0), (4, 0, 0)], [(1, 0, 0), (2, 0, 0)]])
        self.assertEqual(self.img.flip_h().flip_h().pixels, self.img.pixels)
        self.assertEqual(self.img.flip_v().flip_v().pixels, self.img.pixels)

    def test_rotate_clockwise_and_identity(self):
        rot = self.img.rotate90()
        self.assertEqual((rot.width, rot.height), (2, 2))
        # clockwise: [[3,1],[4,2]]
        self.assertEqual(rot.pixels, [[(3, 0, 0), (1, 0, 0)], [(4, 0, 0), (2, 0, 0)]])
        cur = self.img
        for _ in range(4):
            cur = cur.rotate90()
        self.assertEqual(cur.pixels, self.img.pixels)

    def test_rotate_rectangular(self):
        wide = Image(3, 1, [[(1,), (2,), (3,)]], "gray")
        rot = wide.rotate90()
        self.assertEqual((rot.width, rot.height), (1, 3))
        self.assertEqual(rot.pixels, [[(1,)], [(2,)], [(3,)]])

    def test_resize_nearest(self):
        up = self.img.resize_nearest(4, 4)
        self.assertEqual(up.width, 4)
        self.assertEqual(up.pixels[0][0], (1, 0, 0))
        self.assertEqual(up.pixels[0][1], (1, 0, 0))
        self.assertEqual(up.pixels[0][2], (2, 0, 0))
        self.assertEqual(up.pixels[3][3], (4, 0, 0))
        down = self.img.resize_nearest(1, 1)
        self.assertEqual(down.pixels, [[(1, 0, 0)]])

    def test_grayscale_and_conversions(self):
        color = Image(3, 1, [[(255, 0, 0), (0, 255, 0), (0, 0, 255)]], "rgb")
        gray = color.to_grayscale()
        self.assertEqual(gray.color_type, "gray")
        # 0.299*255=76.245->76, 0.587*255=149.685->150, 0.114*255=29.07->29
        self.assertEqual(gray.pixels, [[(76,), (150,), (29,)]])
        self.assertEqual(color.to_rgba().pixels[0][0], (255, 0, 0, 255))
        self.assertEqual(color.to_rgba().to_rgb().pixels, color.pixels)
        self.assertEqual(gray.to_rgb().pixels[0][0], (76, 76, 76))
        self.assertEqual(gray.to_grayscale().pixels, gray.pixels)


class TestCli(unittest.TestCase):
    def test_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            grad = os.path.join(tmp, "g.png")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["make", grad, "--width", "8", "--height", "4"])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(grad))
            self.assertTrue(read_png(grad).width == 8)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["info", grad, "--json"])
            self.assertEqual(rc, 0)
            info = json.loads(buf.getvalue())
            self.assertEqual((info["width"], info["height"], info["color_type"]), (8, 4, "rgb"))
            self.assertEqual(info["channels"], 3)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["info", grad])
            self.assertEqual(rc, 0)
            self.assertIn("8x4 rgb", buf.getvalue())

            crop = os.path.join(tmp, "c.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["crop", grad, crop, "--x", "1", "--y", "1", "--width", "3", "--height", "2"]), 0)
            self.assertEqual((read_png(crop).width, read_png(crop).height), (3, 2))

            resized = os.path.join(tmp, "r.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["resize", grad, resized, "--width", "4", "--height", "2"]), 0)
            self.assertEqual((read_png(resized).width, read_png(resized).height), (4, 2))

            rotated = os.path.join(tmp, "rot.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["rotate", grad, rotated, "--turns", "1"]), 0)
            self.assertEqual((read_png(rotated).width, read_png(rotated).height), (4, 8))

            flipped = os.path.join(tmp, "f.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["flip", grad, flipped, "--axis", "v"]), 0)
            self.assertEqual(read_png(flipped).pixels, read_png(grad).flip_v().pixels)

            gray = os.path.join(tmp, "gray.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["togray", grad, gray]), 0)
            self.assertEqual(read_png(gray).color_type, "gray")

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = main(["ascii", grad])
            self.assertEqual(rc, 0)
            lines = [line for line in buf.getvalue().splitlines() if line]
            self.assertEqual(len(lines), 4)

            # rgba gradient works too
            rgba = os.path.join(tmp, "rgba.png")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(["make", rgba, "--width", "2", "--height", "2", "--color-type", "rgba"]), 0)
            self.assertEqual(read_png(rgba).color_type, "rgba")

    def test_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "missing.png")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["info", missing]), 2)
            bad = os.path.join(tmp, "bad.png")
            with open(bad, "wb") as fh:
                fh.write(b"junk")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["info", bad]), 2)
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main(["make", os.path.join(tmp, "x.png"), "--width", "0"]), 2)


if __name__ == "__main__":
    unittest.main()
