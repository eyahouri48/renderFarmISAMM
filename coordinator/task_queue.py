"""File d'attente des tuiles à calculer : problème producteur / consommateur.

Producteurs  : les threads qui reçoivent les demandes des étudiants (ils déposent
               les tuiles d'un travail, appelé « job »).
Consommateurs: les threads qui servent les workers (ils retirent une tuile et
               l'envoient au worker).

Deux propriétés en plus d'une file ordinaire :
  - bornée  : si elle est pleine, le producteur attend (pas de mémoire qui explose) ;
  - équitable: les jobs sont servis à tour de rôle. Un étudiant qui envoie une
               grosse animation ne bloque pas celui qui envoie une seule image.
"""
from __future__ import annotations

import threading
from collections import OrderedDict, deque
from typing import Any


class TaskQueue:
    """File bornée et équitable de tuiles, partagée entre threads."""
    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._size = 0
        self._closed = False
        # Une petite file par job, dans l'ordre où les jobs seront servis
        self._jobs: OrderedDict[str, deque[Any]] = OrderedDict()
        self._cond = threading.Condition()

    def put(self, job_id: str, task: Any) -> None:
        """Dépose une tuile. Bloque tant que la file est pleine."""
        with self._cond:
            while self._size >= self._capacity and not self._closed:
                self._cond.wait()  # relâche le verrou et s'endort, de manière atomique
            if self._closed:
                raise RuntimeError("file fermée")
            self._jobs.setdefault(job_id, deque()).append(task)
            self._size += 1
            self._cond.notify_all()  # réveille les consommateurs en attente

    def requeue(self, job_id: str, task: Any) -> None:
        """Remet en tête une tuile dont le worker est tombé en panne.

        Ne bloque jamais, même si la file est pleine : cette tuile avait déjà été
        acceptée, et le thread qui gère la panne ne doit pas rester coincé.
        """
        with self._cond:
            self._jobs.setdefault(job_id, deque()).appendleft(task)
            self._jobs.move_to_end(job_id, last=False)  # ce job sera servi en premier
            self._size += 1
            self._cond.notify_all()

    def get(self, timeout: float | None = None) -> tuple[str, Any] | None:
        """Retire une tuile : (job_id, tuile). Bloque tant que la file est vide.

        Renvoie None si la file est fermée, ou si `timeout` secondes sont passées.
        """
        with self._cond:
            ready = self._cond.wait_for(lambda: self._size > 0 or self._closed, timeout)
            if not ready or self._size == 0:
                return None
            job_id, tasks = next(iter(self._jobs.items()))  # job dont c'est le tour
            task = tasks.popleft()
            if tasks:
                self._jobs.move_to_end(job_id)  # ce job repasse en fin de tour
            else:
                del self._jobs[job_id]
            self._size -= 1
            self._cond.notify_all()  # réveille les producteurs bloqués (file pleine)
            return job_id, task

    def remove_job(self, job_id: str) -> None:
        """Retire les tuiles d'un job abandonné (son client s'est déconnecté)."""
        with self._cond:
            self._size -= len(self._jobs.pop(job_id, ()))
            self._cond.notify_all()  # des places se sont libérées

    def close(self) -> None:
        """Arrêt du serveur : réveille tous les threads en attente."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def __len__(self) -> int:
        with self._cond:
            return self._size
