"""Revisión rápida de las etiquetas propuestas: ``python -m factura_viva.aprendizaje.revisar``.

Abre una página local que muestra los productos por grupos de la misma categoría. Se confirma
un grupo entero de una vez y solo se tocan los que estén mal. Cada grupo se guarda al confirmarlo,
así que se puede cerrar y seguir después. El servidor solo atiende a este computador.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import secrets
import shutil
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

import yaml

from .corpus import normalizar

CAMPOS = ["emisor_nit", "descripcion", "categoria", "origen"]
GRUPO_PROPIO = 4      # un emisor con menos productos comparte pantalla con otros de su categoría


class Etiquetas:
    def __init__(self, raiz: Path):
        cfg = yaml.safe_load((raiz / "config" / "entrenamiento.yaml").read_text(encoding="utf-8"))
        self.ruta = raiz / cfg["etiquetas"]
        with open(self.ruta, newline="", encoding="utf-8-sig") as f:
            self.filas = list(csv.DictReader(f))
        propuesta = self.ruta.with_suffix(".propuesta.csv")
        if not propuesta.exists():                       # la propuesta original no se pierde
            shutil.copy2(self.ruta, propuesta)
        with open(propuesta, newline="", encoding="utf-8-sig") as f:
            self.propuestas = {(r["emisor_nit"], r["descripcion"]): r["categoria"] for r in csv.DictReader(f)}
        cache = raiz / "data" / "entrenamiento" / "pdf_leidos.json"
        leidos = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
        self.emisores = {d["nit"]: d["emisor"] for d in leidos.values() if d.get("nit")}
        puc = yaml.safe_load((raiz / "config" / "puc_categorias.yaml").read_text(encoding="utf-8"))["cuentas"]
        reglas = yaml.safe_load((raiz / "config" / "categorias.yaml").read_text(encoding="utf-8"))["categorias"]
        self.categorias = sorted({c for c in puc.values() if c} | {r["nombre"] for r in reglas}
                                 | {c for c in self.propuestas.values() if c})
        self.candado = Lock()

    def productos(self) -> list[dict]:
        """Un producto por emisor y texto normalizado; lleva los números de sus filas."""
        salida: dict[tuple, dict] = {}
        for i, r in enumerate(self.filas):
            prop = self.propuestas.get((r["emisor_nit"], r["descripcion"]), r["categoria"])
            k = (r["emisor_nit"], normalizar(r["descripcion"]) or r["descripcion"], prop)
            p = salida.setdefault(k, {"filas": [], "texto": r["descripcion"], "propuesta": prop, "categoria": r["categoria"],
                                      "emisor": self.emisores.get(r["emisor_nit"], r["emisor_nit"]), "revisado": True})
            p["filas"].append(i)
            p["revisado"] &= r["origen"] == "autor"
        return list(salida.values())

    def grupos(self) -> list[dict]:
        por: dict[tuple, list] = {}
        for p in self.productos():
            por.setdefault((p["propuesta"], p["emisor"]), []).append(p)
        juntos: dict[tuple, list] = {}
        for (cat, emisor), ps in por.items():
            juntos.setdefault((cat, emisor if len(ps) >= GRUPO_PROPIO else ""), []).extend(ps)
        return [{"propuesta": c, "emisor": e, "productos": sorted(ps, key=lambda p: (p["emisor"], p["texto"].lower()))}
                for (c, e), ps in sorted(juntos.items(), key=lambda x: -len(x[1]))]

    def guardar(self, cambios: list[dict]) -> int:
        """Aplica ``[{filas, categoria}]``; categoría vacía = no usar. Devuelve las filas revisadas."""
        nuevos = [(int(i), str(c["categoria"]).strip()) for c in cambios for i in c["filas"]]
        if any(not 0 <= i < len(self.filas) for i, _ in nuevos):
            raise ValueError("fila inexistente")
        with self.candado:
            for i, categoria in nuevos:
                self.filas[i] |= {"categoria": categoria, "origen": "autor"}
            temporal = self.ruta.with_suffix(".tmp")
            with open(temporal, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.DictWriter(f, CAMPOS, extrasaction="ignore")
                w.writeheader()
                w.writerows(self.filas)
            os.replace(temporal, self.ruta)              # o queda completo o queda como estaba
            return sum(r["origen"] == "autor" for r in self.filas)


def servidor(etiquetas: Etiquetas, puerto: int = 0) -> tuple[ThreadingHTTPServer, str]:
    token = secrets.token_urlsafe(16)
    pagina = (Path(__file__).parent / "revisar.html").read_text(encoding="utf-8")

    class Manejador(BaseHTTPRequestHandler):
        def _responder(self, codigo: int, cuerpo: str, tipo: str = "application/json") -> None:
            datos = cuerpo.encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(datos)

        def _permitido(self) -> bool:
            local = self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
            return local and self.path.partition("?")[2] == token

        def do_GET(self):  # noqa: N802
            if not self._permitido():
                return self._responder(403, "{}")
            if self.path.startswith("/datos?"):
                return self._responder(200, json.dumps({"grupos": etiquetas.grupos(), "categorias": etiquetas.categorias},
                                                       ensure_ascii=False))
            self._responder(200, pagina, "text/html")

        def do_POST(self):  # noqa: N802
            if not self._permitido():
                return self._responder(403, "{}")
            try:
                cambios = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                self._responder(200, json.dumps({"revisadas": etiquetas.guardar(cambios)}))
            except (ValueError, KeyError, TypeError, OSError) as e:
                self._responder(400, json.dumps({"error": f"No se guardó: {e}"}, ensure_ascii=False))

        def log_message(self, *_):
            pass

    s = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    return s, f"http://127.0.0.1:{s.server_port}/?{token}"


def main(argv: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raiz", default=".", help="carpeta del proyecto")
    ap.add_argument("--no-abrir", action="store_true", help="solo mostrar la dirección")
    a = ap.parse_args(argv)
    e = Etiquetas(Path(a.raiz).resolve())
    s, url = servidor(e)
    print(f"Revisión abierta en {url}\nCada grupo se guarda al confirmarlo. Para terminar: Ctrl+C.", flush=True)
    if not a.no_abrir:
        webbrowser.open(url)
    try:
        s.serve_forever()
    except KeyboardInterrupt:
        pass
    print(f"\n{sum(r['origen'] == 'autor' for r in e.filas)} de {len(e.filas)} filas revisadas, en {e.ruta}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
