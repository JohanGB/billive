"""Claves de los PDF, cifradas con la cuenta de Windows del autor (DPAPI).

Viven en ``%LOCALAPPDATA%/factura-viva/claves.dpapi``, fuera del proyecto: copiar o publicar la
carpeta no las lleva, y otro usuario u otro computador no puede descifrarlas.

    python -m factura_viva.claves guardar propios     # la pide por teclado
    python -m factura_viva.claves borrar propios
    python -m factura_viva.claves listar              # solo nombres, nunca las claves
"""
from __future__ import annotations

import ctypes
import getpass
import json
import os
import sys
from pathlib import Path


class _Blob(ctypes.Structure):
    _fields_ = [("n", ctypes.c_uint32), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(funcion: str, datos: bytes) -> bytes:
    if sys.platform != "win32":
        raise OSError("el almacén de claves usa el cifrado de Windows")
    entrada = _Blob(len(datos), ctypes.cast(ctypes.create_string_buffer(datos, len(datos)), ctypes.POINTER(ctypes.c_char)))
    salida = _Blob()
    sin_ventanas = 1
    if not getattr(ctypes.windll.crypt32, funcion)(ctypes.byref(entrada), None, None, None, None, sin_ventanas,
                                                   ctypes.byref(salida)):
        raise OSError("Windows no pudo cifrar o descifrar las claves guardadas")
    try:
        return ctypes.string_at(salida.p, salida.n)
    finally:
        ctypes.windll.kernel32.LocalFree(salida.p)


def ruta() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "factura-viva" / "claves.dpapi"


def _todas() -> dict[str, str]:
    r = ruta()
    return json.loads(_dpapi("CryptUnprotectData", r.read_bytes())) if r.exists() else {}


def _escribir(claves: dict[str, str]) -> None:
    r = ruta()
    r.parent.mkdir(parents=True, exist_ok=True)
    temporal = r.with_suffix(".tmp")
    temporal.write_bytes(_dpapi("CryptProtectData", json.dumps(claves).encode("utf-8")))
    os.replace(temporal, r)


def obtener(nombre: str) -> str | None:
    try:
        return _todas().get(nombre)
    except (OSError, ValueError):
        return None


def guardar(nombre: str, clave: str) -> None:
    _escribir(_todas() | {nombre: clave})


def main(argv: list[str]) -> int:
    if argv[:1] == ["listar"]:
        print("\n".join(sorted(_todas())) or "No hay claves guardadas.")
    elif len(argv) == 2 and argv[0] == "guardar":
        clave = getpass.getpass(f"Clave para '{argv[1]}': ") if sys.stdin.isatty() else sys.stdin.readline().strip()
        if not clave:
            print("Clave vacía: no se guardó nada.")
            return 1
        guardar(argv[1], clave)
        print(f"Guardada, cifrada, con el nombre '{argv[1]}'.")
    elif len(argv) == 2 and argv[0] == "borrar":
        _escribir({k: v for k, v in _todas().items() if k != argv[1]})
        print(f"'{argv[1]}' ya no está guardada.")
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
