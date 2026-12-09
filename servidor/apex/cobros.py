"""Suscripciones: cobro mensual, prueba gratis, recordatorios y pausa automática por falta de pago.

- Apex Play: 180.000 al mes; precio de lanzamiento 150.000 los primeros 12 meses.
- Apex Domicilios: 120.000 al mes; el primer mes es gratis (30 días de prueba).
- La mensualidad se paga por adelantado el mismo día de cada mes. Si no llega en los 5 días siguientes, el servicio se pausa
  solo; al registrar el pago se reactiva al momento.
- Un restaurante sin suscripción registrada (la demo, los de prueba) no se cobra ni se pausa.
Todo en hora de Colombia.
"""
import calendar
import os
import time
from datetime import date, datetime, timedelta

from . import carta, db

PLANES = {
    "play": {"nombre": "Apex Play", "precio": 180000, "precio_promo": 150000, "promo_meses": 12, "prueba_dias": 0},
    "domicilios": {"nombre": "Apex Domicilios", "precio": 120000, "precio_promo": 0, "promo_meses": 0, "prueba_dias": 30},
}
GRACIA = 5          # días después de la fecha de cobro antes de pausar
AVISO = 5           # días antes de la fecha de cobro en que empieza el recordatorio


def hoy() -> date:
    return carta.ahora().date()


def _fecha(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def sumar_mes(d: date) -> date:
    """Mismo día del mes siguiente (o el último día, si ese mes es más corto: 31 de enero → 28/29 de febrero)."""
    a, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return date(a, m, min(d.day, calendar.monthrange(a, m)[1]))


def plata(v) -> str:
    return "$" + f"{int(v):,}".replace(",", ".")


def fecha_bonita(d: date) -> str:
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
    return f"{d.day} de {meses[d.month - 1]}"


def crear(rid: str, producto: str, activado: date | None = None, whatsapp: str = "", contacto: str = "", notas: str = "",
          precio: int | None = None, precio_promo: int | None = None, promo_meses: int | None = None, prueba_dias: int | None = None):
    """Alta de un restaurante. El primer cobro es al activar (o al terminar la prueba gratis)."""
    plan = PLANES[producto]
    activado = activado or hoy()
    prueba = plan["prueba_dias"] if prueba_dias is None else prueba_dias
    db.guardar_suscripcion(rid, producto=producto, activado=activado.isoformat(),
                           precio=plan["precio"] if precio is None else precio,
                           precio_promo=plan["precio_promo"] if precio_promo is None else precio_promo,
                           promo_meses=plan["promo_meses"] if promo_meses is None else promo_meses,
                           prueba_dias=prueba, proximo_cobro=(activado + timedelta(days=prueba)).isoformat(),
                           meses_pagados=0, cancelar=0, whatsapp=whatsapp, contacto=contacto, notas=notas)
    return estado(rid)


def valor_mes(s: dict, numero: int) -> int:
    """Lo que vale el mes número `numero` (1 = el primero que se paga)."""
    if s.get("precio_promo") and numero <= (s.get("promo_meses") or 0):
        return int(s["precio_promo"])
    return int(s["precio"])


def estado(rid: str, el_dia: date | None = None) -> dict | None:
    s = db.suscripcion(rid)
    if not s:
        return None
    el_dia = el_dia or hoy()
    cobro = _fecha(s["proximo_cobro"])
    dias = (cobro - el_dia).days
    en_prueba = s["meses_pagados"] == 0 and (s["prueba_dias"] or 0) > 0 and dias > 0
    if s["cancelar"] and dias <= 0:
        situacion = "cancelada"
    elif dias < -GRACIA:
        situacion = "pausada"
    elif dias < 0:
        situacion = "vencida"            # en los días de gracia: sigue funcionando
    elif dias <= AVISO:
        situacion = "por_vencer"
    else:
        situacion = "al_dia"
    numero = s["meses_pagados"] + 1
    valor = valor_mes(s, numero)
    return {**s, "estado": situacion, "en_prueba": en_prueba, "dias": dias, "valor": valor, "numero_mes": numero,
            "plan": PLANES.get(s["producto"], {}).get("nombre", s["producto"]),
            "pausa_desde": (cobro + timedelta(days=GRACIA + 1)).isoformat(),
            "activo": situacion not in ("pausada", "cancelada"), "mensaje": mensaje(s, situacion, en_prueba, cobro, valor)}


def activo(rid: str) -> bool:
    """¿El servicio de este restaurante funciona? (sin suscripción registrada = sí)."""
    e = estado(rid)
    return e is None or e["activo"]


def mensaje(s: dict, situacion: str, en_prueba: bool, cobro: date, valor: int) -> str:
    """El aviso que ve el restaurante en su caja."""
    limite = fecha_bonita(cobro + timedelta(days=GRACIA))
    if situacion == "cancelada":
        return "Su suscripción terminó. Si quiere volver, escríbanos y la reactivamos el mismo día."
    if situacion == "pausada":
        return f"Su servicio está pausado: no recibimos la mensualidad de {plata(valor)}. Apenas pague, se reactiva al momento."
    if situacion == "vencida":
        return (f"Su mensualidad de {plata(valor)} venció el {fecha_bonita(cobro)}. Páguela a más tardar el {limite} "
                f"para que el servicio no se pause.")
    if en_prueba:
        dias = (cobro - hoy()).days
        txt = f"Prueba gratis: le quedan {dias} {'día' if dias == 1 else 'días'}. "
        return txt + (f"Su primer cobro será el {fecha_bonita(cobro)}: {plata(valor)} al mes."
                      if situacion == "por_vencer" or dias <= 10 else "Disfrútela: no tiene que pagar nada todavía.")
    if situacion == "por_vencer":
        if cobro == hoy():
            return f"Su mensualidad de {plata(valor)} vence hoy. Tiene hasta el {limite} para pagarla."
        return f"Su mensualidad de {plata(valor)} vence el {fecha_bonita(cobro)}."
    return ""


def pagar(rid: str, valor: int | None = None, metodo: str = "nequi", referencia: str = "") -> dict:
    """Registra el pago del mes pendiente y corre la fecha de cobro un mes. Si estaba pausado, se reactiva."""
    s = db.suscripcion(rid)
    if not s:
        raise ValueError("ese restaurante no tiene suscripción")
    cobro = _fecha(s["proximo_cobro"])
    nuevo = sumar_mes(cobro)
    if nuevo <= hoy():                 # estuvo pausado mucho tiempo: el mes pagado empieza hoy
        cobro, nuevo = hoy(), sumar_mes(hoy())
    numero = s["meses_pagados"] + 1
    valor = valor_mes(s, numero) if valor is None else int(valor)
    db.registrar_pago(rid, valor, metodo, referencia, f"{cobro.isoformat()} a {nuevo.isoformat()}")
    db.guardar_suscripcion(rid, proximo_cobro=nuevo.isoformat(), meses_pagados=numero)
    return estado(rid)


def cancelar(rid: str, si: bool = True) -> dict:
    """Cancelación sin permanencia: el servicio sigue hasta el final del mes ya pagado."""
    db.guardar_suscripcion(rid, cancelar=int(si))
    return estado(rid)


_como_pagar = {"datos": None, "hasta": 0.0}


def como_pagar() -> dict:
    """Instrucciones de pago para los restaurantes. Se configuran en el .env de Axtra (APEX_COBRO_NEQUI, APEX_COBRO_TITULAR,
    APEX_COBRO_ENLACE, APEX_COBRO_WHATSAPP) y se le piden a Axtra por la ranura; se guardan 10 minutos."""
    local = {k: os.getenv(f"APEX_COBRO_{k.upper()}", "") for k in ("nequi", "titular", "enlace", "whatsapp")}
    if any(local.values()):
        return local
    if _como_pagar["datos"] is not None and time.time() < _como_pagar["hasta"]:
        return _como_pagar["datos"]
    try:
        from . import orbe
        datos = {k: str(v or "")[:120] for k, v in orbe._ranura("/cobro").json().items()
                 if k in ("nequi", "titular", "enlace", "whatsapp")}
    except Exception:
        datos = local
    _como_pagar.update(datos=datos, hasta=time.time() + 600)
    return datos


def recordatorio_whatsapp(e: dict) -> str:
    """Texto listo para enviar al restaurante por WhatsApp desde el panel de cobros."""
    p = como_pagar()
    cobro = _fecha(e["proximo_cobro"])
    if e["estado"] == "pausada":
        base = f"Hola, le escribimos de Apex. Su servicio de {e['plan']} está pausado porque no recibimos la mensualidad de {plata(e['valor'])}."
    elif e["estado"] == "vencida":
        base = (f"Hola, le escribimos de Apex. Su mensualidad de {e['plan']} ({plata(e['valor'])}) venció el {fecha_bonita(cobro)}. "
                f"Para que el servicio no se pause, páguela a más tardar el {fecha_bonita(cobro + timedelta(days=GRACIA))}.")
    elif e["en_prueba"]:
        base = (f"Hola, le escribimos de Apex. Su prueba gratis de {e['plan']} termina el {fecha_bonita(cobro)}. "
                f"Desde ahí la mensualidad es de {plata(e['valor'])}. Si quiere seguir, no tiene que hacer nada más que pagar ese día.")
    else:
        cuando = "hoy" if cobro == hoy() else f"el {fecha_bonita(cobro)}"
        base = f"Hola, le escribimos de Apex. Le recordamos que su mensualidad de {e['plan']} ({plata(e['valor'])}) vence {cuando}."
    if p["nequi"]:
        base += f" Puede pagar por Nequi al {p['nequi']}" + (f" ({p['titular']})" if p["titular"] else "") + "."
    if p["enlace"]:
        base += f" O con este enlace: {p['enlace']}"
    return base + " ¡Gracias!"
