"""Dialogue entre le coordinateur et un programme de suivi (le tableau de bord).

Deux demandes possibles sur cette connexion :
  - STATUS : le coordinateur répond par un instantané (workers connectés, jobs en
    cours, pixels de l'image en cours du job le plus ancien) ;
  - FRAME  : il renvoie les pixels d'une image terminée (pour les vignettes).
"""
from __future__ import annotations

import socket
from typing import Any

from common.protocol import recv_msg, send_msg
from coordinator.registry import State


def build_status(state: State) -> tuple[dict[str, Any], bytes]:
    """Photographie l'état partagé. Chaque registre est lu sous son propre verrou."""
    workers = [{"id": w.worker_id, "ip": w.ip, "cpus": w.cpus, "rendered": w.rendered}
               for w in state.workers.snapshot()]
    jobs = []
    running = state.jobs.snapshot()
    for job in running:
        done, by_worker = job.stats()
        jobs.append({"job_id": job.job_id, "done": done, "total": job.total,
                     "by_worker": by_worker})
    # Aperçu : le job en cours le plus ancien, sinon le dernier job terminé
    # (pour que sa dernière image reste affichée entière, et non figée avant la fin).
    shown = running[0] if running else state.jobs.last_finished()
    preview, pixels = None, b""
    if shown is not None:
        frame, pixels, tiles = shown.preview()
        preview = {"job_id": shown.job_id, "frame": frame, "tiles": tiles,
                   "width": shown.width, "height": shown.height,
                   "finished": shown.finished_frames()}
    header = {"type": "STATUS", "workers": workers, "jobs": jobs, "preview": preview,
              "waiting": len(state.queue)}
    return header, pixels


def build_frame(state: State, request: dict[str, Any]) -> tuple[dict[str, Any], bytes]:
    """Réponse à une demande FRAME : les pixels d'une image terminée d'un job."""
    job_id, frame = request.get("job_id"), request.get("frame")
    job = state.jobs.get(job_id) if isinstance(job_id, str) else None
    last = state.jobs.last_finished()
    if job is None and last is not None and last.job_id == job_id:
        job = last  # job terminé il y a un instant : ses images sont encore là
    pixels = job.frame_pixels(frame) if job is not None and isinstance(frame, int) else None
    if job is None or pixels is None:
        return {"type": "ERROR", "message": "image indisponible"}, b""
    return {"type": "FRAME", "job_id": job_id, "frame": frame,
            "width": job.width, "height": job.height}, pixels


def serve_monitor(sock: socket.socket, request: dict[str, Any], state: State) -> None:
    """Répond à chaque demande jusqu'à la fermeture de la connexion."""
    while True:
        if request["type"] == "STATUS":
            send_msg(sock, *build_status(state))
        elif request["type"] == "FRAME":
            send_msg(sock, *build_frame(state, request))
        else:
            return
        request, _ = recv_msg(sock)  # attend la demande suivante
