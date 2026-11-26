"""Plusieurs étudiants envoient un rendu en même temps (client asyncio).

    python -m client.multi_submit                    # 3 étudiants : 4, 1 et 1 image(s)
    python -m client.multi_submit --counts 6 2 --samples 2

Chaque étudiant est une coroutine : un seul thread suit toutes les connexions.
Les images reçues passent par une asyncio.Queue vers une coroutine qui les enregistre.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import time
from typing import Any

import config
from common.async_protocol import recv_msg_async, send_msg_async
from common.protocol import ConnectionClosed, ProtocolError
from render.image_io import write_png
from render.scene_loader import load_json


async def render_job(name: str, args: argparse.Namespace, scene: dict[str, Any],
                     frames: list[int], images: asyncio.Queue) -> float:
    """Un étudiant : envoie sa demande, reçoit ses images. Renvoie la durée en secondes."""
    start = time.perf_counter()
    reader, writer = await asyncio.open_connection(args.host, args.port)
    try:
        await send_msg_async(writer, {"type": "SUBMIT", "scene": scene, "frames": frames,
                                      "tile_size": config.TILE_SIZE})
        while True:
            header, pixels = await recv_msg_async(reader)
            if header["type"] == "ERROR":
                raise RuntimeError(header.get("message", "erreur inconnue"))
            if header["type"] == "FRAME":
                # Producteur : dépose l'image dans la file et retourne écouter le réseau
                await images.put((name, header["frame"], header["width"], header["height"], pixels))
            elif header["type"] == "DONE":
                return time.perf_counter() - start
    finally:
        writer.close()


async def save_images(images: asyncio.Queue, out_dir: str) -> None:
    """Consommateur : enregistre les images, jusqu'au signal de fin (None)."""
    while True:
        item = await images.get()
        if item is None:
            break
        name, frame, width, height, pixels = item
        path = os.path.join(out_dir, f"{name}_frame_{frame:04d}.png")
        write_png(path, width, height, pixels)
        print(f"  {name} : image {frame} enregistrée")
        images.task_done()


async def run(args: argparse.Namespace) -> None:
    """Lance tous les étudiants en même temps et attend la fin de tous."""
    scene = load_json(args.scene)
    scene["samples"] = args.samples
    os.makedirs(args.out, exist_ok=True)
    images: asyncio.Queue = asyncio.Queue()
    saver = asyncio.create_task(save_images(images, args.out))

    jobs, first = [], 0
    for i, count in enumerate(args.counts):
        frames = list(range(first, first + count))
        first += count
        jobs.append(asyncio.wait_for(render_job(f"etudiant{i + 1}", args, scene, frames, images),
                                     args.timeout))
    print(f"{len(jobs)} étudiants envoient leur demande en même temps : {args.counts} image(s)")
    results = await asyncio.gather(*jobs, return_exceptions=True)

    await images.join()
    await images.put(None)  # signal de fin pour le consommateur
    await saver
    for i, result in enumerate(results):
        if isinstance(result, asyncio.TimeoutError):
            print(f"etudiant{i + 1} : délai de {args.timeout} s dépassé")
        elif isinstance(result, (OSError, RuntimeError, ConnectionClosed, ProtocolError)):
            print(f"etudiant{i + 1} : échec ({result})")
        elif isinstance(result, BaseException):
            raise result  # erreur inattendue : on ne la cache pas
        else:
            print(f"etudiant{i + 1} : {args.counts[i]} image(s) en {result:.1f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Plusieurs rendus simultanés (asyncio)")
    parser.add_argument("--scene", default="scenes/demo.json")
    parser.add_argument("--host", default=config.COORD_HOST)
    parser.add_argument("--port", type=int, default=config.COORD_TCP_PORT)
    parser.add_argument("--counts", type=int, nargs="+", default=[4, 1, 1],
                        help="nombre d'images demandé par chaque étudiant")
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--out", default="out/multi")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
