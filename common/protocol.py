"""Protocole applicatif au-dessus de TCP : comment deux machines se parlent.

TCP transporte un FLUX d'octets, sans frontières entre les messages. On ajoute
donc notre propre découpage. Chaque message a cette forme :

    [4 octets : taille H de l'en-tête] [4 octets : taille P des données]
    [H octets : en-tête JSON (UTF-8)]  [P octets : données brutes, ex. pixels]

L'en-tête est un dictionnaire avec au moins la clé "type" (ex. "TASK", "RESULT").

Sécurité : on n'utilise PAS pickle ici. Désérialiser avec pickle un message venu
du réseau peut exécuter du code choisi par l'expéditeur. JSON ne produit que des
données (dict, list, str, nombres) et les tailles annoncées sont plafonnées.
"""
from __future__ import annotations

import json
import socket
import struct
from typing import Any

import config

_PREFIX = struct.Struct(">II")  # deux entiers non signés de 4 octets, gros-boutiste
PREFIX_SIZE = _PREFIX.size      # 8 octets
_RECV_BLOCK = 65536             # taille maximale demandée à chaque recv


class ConnectionClosed(Exception):
    """L'autre côté a fermé la connexion (ou elle a été coupée)."""


class ProtocolError(Exception):
    """Message mal formé ou trop gros : on ne fait pas confiance à l'expéditeur."""


def _send_all(sock: socket.socket, data: bytes) -> None:
    """Envoie tous les octets, en plusieurs fois si nécessaire."""
    view = memoryview(data)  # évite de recopier les octets restants à chaque tour
    total = 0
    while total < len(data):
        sent = sock.send(view[total:])
        if sent == 0:
            raise ConnectionClosed("connexion fermée pendant l'envoi")
        total += sent


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    """Reçoit exactement `size` octets, en plusieurs fois si nécessaire."""
    chunks = bytearray()
    while len(chunks) < size:
        data = sock.recv(min(size - len(chunks), _RECV_BLOCK))
        if data == b"":
            raise ConnectionClosed("connexion fermée par l'autre côté")
        chunks += data
    return bytes(chunks)


def encode_msg(header: dict[str, Any], payload: bytes = b"") -> bytes:
    """Construit les octets d'un message : préfixe, en-tête JSON, données."""
    head = json.dumps(header).encode("utf-8")
    return _PREFIX.pack(len(head), len(payload)) + head + payload


def decode_prefix(prefix: bytes) -> tuple[int, int]:
    """Lit les deux tailles annoncées et refuse les messages trop gros."""
    head_len, payload_len = _PREFIX.unpack(prefix)
    if head_len > config.MAX_HEADER_BYTES or payload_len > config.MAX_PAYLOAD_BYTES:
        raise ProtocolError(f"message trop gros ({head_len} + {payload_len} octets)")
    return head_len, payload_len


def decode_header(raw: bytes) -> dict[str, Any]:
    """Décode l'en-tête JSON et vérifie qu'il a bien un champ "type"."""
    try:
        header = json.loads(raw.decode("utf-8"))
    except ValueError as exc:  # JSON ou UTF-8 invalide
        raise ProtocolError("en-tête illisible") from exc
    if not isinstance(header, dict) or "type" not in header:
        raise ProtocolError("en-tête sans champ 'type'")
    return header


def send_msg(sock: socket.socket, header: dict[str, Any], payload: bytes = b"") -> None:
    """Envoie un message : en-tête JSON + données binaires facultatives."""
    _send_all(sock, encode_msg(header, payload))


def recv_msg(sock: socket.socket) -> tuple[dict[str, Any], bytes]:
    """Reçoit un message complet et renvoie (en-tête, données). Bloquant."""
    head_len, payload_len = decode_prefix(_recv_exact(sock, PREFIX_SIZE))
    header = decode_header(_recv_exact(sock, head_len))
    return header, _recv_exact(sock, payload_len)
