"""Dialogue entre le coordinateur et UN worker connecté.

Deux threads se partagent la même connexion TCP :
  - le thread « distributeur » retire des tuiles de la file et ENVOIE des TASK ;
  - le thread de la connexion REÇOIT les RESULT et range les pixels.
Chacun n'utilise qu'un sens de la socket, donc leurs octets ne se mélangent pas.
"""
from __future__ import annotations

import logging
import socket
import threading
import time
from typing import Any

import config
from common.protocol import ConnectionClosed, ProtocolError, recv_msg, send_msg
from coordinator.registry import State
from render.tiles import Tile

log = logging.getLogger("coordinateur")
WAIT = 0.5  # secondes : durée maximale d'une attente avant de retester l'arrêt


class WorkerSession:
    """État et threads associés à un worker connecté."""
    def __init__(self, sock: socket.socket, worker_id: str, cpus: int, state: State) -> None:
        self._sock = sock
        self._worker_id = worker_id
        self._state = state
        self._slots = threading.Semaphore(cpus)
        # Tuiles envoyées : clé = (job_id, tile_id), valeur = (tuile, horodatage d'envoi).
        # L'horodatage sert à détecter les tuiles bloquées chez un worker à moitié vivant.
        self._in_flight: dict[tuple[str, str], tuple[Tile, float]] = {}
        self._lock = threading.Lock()  # protège _in_flight (partagé par les 2 threads)
        self._running = True

    def run(self) -> None:
        """Boucle de réception. S'exécute dans le thread de la connexion."""
        dispatcher = threading.Thread(target=self._dispatch, name=f"envoi-{self._worker_id}")
        dispatcher.start()
        try:
            while True:
                header, payload = recv_msg(self._sock)
                if header["type"] == "RESULT":
                    self._on_result(header, payload)
        except (ConnectionClosed, ProtocolError, OSError) as exc:
            log.info("worker %s déconnecté (%s)", self._worker_id, exc)
        finally:
            self._running = False
            dispatcher.join()
            self._give_back_tiles()

    def _dispatch(self) -> None:
        """Thread distributeur : consommateur de la file de tâches."""
        queue, jobs = self._state.queue, self._state.jobs
        while self._running:
            self._requeue_stale_tiles()
            if not self._slots.acquire(timeout=WAIT):
                continue  # worker saturé : on reteste l'arrêt puis on réessaie
            item = queue.get(timeout=WAIT)
            job = jobs.get(item[0]) if item else None
            if item is None or job is None:  # rien à faire, ou job abandonné
                self._slots.release()
                continue
            job_id, tile = item
            with self._lock:
                self._in_flight[(job_id, tile.tile_id)] = (tile, time.monotonic())
            task = {"type": "TASK", "job_id": job_id, "tile": tile.to_dict(),
                    "scene": job.scene_data}
            try:
                send_msg(self._sock, task)
            except (ConnectionClosed, OSError):
                return  # connexion morte : run() rendra les tuiles à la file

    def _on_result(self, header: dict[str, Any], payload: bytes) -> None:
        """Traite un RESULT : libère une place et range les pixels dans le job."""
        try:
            job_id = str(header["job_id"])
            frame, tile_id = int(header["frame"]), str(header["tile_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError("RESULT mal formé") from exc
        with self._lock:
            entry = self._in_flight.pop((job_id, tile_id), None)
        if entry is None:
            return  # résultat jamais demandé à ce worker (ou tuile déjà expirée) : ignoré
        known = entry[0]  # la tuile (sans l'horodatage)
        self._slots.release()  # une place se libère chez ce worker
        job = self._state.jobs.get(job_id)
        if job is not None:
            job.add_result(frame, tile_id, payload, self._worker_id)

    def _requeue_stale_tiles(self) -> None:
        """Filet de sécurité : une tuile restée trop longtemps sans réponse est remise
        dans la file, et le worker est déconnecté (son Pool est probablement cassé)."""
        now = time.monotonic()
        with self._lock:
            stale = [(k, entry[0]) for k, entry in self._in_flight.items()
                     if now - entry[1] > config.TILE_TIMEOUT]
            for k, _ in stale:
                del self._in_flight[k]
        if not stale:
            return
        for (job_id, _), tile in stale:
            self._state.queue.requeue(job_id, tile)
            self._slots.release()
        log.warning("%d tuile(s) du worker %s expirée(s) : worker déconnecté",
                    len(stale), self._worker_id)
        self._running = False
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _give_back_tiles(self) -> None:
        """Tolérance aux pannes : les tuiles sans réponse retournent dans la file."""
        with self._lock:
            lost = [(k, entry[0]) for k, entry in self._in_flight.items()]
            self._in_flight.clear()
        # On a relâché notre verrou AVANT d'appeler la file (qui a le sien) : on ne
        # tient jamais deux verrous à la fois, donc pas d'interblocage possible.
        for (job_id, _), tile in lost:
            self._state.queue.requeue(job_id, tile)
        if lost:
            log.warning("%d tuile(s) du worker %s remises dans la file",
                        len(lost), self._worker_id)
