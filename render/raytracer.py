"""Lancer de rayons (ray tracing) : calcule la couleur vue par un rayon.

Pour chaque rayon :
  1. on cherche l'objet le plus proche touché ;
  2. on calcule son éclairage (ambiant + diffus + spéculaire), en vérifiant
     pour chaque lumière si le point est dans l'ombre ;
  3. si l'objet est un miroir, on relance un rayon réfléchi (récursion).
C'est un calcul 100 % CPU, donc idéal pour illustrer le multiprocessing.
"""
from __future__ import annotations

from render.scene import EPSILON, Plane, Scene, Sphere
from render.vec import Vec3

Hit = tuple[float, Sphere | Plane]  # (distance, objet touché)


def closest_hit(scene: Scene, origin: Vec3, direction: Vec3) -> Hit | None:
    """Objet le plus proche touché par le rayon, ou None."""
    best: Hit | None = None
    for obj in scene.objects:
        t = obj.intersect(origin, direction)
        if t is not None and (best is None or t < best[0]):
            best = (t, obj)
    return best


def in_shadow(scene: Scene, point: Vec3, light_pos: Vec3) -> bool:
    """Vrai si un objet se trouve entre le point et la lumière."""
    to_light = light_pos - point
    distance = to_light.length()
    direction = to_light.normalized()
    for obj in scene.objects:
        t = obj.intersect(point, direction)
        if t is not None and t < distance:
            return True
    return False


def shade(scene: Scene, hit: Hit, origin: Vec3, direction: Vec3, depth: int) -> Vec3:
    """Couleur du point touché (modèle de Phong + reflet miroir)."""
    t, obj = hit
    point = origin + direction * t
    normal = obj.normal_at(point)
    base = obj.color_at(point)
    mat = obj.material
    # Point légèrement décollé de la surface pour les rayons secondaires
    start = point + normal * EPSILON

    color = base * scene.ambient
    for light in scene.lights:
        if in_shadow(scene, start, light.position):
            continue
        to_light = (light.position - point).normalized()
        diffuse = max(0.0, normal.dot(to_light))
        color = color + base * (mat.diffuse * diffuse * light.intensity)
        # Reflet brillant : la lumière réfléchie arrive-t-elle vers l'œil ?
        reflected = normal * (2 * normal.dot(to_light)) - to_light
        spec = max(0.0, reflected.dot(direction * -1)) ** mat.shininess
        color = color + Vec3(1, 1, 1) * (mat.specular * spec * light.intensity)

    if mat.reflectivity > 0 and depth < scene.max_depth:
        mirror_dir = (direction - normal * (2 * direction.dot(normal))).normalized()
        mirror_color = trace(scene, start, mirror_dir, depth + 1)
        color = color * (1 - mat.reflectivity) + mirror_color * mat.reflectivity
    return color


def trace(scene: Scene, origin: Vec3, direction: Vec3, depth: int = 0) -> Vec3:
    """Couleur vue le long d'un rayon (fond du ciel si rien n'est touché)."""
    hit = closest_hit(scene, origin, direction)
    if hit is None:
        return scene.background
    return shade(scene, hit, origin, direction, depth)
