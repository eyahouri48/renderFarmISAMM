"""Découpage d'une image en tuiles : l'unité de travail du système distribué.

Une tuile est un petit rectangle d'une image donnée (frame). Toutes les tuiles
sont indépendantes les unes des autres : elles peuvent donc être calculées
dans n'importe quel ordre, par n'importe quel processus ou machine.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)  # frozen : non modifiable, donc utilisable comme clé de dict
class Tile:
    """Un rectangle d'une image : l'unité de travail envoyée à un worker."""
    frame: int  # numéro de l'image dans l'animation
    x: int      # coin haut-gauche, en pixels
    y: int
    w: int      # largeur et hauteur de la tuile
    h: int

    @property
    def tile_id(self) -> str:
        """Identifiant lisible et unique, ex. 'f3-64-128'."""
        return f"f{self.frame}-{self.x}-{self.y}"

    def to_dict(self) -> dict[str, int]:
        """Version JSON (pour l'envoi par le réseau, sans pickle)."""
        return {"frame": self.frame, "x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @staticmethod
    def from_dict(d: dict[str, int]) -> Tile:
        return Tile(d["frame"], d["x"], d["y"], d["w"], d["h"])


def split_frame(frame: int, width: int, height: int, tile_size: int) -> list[Tile]:
    """Découpe une image width x height en tuiles carrées de côté tile_size.

    Les tuiles du bord droit et du bas sont plus petites si la taille de
    l'image n'est pas un multiple de tile_size.
    """
    tiles = []
    for y in range(0, height, tile_size):
        for x in range(0, width, tile_size):
            w = min(tile_size, width - x)
            h = min(tile_size, height - y)
            tiles.append(Tile(frame, x, y, w, h))
    return tiles
