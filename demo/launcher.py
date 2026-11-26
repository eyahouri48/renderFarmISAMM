"""Démo tout-en-un : lance la ferme sur ce PC, tue un worker, vérifie que le rendu finit.

    python -m demo.launcher                             # 3 workers, panne après 3 s
    python -m demo.launcher --workers 4 --crash-after 0 # sans panne
"""
from __future__ import annotations

import argparse
import functools
import logging
import multiprocessing as mp
import os
import threading
import time
from typing import Any

import config
from client.submit import submit_job
from coordinator.server import Coordinator
from render.image_io import write_png
from render.scene_loader import load_json
from worker.worker_node import WorkerNode

READY_TIMEOUT = 15  # secondes laissées à chaque processus pour démarrer


def run_coordinator(port: int, events: Any) -> None:
    """Corps du processus coordinateur."""
    logging.basicConfig(level=logging.WARNING, format="\n[coordinateur] %(message)s")
    try:
        Coordinator("127.0.0.1", port).start()
    except OSError as exc:
        events.put(f"ERREUR: impossible de démarrer le coordinateur sur le port {port} : {exc}")
        return
    events.put("coordinateur prêt")
    while True:  # tourne jusqu'à ce que le lanceur appelle terminate()
        time.sleep(1)


def run_worker(name: str, port: int, procs: int, events: Any, log_dir: str) -> None:
    """Corps d'un processus worker."""
    # Les messages d'erreur de ce worker (et des processus de son Pool) vont dans un
    # fichier journal, pour ne pas brouiller l'affichage de la démo quand on le tue.
    journal = open(os.path.join(log_dir, f"{name}.log"), "w", encoding="utf-8")
    os.dup2(journal.fileno(), 2)  # 2 = sortie d'erreur du processus
    ready = functools.partial(events.put, f"{name} connecté")
    WorkerNode("127.0.0.1", port, name, procs, on_connected=ready).run()


def crash(victim: mp.Process, delay: float) -> None:
    """Simule une panne franche : le processus est tué sans pouvoir prévenir personne."""
    time.sleep(delay)
    print(f"\n>>> PANNE SIMULÉE : arrêt brutal de {victim.name}")
    #  terminate() : met fin au processus de force
    victim.terminate()


def start_farm(args: argparse.Namespace) -> tuple[mp.Process, list[mp.Process]]:
    """Lance le coordinateur puis les workers, et attend que chacun soit prêt."""
    #  Queue de multiprocessing : les processus fils préviennent le lanceur
    # qu'ils sont prêts. Les processus ne partagent pas la mémoire, ils s'envoient des messages.
    events: Any = mp.Queue()
    coordinator = mp.Process(target=run_coordinator, args=(args.port, events), name="coordinateur")
    coordinator.start()
    msg = events.get(timeout=READY_TIMEOUT)
    if msg.startswith("ERREUR"):
        coordinator.join(timeout=5)
        raise RuntimeError(msg)
    print(msg)
    workers = [mp.Process(target=run_worker, name=f"pc{i + 1}",
                          args=(f"pc{i + 1}", args.port, args.procs, events, args.out))
               for i in range(args.workers)]
    for w in workers:
        w.start()
    for _ in workers:
        print(events.get(timeout=READY_TIMEOUT))
    return coordinator, workers


def render_demo(args: argparse.Namespace) -> dict[str, Any]:
    """Joue le rôle du client : demande le rendu et enregistre les images."""
    data = load_json("scenes/demo.json")
    data["samples"] = args.samples

    def save(frame: int, width: int, height: int, pixels: bytes) -> None:
        write_png(os.path.join(args.out, f"frame_{frame:04d}.png"), width, height, pixels)
        print(f"\nimage {frame} terminée")

    def show(done: int, total: int) -> None:
        print(f"\r{done}/{total} tuiles", end="", flush=True)

    return submit_job("127.0.0.1", args.port, data, list(range(args.count)),
                      config.TILE_SIZE, save, show)


def stop_farm(coordinator: mp.Process, workers: list[mp.Process]) -> None:
    """Arrêt propre : sans coordinateur, les workers voient leur connexion se fermer
    et se terminent d'eux-mêmes. terminate() ne sert qu'aux retardataires."""
    coordinator.terminate()
    for process in workers:
        process.join(timeout=5)
        if process.is_alive():
            process.terminate()
    coordinator.join()


def main() -> None:
    parser = argparse.ArgumentParser(description="Démo locale avec panne simulée")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--procs", type=int, default=1, help="processus par worker")
    parser.add_argument("--crash-after", type=float, default=3.0, help="0 = pas de panne")
    parser.add_argument("--count", type=int, default=4, help="nombre d'images")
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument("--port", type=int, default=config.COORD_TCP_PORT)
    parser.add_argument("--out", default="out/demo")
    args = parser.parse_args()

    os.makedirs(args.out, exist_ok=True)
    coordinator, workers = start_farm(args)
    if args.crash_after > 0:
        # Un thread du lanceur déclenche la panne pendant que le rendu est en cours.
        # (Seul le processus parent peut appeler terminate() sur ses fils.)
        threading.Thread(target=crash, args=(workers[-1], args.crash_after), daemon=True).start()
    try:
        result = render_demo(args)
        print(f"\nRendu complet en {result['seconds']} s. Tuiles par worker : {result['by_worker']}")
        print("État des workers :", {w.name: "en marche" if w.is_alive() else "ARRÊTÉ" for w in workers})
    finally:
        stop_farm(coordinator, workers)


if __name__ == "__main__":
    main()
