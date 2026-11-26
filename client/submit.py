"""Client de l'étudiant : envoie une scène au coordinateur et enregistre les images.

    python -m client.submit --scene scenes/demo.json --first 0 --count 4 --out out
    python -m client.submit --host 192.168.1.15 --width 640 --height 360 --samples 2
"""
from __future__ import annotations

import argparse
import os
import socket
from typing import Any, Callable

import config
from common.protocol import recv_msg, send_msg
from render.image_io import write_png
from render.scene_loader import load_json

FrameCallback = Callable[[int, int, int, bytes], None]  # (numéro, largeur, hauteur, pixels)


def submit_job(host: str, port: int, scene_data: dict[str, Any], frames: list[int],
               tile_size: int, on_frame: FrameCallback,
               on_progress: Callable[[int, int], None] = lambda done, total: None) -> dict[str, Any]:
    """Envoie le travail et attend la fin. Renvoie le message DONE (temps, répartition)."""
    with socket.create_connection((host, port)) as sock:
        send_msg(sock, {"type": "SUBMIT", "scene": scene_data, "frames": frames,
                        "tile_size": tile_size})
        while True:
            header, payload = recv_msg(sock)
            kind = header["type"]
            if kind == "ERROR":
                raise RuntimeError(header.get("message", "erreur inconnue"))
            if kind == "FRAME":
                on_frame(header["frame"], header["width"], header["height"], payload)
            elif kind == "PROGRESS":
                on_progress(header["done"], header["total"])
            elif kind == "DONE":
                return header


def main() -> None:
    parser = argparse.ArgumentParser(description="Soumettre un rendu à la ferme")
    parser.add_argument("--scene", default="scenes/demo.json")
    parser.add_argument("--host", default=config.COORD_HOST)
    parser.add_argument("--port", type=int, default=config.COORD_TCP_PORT)
    parser.add_argument("--first", type=int, default=0, help="première image")
    parser.add_argument("--count", type=int, default=1, help="nombre d'images")
    parser.add_argument("--tile", type=int, default=config.TILE_SIZE)
    parser.add_argument("--out", default="out")
    parser.add_argument("--width", type=int)
    parser.add_argument("--height", type=int)
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()

    data = load_json(args.scene)
    for key in ("width", "height", "samples"):
        if getattr(args, key):
            data[key] = getattr(args, key)
    os.makedirs(args.out, exist_ok=True)

    def save(frame: int, width: int, height: int, pixels: bytes) -> None:
        """Enregistre une image reçue en PNG."""
        path = os.path.join(args.out, f"frame_{frame:04d}.png")
        write_png(path, width, height, pixels)
        print(f"\nimage {frame} reçue -> {path}")

    def show(done: int, total: int) -> None:
        """Affiche la progression sur une seule ligne."""
        print(f"\r{done}/{total} tuiles ({100 * done // total} %)", end="", flush=True)

    frames = list(range(args.first, args.first + args.count))
    try:
        result = submit_job(args.host, args.port, data, frames, args.tile, save, show)
    except (OSError, RuntimeError) as exc:
        print(f"\nÉchec : {exc}")
        return
    print(f"\nTerminé en {result['seconds']} s. Tuiles par worker : {result['by_worker']}")


if __name__ == "__main__":
    main()
