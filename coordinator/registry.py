"""Registres partagés entre tous les threads du coordinateur.

Chaque connexion est servie par son propre thread ; ces deux dictionnaires sont
donc lus et modifiés par plusieurs threads en même temps. Un verrou protège chacun.
"""
from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass, field

from coordinator.jobs import Job
from coordinator.task_queue import TaskQueue


@dataclass
class WorkerInfo:
    """Fiche d'un worker connecté."""
    worker_id: str
    ip: str
    cpus: int
    sock: socket.socket  # connexion TCP du worker (pour pouvoir la couper s'il est figé)
    rendered: int = 0    # tuiles rendues, d'après son dernier heartbeat
    # Horloge LOCALE du coordinateur. On ne compare jamais les horloges de deux machines.
    last_seen: float = field(default_factory=time.monotonic)


class WorkerRegistry:
    """Les workers actuellement connectés."""

    def __init__(self) -> None:
        self._workers: dict[str, WorkerInfo] = {}
        self._lock = threading.Lock()

    def add(self, info: WorkerInfo) -> bool:
        """Inscrit un worker. Renvoie False si son identifiant est déjà pris."""
        with self._lock:
            if info.worker_id in self._workers:
                return False
            self._workers[info.worker_id] = info
            return True

    def remove(self, worker_id: str) -> None:
        with self._lock:
            self._workers.pop(worker_id, None)

    def heartbeat(self, worker_id: str, ip: str, rendered: int) -> None:
        """Note qu'un worker vient de donner signe de vie."""
        with self._lock:
            info = self._workers.get(worker_id)
            if info is not None and info.ip == ip:  # doit venir de la même machine
                info.last_seen = time.monotonic()
                info.rendered = rendered

    def take_expired(self, timeout: float) -> list[WorkerInfo]:
        """Workers silencieux depuis plus de `timeout` secondes."""
        now = time.monotonic()
        with self._lock:
            expired = [w for w in self._workers.values() if now - w.last_seen > timeout]
            for w in expired:
                w.last_seen = now  # évite de le signaler à chaque passage
            return expired

    def snapshot(self) -> list[WorkerInfo]:
        """Copie de la liste, utilisable sans verrou par l'appelant."""
        with self._lock:
            return list(self._workers.values())


class JobRegistry:
    """Les jobs en cours, retrouvés par leur identifiant."""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._last_finished: Job | None = None  # gardé pour l'aperçu du tableau de bord
        self._lock = threading.Lock()

    def add(self, job: Job) -> None:
        with self._lock:
            self._jobs[job.job_id] = job

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def remove(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.pop(job_id, None)
            if job is not None:
                self._last_finished = job

    def last_finished(self) -> Job | None:
        """Dernier job retiré : permet d'afficher son image finale, complète."""
        with self._lock:
            return self._last_finished

    def snapshot(self) -> list[Job]:
        """Copie de la liste des jobs, du plus ancien au plus récent."""
        with self._lock:
            return list(self._jobs.values())


@dataclass
class State:
    """Tout l'état partagé du coordinateur, passé en paramètre aux threads."""
    queue: TaskQueue
    jobs: JobRegistry
    workers: WorkerRegistry
