"""CLI for png-lite (stdlib only)."""
from __future__ import annotations

import argparse
import json
import sys

from png_lite.png import Image, PngError, decode_png, encode_png, read_png, write_png

_RAMP = " .:-=+*#%@"


def _gradient(width, height, color_type="rgb"):
    rows = []
    for y in range(height):
        row = []
        for x in range(width):
            r = int(255 * x / max(1, width - 1))
            g = int(255 * y / max(1, height - 1))
            b = int(255 * (x + y) / max(1, width + height - 2))
            if color_type == "gray":
                row.append(((r + g + b) // 3,))
            elif color_type == "rgba":
                row.append((r, g, b, 255))
            else:
                row.append((r, g, b))
        rows.append(row)
    return Image(width, height, rows, color_type)


def _ascii_preview(image):
    gray = image.to_grayscale()
    lines = []
    for row in gray.pixels:
        line = []
        for (value,) in row:
            index = min(len(_RAMP) - 1, value * len(_RAMP) // 256)
            line.append(_RAMP[index] * 2)
        lines.append("".join(line))
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(prog="png-lite", description="Pure-stdlib PNG reader/writer and transforms.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("make", help="Create a gradient test image")
    p.add_argument("output")
    p.add_argument("--width", type=int, default=64)
    p.add_argument("--height", type=int, default=32)
    p.add_argument("--color-type", default="rgb", choices=["gray", "rgb", "rgba"])

    p = sub.add_parser("info", help="Show image metadata")
    p.add_argument("input")
    p.add_argument("--json", action="store_true")

    p = sub.add_parser("crop")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--x", type=int, required=True)
    p.add_argument("--y", type=int, required=True)
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)

    p = sub.add_parser("resize")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)

    p = sub.add_parser("rotate")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--turns", type=int, default=1)

    p = sub.add_parser("flip")
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--axis", choices=["h", "v"], default="h")

    p = sub.add_parser("togray")
    p.add_argument("input")
    p.add_argument("output")

    p = sub.add_parser("ascii")
    p.add_argument("input")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        if args.command == "make":
            image = _gradient(args.width, args.height, args.color_type)
            size = write_png(args.output, image)
            print(f"wrote {args.output} ({image.width}x{image.height} {image.color_type}, {size} bytes)")
            return 0
        if args.command == "info":
            image = read_png(args.input)
            # size on disk
            import os

            payload = {
                "width": image.width,
                "height": image.height,
                "color_type": image.color_type,
                "channels": image.channels,
                "bytes": os.path.getsize(args.input),
            }
            if args.json:
                print(json.dumps(payload))
            else:
                print(f"{args.input}: {image.width}x{image.height} {image.color_type} ({image.channels} channels), "
                      f"{payload['bytes']} bytes")
            return 0
        if args.command == "crop":
            image = read_png(args.input)
            write_png(args.output, image.crop(args.x, args.y, args.width, args.height))
            print(f"wrote {args.output}")
            return 0
        if args.command == "resize":
            image = read_png(args.input)
            write_png(args.output, image.resize_nearest(args.width, args.height))
            print(f"wrote {args.output}")
            return 0
        if args.command == "rotate":
            image = read_png(args.input)
            turns = args.turns % 4
            for _ in range(turns):
                image = image.rotate90()
            write_png(args.output, image)
            print(f"wrote {args.output} ({image.width}x{image.height})")
            return 0
        if args.command == "flip":
            image = read_png(args.input)
            out = image.flip_h() if args.axis == "h" else image.flip_v()
            write_png(args.output, out)
            print(f"wrote {args.output}")
            return 0
        if args.command == "togray":
            image = read_png(args.input)
            write_png(args.output, image.to_grayscale())
            print(f"wrote {args.output}")
            return 0
        if args.command == "ascii":
            print(_ascii_preview(read_png(args.input)))
            return 0
    except (PngError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
