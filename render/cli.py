"""Rendu séquentiel en ligne de commande (étape 1 : référence de temps).

Exemples :
    python -m render.cli --scene scenes/demo.json --frame 0 --out out/frame0.png
    python -m render.cli --scene scenes/demo.json --frame 0 --width 640 --height 360
"""
from __future__ import annotations

import argparse
import os
import time

from render.image_io import write_png
from render.renderer import render_frame
from render.scene_loader import build_scene, load_json


def parse_args() -> argparse.Namespace:
    """Lit les options de la ligne de commande."""
    parser = argparse.ArgumentParser(description="Rendu séquentiel d'une image")
    parser.add_argument("--scene", default="scenes/demo.json")
    parser.add_argument("--frame", type=int, default=0)
    parser.add_argument("--out", default="out/frame.png")
    parser.add_argument("--tile", type=int, default=32, help="taille des tuiles (pixels)")
    parser.add_argument("--width", type=int, help="remplace la largeur du fichier JSON")
    parser.add_argument("--height", type=int, help="remplace la hauteur du fichier JSON")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    data = load_json(args.scene)
    if args.width:
        data["width"] = args.width
    if args.height:
        data["height"] = args.height
    scene = build_scene(data, args.frame)

    start = time.perf_counter()
    image = render_frame(scene, args.frame, args.tile)
    elapsed = time.perf_counter() - start

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    write_png(args.out, scene.width, scene.height, image)
    print(f"Image {args.frame} ({scene.width}x{scene.height}) rendue en {elapsed:.2f} s"
          f" -> {args.out}")


if __name__ == "__main__":
    main()
