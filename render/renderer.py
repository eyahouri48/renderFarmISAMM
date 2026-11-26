"""Rendu d'une tuile ou d'une image complète (version séquentielle).

`render_tile` est LA fonction que les processus et les workers exécuteront
en parallèle plus tard. Elle est pure : même scène + même tuile donnent
toujours exactement les mêmes octets (pas d'aléatoire), ce qui permet de
vérifier que le rendu distribué est identique au rendu séquentiel.
"""
from __future__ import annotations

from render.raytracer import trace
from render.scene import Scene
from render.tiles import Tile, split_frame
from render.vec import Vec3


def to_byte(value: float) -> int:
    """Convertit une composante de couleur [0, 1] en octet [0, 255]."""
    return int(min(1.0, max(0.0, value)) * 255 + 0.5)


def render_pixel(scene: Scene, px: int, py: int) -> Vec3:
    """Couleur d'un pixel, moyenne de samples x samples rayons (anti-crénelage)."""
    n = scene.samples
    total = Vec3()
    cam = scene.camera
    for i in range(n):
        for j in range(n):
            # Sous-pixels répartis régulièrement (déterministe, pas de hasard)
            sx = px + (i + 0.5) / n
            sy = py + (j + 0.5) / n
            direction = cam.ray_direction(sx, sy, scene.width, scene.height)
            total = total + trace(scene, cam.position, direction)
    return total * (1 / (n * n))


def render_tile(scene: Scene, tile: Tile) -> bytes:
    """Calcule les pixels d'une tuile : octets RGB, ligne par ligne, de haut en bas."""
    out = bytearray()
    for py in range(tile.y, tile.y + tile.h):
        for px in range(tile.x, tile.x + tile.w):
            c = render_pixel(scene, px, py)
            out += bytes((to_byte(c.x), to_byte(c.y), to_byte(c.z)))
    return bytes(out)


def paste_tile(image: bytearray, width: int, tile: Tile, pixels: bytes) -> None:
    """Copie les pixels d'une tuile à leur place dans l'image complète."""
    row_len = tile.w * 3
    for row in range(tile.h):
        start = ((tile.y + row) * width + tile.x) * 3
        image[start:start + row_len] = pixels[row * row_len:(row + 1) * row_len]


def render_frame(scene: Scene, frame: int, tile_size: int = 32) -> bytearray:
    """Rendu séquentiel d'une image complète : tuile après tuile (référence)."""
    image = bytearray(scene.width * scene.height * 3)
    for tile in split_frame(frame, scene.width, scene.height, tile_size):
        paste_tile(image, scene.width, tile, render_tile(scene, tile))
    return image
