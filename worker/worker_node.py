"""Nœud de calcul : reçoit des tuiles par TCP et les rend sur tous ses cœurs.

    python -m worker.worker_node --id pc1
    python -m worker.worker_node --id pc2 --host 192.168.1.15 --procs 4
"""
from __future__ import annotations

import argparse
import functools
import logging
import multiprocessing as mp
import signal
import socket
from typing import Any, Callable

import config
from common.protocol import ConnectionClosed, ProtocolError, recv_msg, send_msg
from worker.heartbeat import HeartbeatSender
from render.renderer import render_tile
from render.scene_loader import build_scene
from render.tiles import Tile

log = logging.getLogger("worker")
MAX_TILE_SIDE = 512

# Compteur de tuiles rendues, partagé entre les processus du Pool. Chaque processus
# reçoit sa référence au démarrage (voir _init_process) : une mémoire partagée ne
# peut pas être envoyée avec les arguments d'une tâche.
_counter: Any = None


def _init_process(counter: Any) -> None:
    """Exécutée une fois dans chaque processus du Pool, à sa création."""
    global _counter
    _counter = counter
    signal.signal(signal.SIGINT, signal.SIG_IGN)


def render_task(scene_data: dict[str, Any], tile_dict: dict[str, int]) -> bytes:
    """Exécutée dans un processus du Pool : rend une tuile et renvoie ses pixels."""
    tile = Tile.from_dict(tile_dict)
    if not (0 < tile.w <= MAX_TILE_SIDE and 0 < tile.h <= MAX_TILE_SIDE):
        raise ValueError("tuile trop grande")
    pixels = render_tile(build_scene(scene_data, tile.frame), tile)
    if _counter is not None:
        with _counter.get_lock():
            _counter.value += 1
    return pixels


class WorkerNode:
    """Un nœud de calcul : connexion au coordinateur, Pool de processus, heartbeat."""
    def __init__(self, host: str, port: int, worker_id: str, procs: int,
                 on_connected: Callable[[], None] | None = None) -> None:
        self._address = (host, port)
        self._worker_id = worker_id
        self._procs = procs
        self._on_connected = on_connected  # appelée une fois inscrit (utile au lanceur)
        self._sock: socket.socket | None = None

    def run(self) -> None:
        """Se connecte, s'inscrit, puis traite les tuiles jusqu'à la fermeture de la connexion."""
        self._sock = socket.create_connection(self._address)
        send_msg(self._sock, {"type": "REGISTER", "worker_id": self._worker_id,
                              "cpus": self._procs})
        log.info("worker %s connecté à %s:%d (%d processus)",
                 self._worker_id, *self._address, self._procs)
        if self._on_connected:
            self._on_connected()
        # Mode « spawn » : chaque processus du Pool démarre avec un interpréteur neuf.
        # C'est le mode de Windows ; on l'impose aussi sous Linux, où le mode par défaut
        # (fork) peut bloquer quand le programme a déjà plusieurs threads.
        ctx = mp.get_context("spawn")
        counter = ctx.Value("i", 0)
        with ctx.Pool(self._procs, initializer=_init_process, initargs=(counter,)) as pool:
            heartbeat = HeartbeatSender(self._address, self._worker_id, counter)
            heartbeat.start()
            try:
                self._receive_tasks(pool)
            except (ConnectionClosed, ProtocolError, OSError) as exc:
                log.info("worker %s arrêté (%s)", self._worker_id, exc)
            except KeyboardInterrupt:
                # Ctrl+C : les enfants du Pool l'ont ignoré (SIG_IGN dans _init_process),
                # donc seul le processus principal arrive ici. On arrête proprement le
                # heartbeat et on ferme la socket AVANT le nettoyage du Pool, pour que le
                # coordinateur détecte la déconnexion immédiatement.
                log.info("worker %s : arrêt demandé (Ctrl+C)", self._worker_id)
            finally:
                heartbeat.stop()
        self._sock.close()

    def _receive_tasks(self, pool: Any) -> None:
        """Boucle de réception : chaque TASK reçue est confiée au Pool."""
        while True:
            header, _ = recv_msg(self._sock)
            if header["type"] == "ERROR":
                log.error("refusé par le coordinateur : %s", header.get("message"))
                return
            if header["type"] != "TASK":
                continue
            tile = header["tile"]
            reply = {"type": "RESULT", "job_id": header["job_id"], "frame": tile["frame"],
                     "tile_id": Tile.from_dict(tile).tile_id}
            # apply_async ne bloque pas : la tuile part dans le Pool et on revient tout
            # de suite attendre la suivante. Quand un processus a fini, le Pool appelle
            # `callback` avec les pixels (dans un thread interne du Pool, toujours le même).
            pool.apply_async(render_task, (header["scene"], tile),
                             callback=functools.partial(self._send_result, reply),
                             error_callback=self._on_error)

    def _send_result(self, reply: dict[str, Any], pixels: bytes) -> None:
        """Appelée par le Pool quand une tuile est prête : renvoie ses pixels."""
        try:
            send_msg(self._sock, reply, pixels)
        except (ConnectionClosed, OSError):
            pass  # coordinateur parti : la boucle de réception s'en apercevra

    def _on_error(self, exc: BaseException) -> None:
        """Tuile impossible à rendre : on coupe, le coordinateur la redonnera à un autre."""
        log.error("échec du rendu : %r", exc)
        self.stop()

    def stop(self) -> None:
        """Ferme la connexion, ce qui débloque recv et termine run()."""
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker RenderFarm")
    parser.add_argument("--id", default=socket.gethostname(), help="nom unique du worker")
    parser.add_argument("--host", default=config.COORD_HOST, help="adresse du coordinateur")
    parser.add_argument("--port", type=int, default=config.COORD_TCP_PORT)
    parser.add_argument("--procs", type=int, default=mp.cpu_count())
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    try:
        WorkerNode(args.host, args.port, args.id, args.procs).run()
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        log.error("connexion impossible au coordinateur : %s", exc)


if __name__ == "__main__":
    main()
