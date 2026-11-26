"""Dialogue entre le coordinateur et UN client (un étudiant qui demande un rendu).

Messages envoyés au client : ACCEPTED, puis PROGRESS (régulièrement) et FRAME
(une par image terminée, avec ses pixels), et enfin DONE.
"""
from __future__ import annotations

import logging
import socket
import time
import uuid
from typing import Any

from common.protocol import send_msg
from coordinator.jobs import Job, check_request
from coordinator.registry import State

log = logging.getLogger("coordinateur")
PROGRESS_PERIOD = 1.0  # secondes entre deux messages de progression


def serve_client(sock: socket.socket, header: dict[str, Any], state: State) -> None:
    """Sert un client du début à la fin : vérification, dépôt des tuiles, envoi des images."""
    scene, frames, tile_size = header.get("scene"), header.get("frames"), header.get("tile_size")
    error = check_request(scene, frames, tile_size)
    if error:
        send_msg(sock, {"type": "ERROR", "message": error})
        return
    job = Job(uuid.uuid4().hex[:8], scene, frames, tile_size)
    state.jobs.add(job)
    log.info("job %s accepté : %d image(s), %d tuiles", job.job_id, len(frames), job.total)
    start = time.perf_counter()
    try:
        send_msg(sock, {"type": "ACCEPTED", "job_id": job.job_id, "total": job.total})
        # Producteur : dépose les tuiles. Si la file est pleine, put() attend.
        for tile in job.tiles:
            state.queue.put(job.job_id, tile)
        _send_frames(sock, job)
        done, by_worker = job.stats()
        send_msg(sock, {"type": "DONE", "seconds": round(time.perf_counter() - start, 2),
                        "tiles": done, "by_worker": by_worker})
        log.info("job %s terminé", job.job_id)
    finally:
        # Client parti ou job fini : on nettoie pour ne pas calculer dans le vide
        state.jobs.remove(job.job_id)
        state.queue.remove_job(job.job_id)


def _send_frames(sock: socket.socket, job: Job) -> None:
    """Envoie chaque image dès qu'elle est complète, et la progression entre-temps."""
    while not job.is_finished():
        ready = job.next_frame(timeout=PROGRESS_PERIOD)
        if ready is not None:
            frame, pixels = ready
            send_msg(sock, {"type": "FRAME", "frame": frame,
                            "width": job.width, "height": job.height}, pixels)
        # Si le client s'est déconnecté, cet envoi échoue et le job est abandonné
        send_msg(sock, {"type": "PROGRESS", "done": job.stats()[0], "total": job.total})
