"""Rendu d'une image sur UNE machine, de trois façons : séquentiel, threads, processus.

Les trois modes appellent la même fonction `render_tile` sur les mêmes tuiles :
seule la manière de répartir le travail change. On peut donc comparer les temps
honnêtement, et vérifier que les trois images sont identiques.
"""
from __future__ import annotations

import concurrent.futures as cf
import multiprocessing as mp

from render.renderer import paste_tile, render_tile
from render.scene import Scene
from render.tiles import Tile, split_frame

MODES = ("seq", "threads", "processes")


def _render_seq(scene: Scene, tiles: list[Tile]) -> list[bytes]:
    """Référence : une tuile après l'autre, sur un seul cœur."""
    return [render_tile(scene, tile) for tile in tiles]


def _render_threads(scene: Scene, tiles: list[Tile], workers: int) -> list[bytes]:
    """Rend les tuiles avec un pool de threads."""
    # Pool de threads (ThreadPoolExecutor.map) : les threads partagent la
    # mémoire, donc `scene` n'est pas copiée. Mais à cause du GIL, un seul thread
    # exécute du code Python à la fois : aucun gain attendu sur ce calcul CPU.
    with cf.ThreadPoolExecutor(workers) as pool:
        return list(pool.map(lambda tile: render_tile(scene, tile), tiles))


def _render_processes(scene: Scene, tiles: list[Tile], workers: int) -> list[bytes]:
    """Rend les tuiles avec un pool de processus."""
    # Pool de processus (Pool.starmap) : chaque processus a son propre
    # interpréteur et son propre GIL, donc les cœurs travaillent vraiment en parallèle.
    # Sérialisation : les processus ne partagent pas la mémoire. La scène et
    # la tuile sont envoyées à chaque processus par pickle, et les pixels reviennent
    # de la même façon. C'est le coût de communication inter-processus (IPC).
    args = [(scene, tile) for tile in tiles]
    with mp.Pool(processes=workers) as pool:
        # chunksize=1 : chaque processus prend une tuile à la fois. Les tuiles n'ont
        # pas toutes le même coût (ciel vide ou miroir), cela équilibre la charge.
        return pool.starmap(render_tile, args, chunksize=1)


def render_frame_local(scene: Scene, frame: int, mode: str = "processes",
                       workers: int | None = None, tile_size: int = 32) -> bytearray:
    """Rend une image complète avec le mode choisi et renvoie ses pixels RGB."""
    workers = workers or mp.cpu_count()
    tiles = split_frame(frame, scene.width, scene.height, tile_size)
    if mode == "seq":
        results = _render_seq(scene, tiles)
    elif mode == "threads":
        results = _render_threads(scene, tiles, workers)
    elif mode == "processes":
        results = _render_processes(scene, tiles, workers)
    else:
        raise ValueError(f"mode inconnu : {mode} (choix : {MODES})")
    # map et starmap rendent les résultats dans l'ordre des tuiles
    image = bytearray(scene.width * scene.height * 3)
    for tile, pixels in zip(tiles, results):
        paste_tile(image, scene.width, tile, pixels)
    return image
