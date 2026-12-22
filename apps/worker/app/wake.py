"""Aviso entre la API y el runner por el volumen compartido (/data/.wake), sin consultar la base."""

from pathlib import Path

WAKE_FILE = ".wake"


def wake_runner(data_dir: Path) -> None:
    """La API avisa al runner que hay trabajo nuevo."""
    try:
        (data_dir / WAKE_FILE).touch()
    except OSError:
        pass  # sin volumen: el runner igual revisa la cola en su próxima consulta programada


def take_wake(path: Path) -> bool:
    """True si la API dejó el aviso (y lo consume)."""
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False
