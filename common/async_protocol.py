"""Le même protocole que common/protocol.py, en version asyncio.

Avec asyncio, on ne manipule pas la socket directement : `open_connection`
donne un lecteur (StreamReader) et un écrivain (StreamWriter). Les attentes
réseau se font avec `await`, ce qui rend la main à la boucle d'événements.
"""
from __future__ import annotations

import asyncio
from typing import Any

from common.protocol import (PREFIX_SIZE, ConnectionClosed, decode_header, decode_prefix,
                             encode_msg)


async def send_msg_async(writer: asyncio.StreamWriter, header: dict[str, Any],
                         payload: bytes = b"") -> None:
    """Envoie un message (même format que send_msg)."""
    writer.write(encode_msg(header, payload))
    await writer.drain()


async def recv_msg_async(reader: asyncio.StreamReader) -> tuple[dict[str, Any], bytes]:
    """Reçoit un message complet : (en-tête, données)."""
    try:
        # readexactly fait pour nous la « boucle de réception » de la version socket
        head_len, payload_len = decode_prefix(await reader.readexactly(PREFIX_SIZE))
        header = decode_header(await reader.readexactly(head_len))
        return header, await reader.readexactly(payload_len)
    except asyncio.IncompleteReadError as exc:
        raise ConnectionClosed("connexion fermée par l'autre côté") from exc
