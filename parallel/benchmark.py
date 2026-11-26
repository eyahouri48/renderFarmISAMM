"""Benchmark : séquentiel contre threads contre processus (effet du GIL).

Exemples :
    python -m parallel.benchmark
    python -m parallel.benchmark --width 640 --height 360 --samples 2 --workers 2 4 8
    python -m parallel.benchmark --tiles 8 32 128      # influence de la taille des tuiles
"""
from __future__ import annotations

import argparse
import multiprocessing as mp
import time

from parallel.local_render import render_frame_local
from render.scene import Scene
from render.scene_loader import build_scene, load_json


def timed_render(scene: Scene, mode: str, workers: int, tile: int) -> tuple[float, bytearray]:
    """Rend l'image 0 et renvoie (durée en secondes, pixels)."""
    start = time.perf_counter()
    image = render_frame_local(scene, 0, mode, workers, tile)
    return time.perf_counter() - start, image


def print_row(label: str, elapsed: float, reference: float, same: bool) -> None:
    """Affiche une ligne du tableau : temps, accélération, image identique ou non."""
    speedup = reference / elapsed
    print(f"{label:<22}{elapsed:>9.2f} s {speedup:>9.2f}x   {'oui' if same else 'NON'}")


def bench_modes(scene: Scene, worker_counts: list[int], tile: int) -> None:
    """Tableau principal : temps et accélération de chaque mode."""
    print(f"\n{'mode':<22}{'temps':>11} {'accélér.':>10}   image identique")
    ref_time, ref_image = timed_render(scene, "seq", 1, tile)
    print_row("séquentiel", ref_time, ref_time, True)
    for mode in ("threads", "processes"):
        for n in worker_counts:
            elapsed, image = timed_render(scene, mode, n, tile)
            print_row(f"{mode} x{n}", elapsed, ref_time, image == ref_image)


def bench_tiles(scene: Scene, tile_sizes: list[int], workers: int) -> None:
    """Influence de la taille des tuiles (grain du découpage) avec des processus."""
    print(f"\nTaille des tuiles, {workers} processus :")
    for tile in tile_sizes:
        elapsed, _ = timed_render(scene, "processes", workers, tile)
        print(f"  tuiles {tile:>3} px : {elapsed:6.2f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark du rendu local")
    parser.add_argument("--scene", default="scenes/demo.json")
    parser.add_argument("--width", type=int, default=320)
    parser.add_argument("--height", type=int, default=180)
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument("--tile", type=int, default=32)
    parser.add_argument("--workers", type=int, nargs="+", default=[2, 4, mp.cpu_count()])
    parser.add_argument("--tiles", type=int, nargs="*", help="tailles de tuiles à comparer")
    args = parser.parse_args()

    data = load_json(args.scene)
    data.update(width=args.width, height=args.height, samples=args.samples)
    scene = build_scene(data, 0)
    print(f"Image {args.width}x{args.height}, {args.samples ** 2} rayon(s) par pixel, "
          f"{mp.cpu_count()} cœurs détectés")
    bench_modes(scene, sorted(set(args.workers)), args.tile)
    if args.tiles:
        bench_tiles(scene, args.tiles, mp.cpu_count())


# Bloc __main__ obligatoire avec multiprocessing : sous Windows, chaque
# processus fils réimporte ce fichier ; sans ce bloc, il relancerait le benchmark.
if __name__ == "__main__":
    main()
