"""Surveillance des workers par battements de cœur UDP.

La fermeture de la connexion TCP révèle un worker qui s'arrête ou plante. Mais un
worker FIGÉ (boucle infinie, PC en veille, câble débranché) garde sa connexion
ouverte sans plus rien calculer. Le coordinateur attend donc un message UDP
régulier de chaque worker ; après HEARTBEAT_TIMEOUT secondes de silence, il coupe
sa connexion TCP, ce qui rend ses tuiles à la file (voir worker_session.py).
"""
from __future__ import annotations

import json
import logging
import socket
import threading

import config
from coordinator.registry import WorkerRegistry

log = logging.getLogger("coordinateur")


class HeartbeatMonitor(threading.Thread):
    """Thread qui reçoit les heartbeats et déconnecte les workers silencieux."""
    def __init__(self, host: str, port: int, workers: WorkerRegistry) -> None:
        super().__init__(daemon=True, name="moniteur-heartbeat")
        self._workers = workers
        self._running = True
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((host, port))
        self._sock.settimeout(0.5)  # pour vérifier régulièrement les délais et l'arrêt

    def run(self) -> None:
        """Boucle du thread : recevoir un battement, puis vérifier les délais."""
        while self._running:
            try:
                data, (ip, _port) = self._sock.recvfrom(1024)
                self._on_heartbeat(data, ip)
            except socket.timeout:
                pass
            except OSError:
                # Sous Windows, recvfrom signale parfois une erreur liée à un envoi
                # précédent ; ce n'est pas grave pour de l'UDP, on continue.
                continue
            self._disconnect_silent_workers()
        self._sock.close()

    def _on_heartbeat(self, data: bytes, ip: str) -> None:
        """Décode un datagramme et met à jour le registre."""
        try:
            message = json.loads(data.decode("utf-8"))
            worker_id, rendered = str(message["worker_id"]), int(message["rendered"])
        except (ValueError, KeyError, TypeError):
            return  # datagramme illisible : ignoré
        self._workers.heartbeat(worker_id, ip, rendered)

    def _disconnect_silent_workers(self) -> None:
        """Coupe la connexion TCP des workers qui ne battent plus."""
        for info in self._workers.take_expired(config.HEARTBEAT_TIMEOUT):
            log.warning("worker %s silencieux depuis %.0f s : déclaré en panne",
                        info.worker_id, config.HEARTBEAT_TIMEOUT)
            try:
                # Couper la socket réveille le thread bloqué sur recv pour ce worker
                info.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # déjà fermée

    def stop(self) -> None:
        """Demande l'arrêt du thread et attend sa fin."""
        self._running = False
        self.join()
