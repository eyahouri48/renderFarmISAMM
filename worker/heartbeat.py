"""Battement de cœur du worker : « je suis vivant », envoyé en UDP toutes les 2 s."""
from __future__ import annotations

import json
import socket
import threading
import time
from typing import Any

import config


class HeartbeatSender(threading.Thread):
    """Thread qui envoie régulièrement un battement de cœur au coordinateur."""
    def __init__(self, coordinator: tuple[str, int], worker_id: str, counter: Any) -> None:
        super().__init__(daemon=True, name="heartbeat")
        self._coordinator = coordinator
        self._worker_id = worker_id
        self._counter = counter  # multiprocessing.Value : tuiles rendues par le Pool
        self._running = True

    def run(self) -> None:
        """Boucle du thread : un datagramme toutes les HEARTBEAT_PERIOD secondes."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while self._running:
            message = {"worker_id": self._worker_id, "rendered": self._counter.value}
            try:
                sock.sendto(json.dumps(message).encode("utf-8"), self._coordinator)
            except OSError:
                pass  # réseau indisponible un instant : on réessaiera au prochain tour
            time.sleep(config.HEARTBEAT_PERIOD)
        sock.close()

    def stop(self) -> None:
        """Demande l'arrêt du thread."""
        self._running = False
