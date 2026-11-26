"""Objets d'une scène 3D : matériaux, sphères, sol, lumières, caméra.

Toutes les classes sont des dataclasses simples : elles sont donc
sérialisables par pickle, ce qui permettra plus tard de les envoyer
aux processus d'un Pool (même machine uniquement).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from render.vec import Vec3

EPSILON = 1e-4  # évite qu'un rayon retouche la surface d'où il part (« acné » d'ombre)


@dataclass
class Material:
    """Aspect d'une surface (modèle d'éclairage de Phong)."""
    color: Vec3
    diffuse: float = 0.9       # part de lumière diffusée (aspect mat)
    specular: float = 0.3      # intensité du reflet brillant
    shininess: float = 50.0    # plus c'est grand, plus le reflet est petit et net
    reflectivity: float = 0.0  # 0 = pas miroir, 1 = miroir parfait


@dataclass
class Sphere:
    """Sphère définie par son centre, son rayon et son matériau."""
    center: Vec3
    radius: float
    material: Material

    def intersect(self, origin: Vec3, direction: Vec3) -> float | None:
        """Distance t du premier point touché par le rayon, ou None.

        On résout |origin + t*direction - center|² = radius² (équation du 2nd degré).
        `direction` doit être normalisée.
        """
        oc = origin - self.center
        b = oc.dot(direction)
        c = oc.dot(oc) - self.radius * self.radius
        disc = b * b - c
        if disc < 0:
            return None  # le rayon passe à côté
        root = math.sqrt(disc)
        for t in (-b - root, -b + root):  # la plus proche d'abord
            if t > EPSILON:
                return t
        return None

    def normal_at(self, point: Vec3) -> Vec3:
        return (point - self.center).normalized()

    def color_at(self, point: Vec3) -> Vec3:
        return self.material.color


@dataclass
class Plane:
    """Sol infini, avec un motif en damier optionnel."""
    point: Vec3
    normal: Vec3
    material: Material
    checker_color: Vec3 | None = None  # 2e couleur du damier

    def intersect(self, origin: Vec3, direction: Vec3) -> float | None:
        denom = self.normal.dot(direction)
        if abs(denom) < 1e-6:
            return None  # rayon parallèle au sol
        t = (self.point - origin).dot(self.normal) / denom
        return t if t > EPSILON else None

    def normal_at(self, point: Vec3) -> Vec3:
        return self.normal

    def color_at(self, point: Vec3) -> Vec3:
        if self.checker_color is None:
            return self.material.color
        case_paire = (math.floor(point.x) + math.floor(point.z)) % 2 == 0
        return self.material.color if case_paire else self.checker_color


@dataclass
class Light:
    """Source de lumière ponctuelle."""
    position: Vec3
    intensity: float = 1.0


@dataclass
class Camera:
    """Caméra « sténopé » : un rayon part de `position` vers chaque pixel."""
    position: Vec3
    look_at: Vec3
    fov: float = 60.0  # angle de vue horizontal, en degrés
    forward: Vec3 = field(init=False)
    right: Vec3 = field(init=False)
    up: Vec3 = field(init=False)

    def __post_init__(self) -> None:
        # Repère de la caméra, calculé une seule fois
        self.forward = (self.look_at - self.position).normalized()
        self.right = self.forward.cross(Vec3(0, 1, 0)).normalized()
        self.up = self.right.cross(self.forward)

    def ray_direction(self, px: float, py: float, width: int, height: int) -> Vec3:
        """Direction du rayon passant par le point (px, py) de l'image (en pixels)."""
        scale = math.tan(math.radians(self.fov) / 2)
        sx = (2 * px / width - 1) * scale                    # -scale (gauche) .. +scale (droite)
        sy = (1 - 2 * py / height) * scale * height / width  # haut de l'image = y positif
        return (self.forward + self.right * sx + self.up * sy).normalized()


@dataclass
class Scene:
    """Tout ce qu'il faut pour rendre une image : caméra, objets, lumières, réglages."""
    width: int
    height: int
    camera: Camera
    objects: list[Sphere | Plane]
    lights: list[Light]
    background: Vec3 = field(default_factory=lambda: Vec3(0.55, 0.7, 0.9))
    ambient: float = 0.1
    max_depth: int = 2  # nombre maximal de rebonds sur les miroirs
    samples: int = 1    # sur-échantillonnage : samples x samples rayons par pixel
