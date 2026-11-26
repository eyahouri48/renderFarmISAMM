"""Tableau de bord web en direct, écrit avec asyncio.

    python -m dashboard.server                     # puis ouvrir http://127.0.0.1:8080
    python -m dashboard.server --coord-host 192.168.1.15

Un seul thread fait deux choses à la fois grâce à la boucle d'événements :
  - il interroge le coordinateur (message STATUS) plusieurs fois par seconde ;
  - il sert les navigateurs en HTTP (la page, l'état en JSON, l'image en PNG).
Ce programme ne fait qu'attendre le réseau : c'est le cas d'usage d'asyncio.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from typing import Any

import config
from common.async_protocol import recv_msg_async, send_msg_async
from common.protocol import ConnectionClosed, ProtocolError
from render.image_io import encode_png

POLL_PERIOD = 0.4   # secondes entre deux demandes au coordinateur
NET_TIMEOUT = 3.0   # délai maximal d'une réponse du coordinateur ou d'un navigateur
MAX_THUMBS = 48     # vignettes gardées en mémoire (les plus anciennes sont oubliées)
PAGE_PATH = os.path.join(os.path.dirname(__file__), "page.html")


class Dashboard:
    """État affiché + les deux rôles : client du coordinateur et serveur HTTP."""
    def __init__(self, coord_host: str, coord_port: int) -> None:
        self._coord = (coord_host, coord_port)
        # État affiché. Pas de verrou : avec asyncio, une seule coroutine s'exécute à la
        # fois, et le passage à une autre n'a lieu que sur un « await ».
        self.status: dict[str, Any] = {"connected": False}
        self.png = b""
        self.thumbs: dict[tuple[str, int], bytes] = {}  # (job, image) -> PNG d'une image finie
        with open(PAGE_PATH, "rb") as f:
            self._page = f.read()

    # --- Côté coordinateur ---------------------------------------------------------
    async def poll_coordinator(self) -> None:
        """Coroutine sans fin : se connecte, interroge, et se reconnecte en cas de coupure."""
        while True:
            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(*self._coord), NET_TIMEOUT)
                while True:
                    await send_msg_async(writer, {"type": "STATUS"})
                    header, pixels = await asyncio.wait_for(recv_msg_async(reader), NET_TIMEOUT)
                    self._update(header, pixels)
                    await self._fetch_finished_frames(reader, writer)
                    await asyncio.sleep(POLL_PERIOD)
            except (OSError, ConnectionClosed, ProtocolError, asyncio.TimeoutError):
                self.status = {"connected": False}
                await asyncio.sleep(2)  # coordinateur absent : on réessaie plus tard
            finally:
                if writer is not None:
                    writer.close()

    async def _fetch_finished_frames(self, reader: asyncio.StreamReader,
                                     writer: asyncio.StreamWriter) -> None:
        """Demande au coordinateur les images finies qu'on n'a pas encore (vignettes)."""
        preview = self.status.get("preview") or {}
        job_id = preview.get("job_id")
        for frame in preview.get("finished", []):
            if (job_id, frame) in self.thumbs:
                continue
            await send_msg_async(writer, {"type": "FRAME", "job_id": job_id, "frame": frame})
            header, pixels = await asyncio.wait_for(recv_msg_async(reader), NET_TIMEOUT)
            if header["type"] == "FRAME" and len(pixels) == header["width"] * header["height"] * 3:
                self.thumbs[(job_id, frame)] = encode_png(header["width"], header["height"], pixels)
                if len(self.thumbs) > MAX_THUMBS:
                    del self.thumbs[next(iter(self.thumbs))]
        # Liste envoyée à la page : les vignettes disponibles pour le job affiché
        preview["thumbs"] = sorted(f for (j, f) in self.thumbs if j == job_id)

    def _update(self, header: dict[str, Any], pixels: bytes) -> None:
        """Mémorise le dernier état reçu et encode l'aperçu en PNG."""
        header["connected"] = True
        preview = header.get("preview")
        if preview and len(pixels) == preview["width"] * preview["height"] * 3:
            self.png = encode_png(preview["width"], preview["height"], pixels)
        self.status = header

    # --- Côté navigateur -----------------------------------------------------------
    async def handle_http(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Appelée par asyncio pour chaque connexion d'un navigateur."""
        try:
            request = await asyncio.wait_for(reader.readline(), NET_TIMEOUT)
            while await asyncio.wait_for(reader.readline(), NET_TIMEOUT) not in (b"\r\n", b"\n", b""):
                pass  # on saute les en-têtes HTTP jusqu'à la ligne vide
            parts = request.split()
            path = parts[1].decode("ascii", "replace").split("?")[0] if len(parts) >= 2 else ""
            code, kind, body = self._route(path)
            head = (f"HTTP/1.1 {code}\r\nContent-Type: {kind}\r\nContent-Length: {len(body)}\r\n"
                    "Cache-Control: no-store\r\nConnection: close\r\n\r\n")
            writer.write(head.encode("ascii") + body)
            await writer.drain()
        except (asyncio.TimeoutError, OSError, ValueError):
            pass  # navigateur trop lent ou parti : on abandonne cette connexion
        finally:
            writer.close()

    def _route(self, path: str) -> tuple[str, str, bytes]:
        """Choisit la réponse HTTP : (code, type de contenu, corps). Recherche dans des dictionnaires en mémoire, jamais dans des fichiers."""
        if path == "/":
            return "200 OK", "text/html; charset=utf-8", self._page
        if path == "/state":
            return "200 OK", "application/json", json.dumps(self.status).encode("utf-8")
        if path == "/preview.png" and self.png:
            return "200 OK", "image/png", self.png
        parts = path.split("/")  # vignette : /frame/<job>/<numéro>.png
        if len(parts) == 4 and parts[1] == "frame" and parts[3].removesuffix(".png").isdigit():
            png = self.thumbs.get((parts[2], int(parts[3].removesuffix(".png"))))
            if png:
                return "200 OK", "image/png", png
        return "404 Not Found", "text/plain; charset=utf-8", b"introuvable"


async def run(args: argparse.Namespace) -> None:
    """Coroutine principale : démarre le serveur HTTP et l'interrogation du coordinateur."""
    dashboard = Dashboard(args.coord_host, args.coord_port)
    server = await asyncio.start_server(dashboard.handle_http, args.host, args.port)
    print(f"Tableau de bord : http://{args.host}:{args.port}  (Ctrl+C pour arrêter)")
    await asyncio.gather(dashboard.poll_coordinator(), server.serve_forever())


def main() -> None:
    parser = argparse.ArgumentParser(description="Tableau de bord RenderFarm")
    parser.add_argument("--host", default="127.0.0.1", help="adresse d'écoute HTTP")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--coord-host", default=config.COORD_HOST)
    parser.add_argument("--coord-port", type=int, default=config.COORD_TCP_PORT)
    try:
        asyncio.run(run(parser.parse_args()))
    except KeyboardInterrupt:
        print("\nTableau de bord arrêté")


if __name__ == "__main__":
    main()
