"""Categorizador: TF-IDF de caracteres de la descripción + palabras del emisor.

``Categorizador`` es lo que se guarda y lo que usa el proceso. Si la evaluación lo aprobó,
decide cuando su confianza supera el umbral; si no, solo deja sugerencias por revisar.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .corpus import Ejemplo, es_empresa, normalizar

Entrada = tuple[str, str]      # (descripción normalizada, emisor normalizado o "")


def entrada(descripcion: str, emisor_nombre: str, emisor_nit: str) -> Entrada:
    return normalizar(descripcion), normalizar(emisor_nombre) if es_empresa(emisor_nit) else ""


def entradas(ejemplos: list[Ejemplo]) -> list[Entrada]:
    return [entrada(e.descripcion, e.emisor_nombre, e.emisor_nit) for e in ejemplos]


def _descripcion(xs):
    return [x[0] for x in xs]


def _emisor(xs):
    return [x[1] for x in xs]


def _rasgos():
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import FeatureUnion, make_pipeline
    from sklearn.preprocessing import FunctionTransformer

    return FeatureUnion([
        ("caracteres", make_pipeline(FunctionTransformer(_descripcion),
                                     TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True))),
        ("emisor", make_pipeline(FunctionTransformer(_emisor), TfidfVectorizer(analyzer="word", sublinear_tf=True))),
    ])


def candidatos(semilla: int) -> dict:
    """Modelos que compiten. LightGBM solo se despliega si le gana a la regresión logística."""
    from lightgbm import LGBMClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline

    return {
        "logistica": make_pipeline(_rasgos(), LogisticRegression(C=10, class_weight="balanced", max_iter=2000)),
        "lightgbm": make_pipeline(_rasgos(), LGBMClassifier(
            n_estimators=150, learning_rate=0.08, num_leaves=15, min_child_samples=3, class_weight="balanced",
            random_state=semilla, n_jobs=2, deterministic=True, force_row_wise=True, verbose=-1)),
    }


@dataclass
class Categorizador:
    tuberia: object
    umbral: float
    version: str
    orden: str = "reglas_primero"
    aprobado: bool = False     # sin aprobar solo sugiere: no decide ninguna cifra

    def sugerir(self, descripcion: str, emisor_nombre: str, emisor_nit: str) -> tuple[str, float] | None:
        """La categoría más probable y su confianza, sin importar el umbral."""
        x = entrada(descripcion, emisor_nombre, emisor_nit)
        if not x[0]:
            return None
        p = self.tuberia.predict_proba([x])[0]
        k = int(p.argmax())
        return str(self.tuberia.classes_[k]), float(p[k])

    def predecir(self, descripcion: str, emisor_nombre: str, emisor_nit: str) -> tuple[str, float] | None:
        s = self.sugerir(descripcion, emisor_nombre, emisor_nit)
        return s if s and s[1] >= self.umbral else None


def guardar(modelo: Categorizador, carpeta: Path, ficha: dict) -> None:
    import joblib

    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / "categorizador.joblib"
    joblib.dump(modelo, ruta)
    ficha = ficha | {"sha256": hashlib.sha256(ruta.read_bytes()).hexdigest()}
    (carpeta / "categorizador.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8")


def cargar(carpeta: Path) -> tuple[Categorizador | None, str]:
    """Devuelve (modelo, estado). Sin modelo, el proceso sigue igual solo con reglas."""
    ruta, ficha = carpeta / "categorizador.joblib", carpeta / "categorizador.json"
    if not ruta.exists() or not ficha.exists():
        return None, "no hay modelo entrenado"
    datos = json.loads(ficha.read_text(encoding="utf-8"))
    if hashlib.sha256(ruta.read_bytes()).hexdigest() != datos.get("sha256"):   # antes de deserializar
        return None, "el archivo del modelo no coincide con su huella"
    try:
        import joblib
        import sklearn
    except ImportError:
        return None, 'faltan dependencias: pip install -e ".[ml]"'
    if sklearn.__version__ != datos.get("sklearn"):
        return None, f"entrenado con scikit-learn {datos.get('sklearn')}: vuelva a entrenar"
    m = joblib.load(ruta)
    return m, ("aprobado: decide sobre las reglas" if m.aprobado else
               "no superó la línea base: solo sugiere, no cambia cifras")
