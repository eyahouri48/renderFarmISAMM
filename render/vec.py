"""Vecteurs 3D minimalistes pour le ray tracer.

Un même type Vec3 sert pour les positions, les directions et les couleurs RGB
(composantes entre 0 et 1). Aucune dépendance externe : tout est en Python pur,
donc le calcul se fait uniquement sur le CPU.
"""
from __future__ import annotations

import math


class Vec3:
    """Vecteur 3D immuable (on crée un nouveau vecteur à chaque opération)."""

    __slots__ = ("x", "y", "z")  # économise la mémoire : des millions de Vec3 sont créés

    def __init__(self, x: float = 0.0, y: float = 0.0, z: float = 0.0) -> None:
        self.x = x
        self.y = y
        self.z = z

    # --- Opérations arithmétiques -------------------------------------------
    def __add__(self, o: Vec3) -> Vec3:
        return Vec3(self.x + o.x, self.y + o.y, self.z + o.z)

    def __sub__(self, o: Vec3) -> Vec3:
        return Vec3(self.x - o.x, self.y - o.y, self.z - o.z)

    def __mul__(self, k: float) -> Vec3:
        """Multiplication par un nombre (scalaire)."""
        return Vec3(self.x * k, self.y * k, self.z * k)

    __rmul__ = __mul__  # permet d'écrire 2 * v comme v * 2

    def mul(self, o: Vec3) -> Vec3:
        """Produit composante par composante (utile pour mélanger deux couleurs)."""
        return Vec3(self.x * o.x, self.y * o.y, self.z * o.z)

    # --- Géométrie ------------------------------------------------------------
    def dot(self, o: Vec3) -> float:
        """Produit scalaire : mesure si deux directions sont alignées."""
        return self.x * o.x + self.y * o.y + self.z * o.z

    def cross(self, o: Vec3) -> Vec3:
        """Produit vectoriel : donne une direction perpendiculaire aux deux autres."""
        return Vec3(
            self.y * o.z - self.z * o.y,
            self.z * o.x - self.x * o.z,
            self.x * o.y - self.y * o.x,
        )

    def length(self) -> float:
        return math.sqrt(self.dot(self))

    def normalized(self) -> Vec3:
        """Même direction, longueur 1."""
        n = self.length()
        return Vec3(self.x / n, self.y / n, self.z / n) if n > 0 else Vec3()

    # --- Utilitaires ------------------------------------------------------------
    def to_tuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)

    @staticmethod
    def from_list(values: list[float]) -> Vec3:
        """Construit un Vec3 depuis une liste JSON [x, y, z]."""
        return Vec3(float(values[0]), float(values[1]), float(values[2]))

    def __repr__(self) -> str:
        return f"Vec3({self.x:.3f}, {self.y:.3f}, {self.z:.3f})"
