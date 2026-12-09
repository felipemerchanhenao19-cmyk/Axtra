"""Carta viva: lo que de verdad se puede pedir en este momento.

- Horarios por sección (restaurante["horarios"]: {"Desayunos": "06:00-11:30"}) o por plato (plato["horario"]).
- Promociones por hora (restaurante["promos"]: [{"nombre", "horario", "precios": {plato: precio}}]): el precio baja solo.
- Agotados: la caja marca «se acabó» con un toque; vale por el día (a las 4 a. m. vuelve todo).
- Menú del día: los platos con "del_dia": true cambian descripción y precio desde la caja.
Todo en hora de Colombia. El orbe recibe la carta ya aplicada: sabe qué hay, qué no y qué está en promoción.
"""
import time
from datetime import datetime, timedelta, timezone

from . import db

COLOMBIA = timezone(timedelta(hours=-5))


def ahora() -> datetime:
    return datetime.now(COLOMBIA)


def _minutos(hhmm: str) -> int:
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def franjas(texto: str) -> list:
    """«06:00-11:30, 17:00-19:00» → [(360, 690), (1020, 1140)]. Una franja que pasa la medianoche también vale."""
    out = []
    for parte in (texto or "").split(","):
        if "-" in parte:
            a, b = parte.split("-", 1)
            try:
                out.append((_minutos(a), _minutos(b)))
            except ValueError:
                continue
    return out


def en_horario(texto: str, momento: datetime) -> bool:
    m = momento.hour * 60 + momento.minute
    for a, b in franjas(texto):
        if (a <= m <= b) if a <= b else (m >= a or m <= b):
            return True
    return False


def hora_bonita(texto: str) -> str:
    """«06:00-11:30» → «de 6:00 a. m. a 11:30 a. m.»"""
    def h(x):
        hh, mm = divmod(x, 60)
        return f"{hh % 12 or 12}:{mm:02d} {'a. m.' if hh < 12 else 'p. m.'}"
    return " y ".join(f"de {h(a)} a {h(b)}" for a, b in franjas(texto))


def _inicio_jornada(momento: datetime) -> float:
    """El día del restaurante empieza a las 4 a. m.: lo agotado ayer vuelve a estar disponible."""
    corte = momento.replace(hour=4, minute=0, second=0, microsecond=0)
    if momento < corte:
        corte -= timedelta(days=1)
    return corte.timestamp()


def _con_platos_nuevos(r: dict) -> list:
    """Los platos que el restaurante agregó desde la caja van al final de su sección."""
    base = [dict(p) for p in r["menu"]]
    for n in db.platos_nuevos(r["id"]):
        nuevo = {"id": n["id"], "grupo": n["grupo"], "nombre": n["nombre"], "descripcion": n["descripcion"], "precio": n["precio"],
                 "propio": True}
        ultimo = max((i for i, p in enumerate(base) if p.get("grupo", "") == n["grupo"]), default=len(base) - 1)
        base.insert(ultimo + 1, nuevo)
    return base


def aplicar(r: dict, momento: datetime | None = None, incluir_ocultos: bool = False) -> dict:
    """El restaurante con la carta de este momento: disponible o no (y por qué), promociones, menú del día y los cambios que el
    restaurante hizo desde la caja (precios, textos, fotos, platos nuevos u ocultos)."""
    if not r or not r.get("menu"):
        return r
    momento = momento or ahora()
    horarios = r.get("horarios") or {}
    estado = db.carta_estado(r["id"])
    jornada = _inicio_jornada(momento)
    promos = [p for p in (r.get("promos") or []) if en_horario(p.get("horario", ""), momento)]
    precios_promo = {pid: (precio, p.get("nombre", "")) for p in promos for pid, precio in (p.get("precios") or {}).items()}
    menu = []
    for p in _con_platos_nuevos(r):
        e = estado.get(p["id"]) or {}
        if e.get("oculto"):
            if not incluir_ocultos:
                continue
            p["oculto"] = True
        p["seccion"] = p.get("grupo", "")          # la sección en el idioma original (para el dibujo del plato)
        if p.get("del_dia"):
            if e.get("descripcion") and (e.get("actualizado") or 0) >= jornada - 86400 * 6:
                p["descripcion"], p["del_dia_editado"] = e["descripcion"], True
                if e.get("precio"):
                    p["precio"] = e["precio"]
        else:                                        # cambios permanentes hechos por el restaurante
            if e.get("nombre"):
                p["nombre"], p["texto_propio"] = e["nombre"], True
            if e.get("descripcion"):
                p["descripcion"], p["texto_propio"] = e["descripcion"], True
            if e.get("precio"):
                p["precio"] = e["precio"]
                p.pop("antes", None); p.pop("oferta", None)
        if p.get("propio"):
            p["texto_propio"] = True
        if e.get("foto"):
            p["foto"], p["foto_completa"] = f"/v1/foto/{r['id']}/{e['foto']}", False
        horario = p.get("horario") or horarios.get(p.get("grupo", ""), "")
        p["horario"], p["horario_texto"] = horario, (hora_bonita(horario) if horario else "")
        if (e.get("agotado") or 0) >= jornada:
            p["disponible"], p["no_disponible"] = False, "agotado"
        elif horario and not en_horario(horario, momento):
            p["disponible"], p["no_disponible"] = False, "horario"
        else:
            p["disponible"], p["no_disponible"] = True, ""
        if p["id"] in precios_promo and p["disponible"]:
            nuevo, nombre = precios_promo[p["id"]]
            p["antes"], p["precio"], p["oferta"], p["promo"] = p.get("antes") or p["precio"], nuevo, True, nombre
        menu.append(p)
    return {**r, "menu": menu, "hora_local": momento.strftime("%H:%M"), "promos_activas": [p.get("nombre", "") for p in promos]}


def marcar(rid: str, pid: str, agotado: bool | None = None, descripcion: str | None = None, precio: float | None = None,
           nombre: str | None = None, oculto: bool | None = None, foto: str | None = None):
    db.guardar_carta_estado(rid, pid, agotado, descripcion, precio, ahora().timestamp(), nombre=nombre, oculto=oculto, foto=foto)
