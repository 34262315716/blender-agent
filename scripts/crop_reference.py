"""Crop a reference image into blocks or a named region for close inspection.

    python scripts/crop_reference.py big.jpg --grid 3x3 --out crops/
    python scripts/crop_reference.py big.jpg --box 100,200,600,800 --name door --out crops/

Each crop is saved as PNG; the printed lines list the files so an agent can
read them one by one while modelling a single object.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="crop a reference image into blocks")
    parser.add_argument("image")
    parser.add_argument("--out", default="crops")
    parser.add_argument("--grid", default="", help="ROWSxCOLS, e.g. 3x3")
    parser.add_argument("--box", default="", help="x0,y0,x1,y1 in pixels")
    parser.add_argument("--name", default="", help="name for a --box crop")
    parser.add_argument("--overlap", type=float, default=0.0,
                        help="fractional overlap between grid cells (0..0.5)")
    args = parser.parse_args(argv)

    source = Path(args.image)
    if not source.is_file():
        print(f"error: no image at {source}", file=sys.stderr)
        return 2
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    image = Image.open(source)
    width, height = image.size
    stem = source.stem
    written: list[Path] = []

    if args.box:
        try:
            x0, y0, x1, y1 = (int(part) for part in args.box.split(","))
        except ValueError:
            print("error: --box must be x0,y0,x1,y1", file=sys.stderr)
            return 2
        x0, x1 = sorted((max(0, x0), min(width, x1)))
        y0, y1 = sorted((max(0, y0), min(height, y1)))
        if x1 <= x0 or y1 <= y0:
            print("error: empty box", file=sys.stderr)
            return 2
        name = args.name or "crop"
        target = out_dir / f"{stem}_{name}.png"
        image.crop((x0, y0, x1, y1)).save(target)
        written.append(target)
    elif args.grid:
        try:
            rows, cols = (int(part) for part in args.grid.lower().split("x"))
        except ValueError:
            print("error: --grid must be ROWSxCOLS", file=sys.stderr)
            return 2
        if rows < 1 or cols < 1:
            print("error: grid must be positive", file=sys.stderr)
            return 2
        overlap = max(0.0, min(0.5, args.overlap))
        cell_w = width / cols
        cell_h = height / rows
        pad_x = cell_w * overlap
        pad_y = cell_h * overlap
        for row in range(rows):
            for col in range(cols):
                x0 = max(0, int(col * cell_w - pad_x))
                y0 = max(0, int(row * cell_h - pad_y))
                x1 = min(width, int((col + 1) * cell_w + pad_x))
                y1 = min(height, int((row + 1) * cell_h + pad_y))
                target = out_dir / f"{stem}_r{row + 1}c{col + 1}.png"
                image.crop((x0, y0, x1, y1)).save(target)
                written.append(target)
    else:
        print("error: pass --grid ROWSxCOLS or --box x0,y0,x1,y1", file=sys.stderr)
        return 2

    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
