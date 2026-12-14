"""Rank archived screenshots for review of widespread fine-grained luminance noise."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def noise_score(path):
    with Image.open(path) as image:
        luminance = np.asarray(image.convert("L"), dtype=np.int16)
    height, width = luminance.shape
    if min(height, width) < 32:
        raise ValueError(f"Image too small for spatial noise scoring: {path}")
    # Exclude the screen borders, letterbox and most fixed UI.
    crop = luminance[height // 8:7 * height // 8, width // 8:7 * width // 8]
    residual = np.abs(4 * crop[1:-1, 1:-1] - crop[:-2, 1:-1] - crop[2:, 1:-1]
                      - crop[1:-1, :-2] - crop[1:-1, 2:]) / 4
    # Require detail across many tiles so a single sharp HUD icon scores low.
    tile_scores = [np.percentile(tile, 75) for row in np.array_split(residual, 6)
                   for tile in np.array_split(row, 8, axis=1)]
    return float(np.percentile(tile_scores, 25))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    args = parser.parse_args()
    scores = []
    for run in args.runs:
        paths = [run / "before.png", *sorted(run.glob("route-*.png")), run / "after.png"]
        if not any(path.is_file() for path in paths):
            parser.error(f"No gameplay screenshots in {run}")
        for path in paths:
            if path.is_file():
                scores.append({"path": str(path), "score": noise_score(path)})
    print(json.dumps(sorted(scores, key=lambda item: -item["score"]), indent=2))
