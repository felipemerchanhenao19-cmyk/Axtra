"""Configuración de Apex Play. Aquí NO hay claves: el oído, el cerebro y la voz los presta Axtra (la tarjeta
madre) por su ranura privada. Los datos de cada restaurante están en restaurantes/*.json."""
import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("APEX_DATOS", BASE / "datos"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_DIR = DATA_DIR / "audio"
AUDIO_DIR.mkdir(exist_ok=True)
RANURA_URL = os.getenv("RANURA_URL", "http://axtra:8090").rstrip("/")
RANURA_CLAVE = os.getenv("RANURA_CLAVE", "")
PRECALENTAR = os.getenv("APEX_PRECALENTAR", "1") == "1"      # grabar de antemano las respuestas más comunes
MODO_DESARROLLO = os.getenv("APEX_MODO", "") == "desarrollo"     # permite http://localhost como origen
COP_POR_USD = float(os.getenv("APEX_COP_POR_USD", "4000"))

# Precios en dólares (revisarlos de vez en cuando). Se calculan a precio de lista, sin restar lo gratis:
# el costo real suele ser menor (p. ej. Google regala 1 millón de caracteres de voz al mes).
PRECIOS_USD = {
    "oido_groq_hora": 0.111,         # Groq whisper-large-v3 (el más preciso), mínimo 10 s por audio
    "cerebro": {                      # por millón de tokens (entrada, salida)
        "groq": (0.075, 0.30),        # gpt-oss-20b
        "gemini": (0.30, 2.50),       # respaldo
    },
    "cerebro_modelo": {               # los modelos de respaldo cuestan distinto (USD por millón de tokens)
        "openai/gpt-oss-120b": (0.15, 0.60), "meta-llama/llama-4-scout-17b-16e-instruct": (0.11, 0.34), "llama-3.3-70b-versatile": (0.59, 0.79),
        "gemini-flash-lite-latest": (0.10, 0.40),
    },
    # Google cobra según el tipo de voz (por millón de caracteres). edge = la voz gratis de Axtra.
    "voz_millon_caracteres": {"Chirp3-HD": 30.0, "Studio": 30.0, "Neural2": 16.0, "Wavenet": 16.0,
                              "Standard": 4.0, "edge": 0.0},
}

TOPES_POR_DEFECTO = {"tope_cop_mes": 80000, "minutos_por_sesion": 15, "turnos_por_sesion": 60,
                     "personas_por_mesa": 8, "turnos_por_mesa": 150}   # varias personas por mesa, con tope de voz por mesa

FRASES_POR_DEFECTO = {
    "saludo": "Estoy a su servicio, espero su pedido; si tiene dudas, lo atenderé.",
    "eleccion": "Muy buena elección.",
    "despedida": "Fue un placer atenderlo, si tiene alguna duda indíqueme.",
    "repetir": "Disculpe, no le escuché bien. ¿Me lo repite, por favor?",
    "vacio": "Aún no ha seleccionado ningún plato. ¿Qué le provoca?",
    "mesero": "Con gusto, enseguida va un mesero a su mesa.",
    "sin_voz": "Hola, el sistema de voz está fallando. Por favor, seleccione lo que quiere pedir.",
}


def restaurantes() -> dict:
    """Lee restaurantes/*.json (uno por restaurante). Se relee en cada llamada: editar el archivo basta.
    Con "base": "<id>" un archivo hereda todo de otro (carta, fotos, voz) y solo cambia lo que trae."""
    crudos = {f.stem: json.loads(f.read_text(encoding="utf-8")) for f in sorted((BASE / "restaurantes").glob("*.json"))}
    out = {}
    for nombre, r in crudos.items():
        base = crudos.get(r.get("base", ""), {})
        r = {**{k: v for k, v in base.items() if k != "id"}, **r, "frases": {**base.get("frases", {}), **r.get("frases", {})}}
        r.setdefault("id", nombre)
        r["topes"] = {**TOPES_POR_DEFECTO, **r.get("topes", {})}
        r["frases"] = {**FRASES_POR_DEFECTO, **r.get("frases", {})}
        r.setdefault("voz", {})
        out[r["id"]] = r
    return out


def restaurante(rid: str):
    return restaurantes().get(rid)



VARIANTE = re.compile(r".+_\d+$")      # «eleccion_2»: otra forma de decir «eleccion»


def _frases_idioma(base: dict, propias: dict, mismo_idioma: bool = False) -> dict:
    """Las frases del idioma. Las variantes (eleccion_2…) que el idioma no tiene traducidas no se heredan del español:
    así nunca suena una frase en español en una mesa que habla inglés."""
    return {**{k: v for k, v in base.items() if mismo_idioma or not VARIANTE.match(k) or k in propias}, **propias}


def localizar(r: dict, idioma: str) -> dict:
    """El restaurante visto en otro idioma: carta, frases y voz traducidas (los id de los platos no cambian)."""
    base = r.get("idioma", "es")
    t = (r.get("idiomas") or {}).get(idioma or base)
    if not t:
        return {**r, "idioma": base, "idioma_base": base, "idioma_nombre": "Español", "nombres_originales": {p["id"]: p["nombre"] for p in r["menu"]}}
    menu = [{**p, **{k: v for k, v in ((t.get("menu") or {}).get(p["id"]) or {}).items()
                      if not (k == "descripcion" and p.get("del_dia_editado"))           # el menú del día escrito hoy en la caja manda
                      and not (k in ("nombre", "descripcion") and p.get("texto_propio"))},   # lo que el restaurante escribió también
             "grupo": (t.get("grupos") or {}).get(p.get("grupo"), p.get("grupo"))} for p in r["menu"]]
    return {**r, "idioma": idioma or base, "idioma_base": base, "idioma_nombre": t.get("nombre", idioma), "menu": menu,
            "nombre": t.get("restaurante", r["nombre"]),
            "frases": _frases_idioma(r["frases"], t.get("frases") or {}, (idioma or base) == base), "voz": {**r["voz"], **(t.get("voz") or {})},
            "nombres_originales": {p["id"]: p["nombre"] for p in r["menu"]}}
