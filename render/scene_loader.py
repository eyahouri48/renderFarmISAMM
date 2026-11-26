"""Chargement d'une scène animée depuis un fichier JSON.

Le fichier décrit la scène une seule fois ; `build_scene(data, frame)` calcule
la position de la caméra et des sphères pour l'image numéro `frame`.
Animations prises en charge :
  - la caméra tourne autour du point visé (orbite complète sur toute l'animation) ;
  - une sphère peut rebondir (« bounce » = hauteur du rebond).
Le JSON (et pas pickle) est aussi ce qui sera envoyé aux workers par le réseau.
"""
from __future__ import annotations

import json
import math
from typing import Any

from render.scene import Camera, Light, Material, Plane, Scene, Sphere
from render.vec import Vec3


def load_json(path: str) -> dict[str, Any]:
    """Lit un fichier de scène JSON."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _material(d: dict[str, Any]) -> Material:
    """Construit un matériau depuis son dictionnaire JSON."""
    return Material(
        color=Vec3.from_list(d["color"]),
        diffuse=d.get("diffuse", 0.9),
        specular=d.get("specular", 0.3),
        shininess=d.get("shininess", 50.0),
        reflectivity=d.get("reflectivity", 0.0),
    )


def _camera(d: dict[str, Any], progress: float) -> Camera:
    """Caméra en orbite : progress va de 0 (début) à 1 (fin de l'animation)."""
    angle = 2 * math.pi * progress + math.radians(d.get("start_angle", 0))
    r = d["orbit_radius"]
    position = Vec3(r * math.sin(angle), d["height"], r * math.cos(angle))
    return Camera(position, Vec3.from_list(d["look_at"]), d.get("fov", 60.0))


def _sphere(d: dict[str, Any], progress: float) -> Sphere:
    """Construit une sphère, déplacée si elle rebondit."""
    center = Vec3.from_list(d["center"])
    bounce = d.get("bounce", 0.0)
    if bounce:
        # |sin| donne un rebond : la sphère touche le sol puis remonte (2 rebonds)
        center = center + Vec3(0, bounce * abs(math.sin(2 * math.pi * progress * 2)), 0)
    return Sphere(center, d["radius"], _material(d["material"]))


def build_scene(data: dict[str, Any], frame: int) -> Scene:
    """Construit la scène telle qu'elle apparaît à l'image numéro `frame`."""
    frames = max(1, data.get("frames", 1))
    progress = frame / frames
    objects: list[Sphere | Plane] = [_sphere(s, progress) for s in data["spheres"]]
    if "plane" in data:
        p = data["plane"]
        checker = Vec3.from_list(p["checker_color"]) if "checker_color" in p else None
        objects.append(Plane(Vec3.from_list(p["point"]), Vec3.from_list(p["normal"]),
                             _material(p["material"]), checker))
    lights = [Light(Vec3.from_list(l["position"]), l.get("intensity", 1.0))
              for l in data["lights"]]
    return Scene(
        width=data["width"], height=data["height"],
        camera=_camera(data["camera"], progress),
        objects=objects, lights=lights,
        background=Vec3.from_list(data.get("background", [0.55, 0.7, 0.9])),
        ambient=data.get("ambient", 0.1),
        max_depth=data.get("max_depth", 2),
        samples=data.get("samples", 1),
    )
