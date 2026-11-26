"""Écriture d'images PNG avec la bibliothèque standard uniquement (zlib + struct).

Format PNG simplifié : signature, bloc IHDR (dimensions), bloc IDAT (pixels
compressés), bloc IEND. Chaque ligne de pixels est précédée d'un octet 0
(« pas de filtre »).
"""
from __future__ import annotations

import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind: bytes, data: bytes) -> bytes:
    """Un bloc PNG : longueur + type + données + CRC (contrôle d'intégrité)."""
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def encode_png(width: int, height: int, rgb: bytes) -> bytes:
    """Encode des pixels RGB (3 octets par pixel) en fichier PNG en mémoire."""
    if len(rgb) != width * height * 3:
        raise ValueError("taille des pixels incohérente avec width x height")
    row_len = width * 3
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # octet de filtre « aucun »
        raw += rgb[y * row_len:(y + 1) * row_len]
    # 8 bits par canal, type couleur 2 = RGB, compression/filtre/entrelacement = 0
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", header)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + _chunk(b"IEND", b""))


def write_png(path: str, width: int, height: int, rgb: bytes) -> None:
    """Écrit des pixels RGB dans un fichier PNG."""
    with open(path, "wb") as f:
        f.write(encode_png(width, height, rgb))
