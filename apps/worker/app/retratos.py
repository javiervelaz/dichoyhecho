"""Validación de retratos oficiales que sube el panel (sin dependencias: se prueba sin .env)."""

import re

RETRATO = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*\.png$")
MAX_RETRATO = 5 * 1024 * 1024


def valid_name(name: str) -> bool:
    """apellido-nombre.png en minúsculas, sin tildes ni rutas (evita escribir fuera de /data/media/retratos)."""
    return bool(RETRATO.fullmatch(name))


def image_kind(data: bytes) -> str | None:
    """PNG, JPEG o WebP por su firma (el navegador del render detecta el formato por contenido)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None
