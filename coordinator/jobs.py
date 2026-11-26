"""Un « job » = le travail demandé par un étudiant : une scène et une liste d'images.

Le job garde les tuiles encore attendues, assemble les pixels reçus et signale
chaque image terminée au thread qui parle avec le client.
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Any

import config
from render.renderer import paste_tile
from render.scene_loader import build_scene
from render.tiles import Tile, split_frame


def check_request(scene_data: Any, frames: Any, tile_size: Any) -> str | None:
    """Vérifie une demande venue du réseau. Renvoie un message d'erreur, ou None."""
    if not isinstance(scene_data, dict):
        return "scène invalide"
    side_ok = all(isinstance(scene_data.get(k), int)
                  and 1 <= scene_data[k] <= config.MAX_IMAGE_SIDE for k in ("width", "height"))
    if not side_ok:
        return f"largeur et hauteur doivent être entre 1 et {config.MAX_IMAGE_SIDE}"
    if scene_data.get("samples", 1) not in (1, 2, 3, 4) or scene_data.get("max_depth", 2) not in range(6):
        return "samples doit valoir 1 à 4 et max_depth 0 à 5"
    if (not isinstance(frames, list) or not 1 <= len(frames) <= config.MAX_FRAMES
            or not all(isinstance(f, int) and f >= 0 for f in frames) or len(set(frames)) != len(frames)):
        return f"liste d'images invalide (1 à {config.MAX_FRAMES} numéros distincts)"
    if not isinstance(tile_size, int) or not 8 <= tile_size <= 512:
        return "taille de tuile invalide (8 à 512)"
    try:
        build_scene(scene_data, frames[0])  # la scène est-elle complète et bien typée ?
    except (KeyError, TypeError, ValueError, IndexError, AttributeError) as exc:
        return f"scène incomplète ou mal formée : {exc!r}"
    return None


class Job:
    """Un travail de rendu : ses tuiles attendues, ses images en cours, ses images finies."""
    def __init__(self, job_id: str, scene_data: dict[str, Any], frames: list[int],
                 tile_size: int) -> None:
        self.job_id = job_id
        self.scene_data = scene_data
        self.width: int = scene_data["width"]
        self.height: int = scene_data["height"]
        self.tiles: list[Tile] = [t for f in frames
                                  for t in split_frame(f, self.width, self.height, tile_size)]
        self.total = len(self.tiles)
        # Par image : les tuiles pas encore reçues (identifiant -> tuile)
        self._pending: dict[int, dict[str, Tile]] = {f: {} for f in frames}
        for t in self.tiles:
            self._pending[t.frame][t.tile_id] = t
        self._images: dict[int, bytearray] = {}        # images en cours d'assemblage
        self._ready: deque[tuple[int, bytes]] = deque()  # images finies, à envoyer au client
        self._by_worker: dict[str, int] = {}           # nombre de tuiles par worker
        # Pour le tableau de bord : qui a rendu quelle tuile, et la dernière image finie
        self._owners: dict[int, list[list[Any]]] = {}  # image -> [[x, y, w, h, worker], ...]
        self._last: tuple[int, bytes, list[list[Any]]] | None = None
        self._finished: dict[int, bytes] = {}          # dernières images finies (vignettes)
        self._cond = threading.Condition()

    def add_result(self, frame: int, tile_id: str, pixels: bytes, worker_id: str) -> bool:
        """Range les pixels d'une tuile. Renvoie False si elle est refusée.

        Une tuile peut arriver deux fois (recalculée après une panne) : la seconde
        est ignorée. La géométrie vient de NOTRE liste, pas du message du worker.
        """
        with self._cond:
            tile = self._pending.get(frame, {}).get(tile_id)
            if tile is None or len(pixels) != tile.w * tile.h * 3:
                return False
            image = self._images.setdefault(frame, bytearray(self.width * self.height * 3))
            paste_tile(image, self.width, tile, pixels)
            del self._pending[frame][tile_id]
            self._by_worker[worker_id] = self._by_worker.get(worker_id, 0) + 1
            self._owners.setdefault(frame, []).append([tile.x, tile.y, tile.w, tile.h, worker_id])
            if not self._pending[frame]:  # dernière tuile de cette image
                del self._pending[frame]
                pixels = bytes(self._images.pop(frame))
                self._last = (frame, pixels, self._owners.pop(frame))
                self._finished[frame] = pixels
                if len(self._finished) > config.KEPT_FRAMES:  # mémoire bornée : on oublie la plus ancienne
                    del self._finished[next(iter(self._finished))]
                self._ready.append((frame, pixels))
                self._cond.notify_all()
            return True

    def next_frame(self, timeout: float) -> tuple[int, bytes] | None:
        """Attend une image terminée : (numéro, pixels RGB), ou None après `timeout`."""
        with self._cond:
            self._cond.wait_for(lambda: self._ready or not self._pending, timeout)
            return self._ready.popleft() if self._ready else None

    def is_finished(self) -> bool:
        """Vrai quand toutes les images ont été calculées ET remises au client."""
        with self._cond:
            return not self._pending and not self._ready

    def stats(self) -> tuple[int, dict[str, int]]:
        """(nombre de tuiles reçues, répartition par worker)."""
        with self._cond:
            return sum(self._by_worker.values()), dict(self._by_worker)

    def preview(self) -> tuple[int | None, bytes, list[list[Any]]]:
        """Pour le tableau de bord : (image, pixels, tuiles avec leur worker).

        Montre l'image en cours d'assemblage (les tuiles manquantes sont noires),
        ou à défaut la dernière image terminée.
        """
        with self._cond:
            if self._images:
                frame = min(self._images)
                return frame, bytes(self._images[frame]), list(self._owners[frame])
            return self._last if self._last else (None, b"", [])

    def finished_frames(self) -> list[int]:
        """Numéros des images finies encore gardées en mémoire."""
        with self._cond:
            return list(self._finished)

    def frame_pixels(self, frame: int) -> bytes | None:
        """Pixels d'une image finie, ou None si elle n'est pas (ou plus) gardée."""
        with self._cond:
            return self._finished.get(frame)
