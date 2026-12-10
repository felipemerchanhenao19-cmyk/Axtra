"""Puerta pública de los orbes de negocios (api.axtra.chat). Contenedor aparte, sin Cloudflare Access y SIN
claves: el oído, el cerebro, la voz y los PIN los tiene Axtra (la tarjeta madre) y los presta por su ranura.

Para probar en tu PC:  APEX_MODO=desarrollo uvicorn servidor.apex.app:app --port 8081
"""
import asyncio
import base64
import mimetypes
import os
import hashlib
import logging
import hmac
import json
import re
import secrets
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import carta, cobros, config, db, orbe, sitio as guion_sitio
from urllib.parse import quote as _quote

WEB = config.BASE / "web"
log = logging.getLogger("uvicorn.error")


# ---------------- Vigilante: cierra conversaciones largas, quietas o de mesas cerradas ----------------
def revisar_sesiones():
    ahora = time.time()
    for s in db.sesiones_abiertas():
        r = config.restaurante(s["restaurante"])
        max_seg = (r["topes"]["minutos_por_sesion"] if r else 15) * 60
        motivo = None
        if ahora - (s["actividad"] or s["creada"]) > (1800 if r and r.get("domicilio") else 300):   # llenar la dirección toma tiempo
            motivo = "sin actividad"
        elif ahora - s["creada"] > max_seg:
            motivo = "tope de minutos por sesión"
        elif not (orbe.mesa_abierta(r, s["mesa"]) if r else db.mesa_abierta(s["restaurante"], s["mesa"])):
            motivo = "mesa cerrada"
        if motivo:
            db.terminar_sesion(s["id"], motivo)


def _vigilante():
    while True:
        try:
            revisar_sesiones()
            for r in config.restaurantes().values():
                if r.get("ejemplo"):                   # las demostraciones se limpian solas cada 30 minutos
                    db.borrar_demo(r["id"], 30 * 60)
        except Exception:
            pass
        time.sleep(15)


@asynccontextmanager
async def _vida(app):
    threading.Thread(target=_vigilante, daemon=True).start()
    # Cada turno de voz espera a la ranura (oír, pensar, hablar) en un hilo. Por defecto Python da cpu+4 hilos: en el
    # servidor (1-2 CPU) eran 5-6, así que la 7.ª persona hablando a la vez ya hacía fila. Esperar no gasta CPU: más hilos.
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(int(os.getenv("APEX_HILOS", "64")), thread_name_prefix="turno"))
    yield


app = FastAPI(title="Apex Play", docs_url=None, redoc_url=None, openapi_url=None, lifespan=_vida)


# ---------------- Orígenes permitidos (CORS) ----------------
def origenes(r: dict) -> set:
    o = {d.rstrip("/").lower() for d in r.get("dominios", [])}
    if config.MODO_DESARROLLO:
        o |= {"http://localhost:8081", "http://127.0.0.1:8081"}
    return o


def todos_los_origenes() -> set:
    out = set()
    for r in config.restaurantes().values():
        out |= origenes(r)
    return out


@app.middleware("http")
async def cors(request: Request, call_next):
    origen = (request.headers.get("origin") or "").rstrip("/").lower()
    permitido = origen and origen in todos_los_origenes()
    if request.method == "OPTIONS" and request.url.path.startswith("/v1/"):
        resp = Response(status_code=204 if permitido else 403)
    else:
        resp = await call_next(request)
    if permitido:
        resp.headers["Access-Control-Allow-Origin"] = origen
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Apex-Sesion, X-Apex-Secreto, X-Apex-Interrumpio"
        resp.headers["Access-Control-Max-Age"] = "600"
    resp.headers["Vary"] = "Origin"
    if not request.url.path.startswith("/v1/"):
        # Páginas y scripts: el celular siempre pregunta si hay versión nueva (si no cambió, no la vuelve a bajar)
        resp.headers["Cache-Control"] = "no-cache"
    return resp


def exigir_origen(request: Request, r: dict):
    origen = (request.headers.get("origin") or "").rstrip("/").lower()
    if origen not in origenes(r):
        raise HTTPException(403, "origen no permitido para este restaurante")


# ---------------- Límite de peticiones ----------------
_cubos = defaultdict(deque)
_cubos_lock = threading.Lock()


def ip(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")


def limitar(clave: str, maximo: int, ventana: float):
    ahora = time.time()
    with _cubos_lock:
        q = _cubos[clave]
        while q and ahora - q[0] > ventana:
            q.popleft()
        if len(q) >= maximo:
            raise HTTPException(429, "demasiadas peticiones, espere un momento")
        q.append(ahora)


# ---------------- Público: menú y sesión del orbe ----------------
def _restaurante(rid: str) -> dict:
    r = config.restaurante(rid)
    if not r:
        raise HTTPException(404, "restaurante no existe")
    return carta.aplicar(r)          # la carta de este momento: horarios, agotados, promociones y menú del día


@app.get("/salud")
def salud():
    return {"ok": True}


def _idiomas(r: dict) -> list:
    return [{"codigo": k, "nombre": v.get("nombre", k)} for k, v in (r.get("idiomas") or {}).items()]


@app.get("/v1/menu/{rid}")
def menu(rid: str, request: Request, idioma: str = ""):
    limitar(f"menu:{ip(request)}", 60, 60)
    r = config.localizar(_restaurante(rid), idioma[:5])
    return {"id": r["id"], "nombre": r["nombre"], "moneda": r.get("moneda", "COP"), "idioma": r["idioma"], "idiomas": _idiomas(r),
            "ejemplo": bool(r.get("ejemplo")), "domicilio": _domicilio_publico(r), "google_resenas": enlace_google(r),
            "caja_demo": bool(r.get("caja_abierta") and r.get("ejemplo") and not r.get("domicilio")),
            "creditos_fotos": "/creditos-fotos" if r.get("creditos_fotos") else None,
            "pausado": not cobros.activo(rid),          # sin pago: la carta muestra «servicio pausado» y no toma pedidos
            "menu": [{k: p.get(k) for k in ("id", "nombre", "precio", "descripcion", "alergenos", "foto",
                                              "grupo", "antes", "oferta", "foto_completa", "disponible", "no_disponible",
                                              "horario", "horario_texto", "promo", "picante", "seccion", "del_dia")}
                     for p in r["menu"]]}


GOOGLE_RESENAS = re.compile(r"^https://(g\.page|search\.google\.com|www\.google\.com|maps\.app\.goo\.gl)/[\w\-./?=&%]+$")


def enlace_google(r: dict) -> str:
    """El enlace para escribir una reseña del restaurante en Google (sale de su perfil de empresa: «Pedir reseñas»).
    También sirve el place_id: se arma el enlace oficial."""
    if r.get("google_place_id"):
        return "https://search.google.com/local/writereview?placeid=" + re.sub(r"[^\w\-]", "", r["google_place_id"])
    url = str(r.get("google_resenas") or "")
    return url if GOOGLE_RESENAS.match(url) else ""


def _domicilio_publico(r: dict):
    d = r.get("domicilio")
    if not d:
        return None
    return {k: d.get(k) for k in ("horario", "tiempo", "minimo", "direccion", "whatsapp", "nequi", "zonas", "pagos")}


class PedidoSesion(BaseModel):
    restaurante: str = Field(max_length=60)
    mesa: str = Field(max_length=20)
    anterior: dict | None = None          # {sesion, secreto} para retomar desde el mismo teléfono
    idioma: str = Field("", max_length=5)


def _url_frase(r: dict, k: str) -> str:
    """La dirección cambia si cambia la voz o el texto: así el celular nunca usa un audio viejo de su caché."""
    huella = hashlib.sha1(json.dumps([r.get("voz"), r["frases"].get(k)], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:8]
    extra = f"&idioma={r['idioma']}" if r.get("idioma") and r["idioma"] != r.get("idioma_base", "es") else ""
    return f"/v1/frase/{r['id']}/{k}?v={huella}{extra}"


def _frases(r: dict) -> dict:
    return {k: _url_frase(r, k) for k in r["frases"]}


@app.post("/v1/sesion")
def crear_sesion(p: PedidoSesion, request: Request):
    r = _restaurante(p.restaurante)
    exigir_origen(request, r)
    limitar(f"sesion:{ip(request)}", 6, 60)
    if not cobros.activo(r["id"]):
        raise HTTPException(423, "Este servicio está pausado por el momento. Pida ayuda al personal del restaurante.")
    idioma = p.idioma if p.idioma in (r.get("idiomas") or {}) else ""
    r = config.localizar(r, idioma)
    orbe.precalentar(r)                                  # las respuestas más comunes quedan grabadas: suenan al instante
    if r.get("ejemplo") or r.get("domicilio"):
        # Ejemplo o domicilios: sin mesas, cada persona que abre el link tiene su propia conversación.
        # En el demo, si el link trae una mesa que existe, el pedido llega a esa mesa en la caja (para mostrarla funcionando).
        sid = uuid.uuid4().hex
        mesa = "domicilio" if r.get("domicilio") else (p.mesa if p.mesa in r.get("mesas", []) else "ejemplo")
        persona = db.siguiente_persona(r["id"], mesa) if mesa not in ("domicilio", "ejemplo") else 1
        secreto = db.nueva_sesion(sid, r["id"], mesa, idioma, persona)
        return {"sesion": sid, "secreto": secreto, "frases": _frases(r), "saludo": r["frases"]["saludo"], "ejemplo": True,
                "sin_voz": db.gasto_mes(r["id"]) >= r["topes"]["tope_cop_mes"], **({"persona": persona} if persona > 1 or mesa != "ejemplo" else {})}
    limitar(f"sesion-mesa:{r['id']}:{p.mesa}", 12, 60)
    if p.mesa not in r.get("mesas", []):
        raise HTTPException(404, "mesa no existe")
    if not orbe.mesa_abierta(r, p.mesa):
        raise HTTPException(403, "mesa cerrada: pida al mesero que la abra")
    # Cada persona de la mesa pide desde su celular: su propia conversación, y todo llega al pedido de la mesa.
    previa = db.sesion(str((p.anterior or {}).get("sesion", ""))[:64]) if p.anterior else None
    propia = previa is not None and previa["restaurante"] == r["id"] and previa["mesa"] == p.mesa and \
        previa["creada"] >= db.mesa_abierta_desde(r["id"], p.mesa) and \
        hmac.compare_digest(str(p.anterior.get("secreto", "")), previa["secreto"])
    sin_voz = db.gasto_mes(r["id"]) >= r["topes"]["tope_cop_mes"]
    if propia and previa["fin"] is None:                 # el mismo celular vuelve: sigue su conversación y su carrito
        if idioma:
            db.cambiar_idioma(previa["id"], idioma)
        return {"sesion": previa["id"], "secreto": previa["secreto"], "frases": _frases(r), "saludo": r["frases"]["saludo"],
                "sin_voz": sin_voz, "persona": previa["persona"] or 1, "retomada": True}
    if len(db.sesiones_mesa(r["id"], p.mesa)) >= r["topes"]["personas_por_mesa"]:
        raise HTTPException(409, "esta mesa ya tiene el máximo de personas conectadas")
    persona = (previa["persona"] or 1) if propia else db.siguiente_persona(r["id"], p.mesa)   # quien vuelve conserva su número
    sid = uuid.uuid4().hex
    secreto = db.nueva_sesion(sid, r["id"], p.mesa, idioma, persona)
    return {"sesion": sid, "secreto": secreto, "frases": _frases(r), "saludo": r["frases"]["saludo"],
            "sin_voz": sin_voz, "persona": persona}


class Credencial(BaseModel):
    sesion: str = Field(max_length=64)
    secreto: str = Field(max_length=64)


def _sesion(sid: str, secreto: str, request: Request, abierta: bool = True):
    s = db.sesion(sid or "")
    if not s or not hmac.compare_digest(str(secreto or ""), s["secreto"]):
        raise HTTPException(401, "sesión inválida")
    r = _restaurante(s["restaurante"])
    exigir_origen(request, r)
    if abierta and s["fin"]:
        raise HTTPException(410, f"la conversación terminó ({s['motivo_fin']})")
    return s, config.localizar(r, s["idioma"] if "idioma" in s.keys() else "")


def _respuesta(r: dict, s, texto: str = "", frase: str = "", respaldo: str = "", **extra) -> dict:
    """Lo que el orbe dirá: una frase grabada (gratis, por URL) o un audio nuevo (en base64)."""
    out = {"frase": None, "audio": None, "texto": r["frases"].get(frase, "") if frase else texto, **extra}
    if frase:
        out["frase"] = _url_frase(r, frase)
        return out
    try:
        out["audio"] = base64.b64encode(orbe.voz(r, texto, s["id"])).decode()
    except orbe.SinRanura as e:
        log.warning("voz falló: %s", e)
        if respaldo in r["frases"]:                   # lo que iba a decir tiene una frase grabada parecida: mejor esa
            out.update(frase=_url_frase(r, respaldo), texto=r["frases"][respaldo])
        else:
            out.update(frase=_url_frase(r, "sin_voz"), sin_voz=True, texto=r["frases"]["sin_voz"])
    return out


def _puede_gastar(r: dict, s) -> bool:
    if db.gasto_mes(r["id"]) >= r["topes"]["tope_cop_mes"] or s["turnos"] >= r["topes"]["turnos_por_sesion"]:
        return False
    en_mesa = s["mesa"] not in ("ejemplo", "domicilio")      # en una mesa, el tope de voz es de toda la mesa
    return not en_mesa or db.turnos_mesa(r["id"], s["mesa"]) < r["topes"]["turnos_por_mesa"]


@app.post("/v1/turno")
async def turno(request: Request):
    """El cliente habló: oído → cerebro (con herramientas) → voz. Llega el audio crudo del teléfono."""
    s, r = _sesion(request.headers.get("x-apex-sesion"), request.headers.get("x-apex-secreto"), request)
    limitar(f"turno:{s['id']}", 20, 60)
    limitar(f"turno-ip:{ip(request)}", 40, 60)
    audio = await request.body()
    if not audio or len(audio) > 4_000_000:
        raise HTTPException(413, "audio vacío o demasiado largo")
    actual = lambda: orbe.ejecutar(r, s, "ver_pedido", {})          # el pedido real, para que la pantalla no se desfase
    if not _puede_gastar(r, s):
        log.warning("sin voz: tope del mes o de turnos (sesión %s, %s turnos)", s["id"][:8], s["turnos"])
        return _respuesta(r, s, frase="sin_voz", sin_voz=True, pedido=actual())
    db.contar_turno(s["id"])
    t = [time.perf_counter()]                            # cuánto tarda cada paso (oír, pensar, hablar), para encontrar la demora
    try:
        texto = await asyncio.to_thread(orbe.oir, r, s["id"], audio, request.headers.get("content-type", ""))
        t.append(time.perf_counter())
        if len(texto.strip(" .,¿?¡!")) < 2:
            return _respuesta(r, s, frase="repetir")
        if orbe.menciona_alergia(texto):                 # alergia: queda en el pedido y, en una mesa, llega un mesero a confirmar
            if db.anotar_alerta(s["id"], texto[:160]) and s["mesa"] != "domicilio":
                db.llamar_mesero(r["id"], s["mesa"], f"Alergia: «{texto[:140]}»")
        res = await asyncio.to_thread(orbe.conversar, r, s, {"role": "user", "content": texto[:600]},
                                      interrumpio=request.headers.get("x-apex-interrumpio") == "1")
        t.append(time.perf_counter())
    except orbe.SinRanura as e:
        log.warning("turno de voz falló: %s", e)
        return _respuesta(r, s, frase="sin_voz", sin_voz=True, pedido=actual())
    if res.get("corte"):
        log.warning("el cerebro falló a mitad del turno; lo hecho se guardó (sesión %s)", s["id"][:8])
    out = await asyncio.to_thread(_respuesta, r, s, res["texto"], res.get("frase", ""), respaldo=res.get("respaldo", ""),
                                  despedida=bool(res["confirmado"]),
                                  pedido=res["confirmado"] or res["pedido"] or actual(), oido=texto[:600])
    t.append(time.perf_counter())
    out["tiempos"] = {"oir": round(t[1] - t[0], 2), "pensar": round(t[2] - t[1], 2), "voz": round(t[3] - t[2], 2),
                      "audio_kb": round(len(audio) / 1024)}
    log.info("turno %s: oír %.2f s · pensar %.2f s · voz %.2f s · audio %d KB", s["id"][:8], *(t[i + 1] - t[i] for i in range(3)),
             len(audio) // 1024)
    return out


class Accion(Credencial):
    tipo: str = Field(pattern="^(pedir|quitar|confirmar|pedir_todo|mesero|ver|mesa)$")
    plato_id: str = Field("", max_length=60)
    cantidad: int = Field(1, ge=1, le=20)


def _anotar(r: dict, s, accion: str, frase: str):
    """Deja en la conversación lo que pasó en la pantalla, para que el cerebro lo sepa si el cliente luego habla."""
    db.guardar_historial(s["id"], db.historial(s["id"]) + [
        {"role": "user", "content": f"[Acción en la pantalla] {accion}"},
        {"role": "assistant", "content": r["frases"][frase]}])


def _variante(r: dict, s, base: str) -> str:
    """Alterna las frases grabadas parecidas («eleccion», «eleccion_2»…) para no decir siempre lo mismo:
    elige la que hace más tiempo no dice (o nunca ha dicho)."""
    opciones = [k for k in r["frases"] if k == base or re.fullmatch(re.escape(base) + r"_\d+", k)]
    if len(opciones) < 2:
        return base
    dichas = [m.get("content") for m in db.historial(s["id"]) if m.get("role") == "assistant"]
    def ultima_vez(k):
        return max((i for i, t in enumerate(dichas) if t == r["frases"][k]), default=-1)
    return min(opciones, key=lambda k: (ultima_vez(k), opciones.index(k)))


def _ya_dijo(r: dict, s, frase: str) -> bool:
    texto = r["frases"].get(frase)
    return bool(texto) and any(m.get("role") == "assistant" and m.get("content") == texto for m in db.historial(s["id"]))


@app.post("/v1/accion")
def accion(a: Accion, request: Request):
    """Botones del menú: «Pedir», «Quitar», «Confirmar pedido», «Pedir todo» y «Llamar al mesero».
    Responden con frases grabadas: no gastan cerebro ni voz nueva."""
    s, r = _sesion(a.sesion, a.secreto, request)
    limitar(f"accion:{s['id']}", 40, 60)
    ventas = r.get("ventas") or {}
    if a.tipo == "ver":                                  # solo el pedido real (para resincronizar la pantalla)
        return {"frase": None, "audio": None, "texto": "", "pedido": orbe.ejecutar(r, s, "ver_pedido", {})}
    if a.tipo == "mesa":                                 # lo que ya pidió toda la mesa (para no repetir y para la cuenta)
        return _mesa(r, s)
    if a.tipo == "mesero":
        if r.get("domicilio"):
            raise HTTPException(400, "en domicilios no hay mesero: escriba al restaurante por WhatsApp")
        orbe.ejecutar(r, s, "llamar_mesero", {"motivo": "tocó «Llamar al mesero»"})
        return _respuesta(r, s, frase="mesero")
    if a.tipo == "pedir":
        res = orbe.ejecutar(r, s, "agregar_plato", {"plato_id": a.plato_id, "cantidad": a.cantidad})
        if not res.get("ok"):
            raise HTTPException(409, res.get("aviso") or res.get("error", "no se pudo agregar"))
        sug, ids = ventas.get("sugerir") or {}, {p["id"] for p in res["platos"]}
        frase = _variante(r, s, "eleccion")
        disponibles = {p["id"] for p in r["menu"] if p.get("disponible") is not False}
        if a.plato_id in sug.get("si_pide", []) and sug.get("ofrecer") not in ids and sug.get("ofrecer") in disponibles \
                and "sugerir" in r["frases"] and not _ya_dijo(r, s, "sugerir"):
            frase = "sugerir"
        _anotar(r, s, f"Tocó «Pedir» en {res['agregado']}.", frase)
        return _respuesta(r, s, frase=frase, pedido=res, sugerir=sug.get("ofrecer") if frase == "sugerir" else None)
    if a.tipo == "quitar":
        res = orbe.ejecutar(r, s, "quitar_plato", {"plato_id": a.plato_id, "cantidad": a.cantidad})
        frase = _variante(r, s, "quitado") if "quitado" in r["frases"] else _variante(r, s, "eleccion")
        _anotar(r, s, f"Quitó {a.plato_id} de su pedido.", frase)
        return _respuesta(r, s, frase=frase, pedido=res)
    if a.tipo == "confirmar":
        # «Confirmar pedido»: si no lleva la oferta del día, el orbe la ofrece una vez; después envía a la caja.
        if a.plato_id:                                   # «Sí, agregarlo» en la oferta
            orbe.ejecutar(r, s, "agregar_plato", {"plato_id": a.plato_id, "cantidad": 1})
        pedido = orbe.ejecutar(r, s, "ver_pedido", {})
        if not pedido["platos"]:
            return _respuesta(r, s, frase="vacio", pedido=pedido)
        oferta = ventas.get("oferta")
        if oferta and next((p for p in r["menu"] if p["id"] == oferta and p.get("disponible") is False), None):
            oferta = None                                # la oferta del día no está disponible ahora: no se ofrece
        if oferta and "oferta" in r["frases"] and oferta not in {p["id"] for p in pedido["platos"]} \
                and not _ya_dijo(r, s, "oferta"):
            _anotar(r, s, "Tocó «Confirmar pedido».", "oferta")
            return _respuesta(r, s, frase="oferta", pedido=pedido, oferta=oferta)
        if r.get("domicilio"):                           # domicilios: ahora el cliente pone sus datos (/v1/domicilio)
            frase = "datos" if "datos" in r["frases"] else "eleccion"
            _anotar(r, s, "Tocó «Continuar» para poner sus datos de entrega.", frase)
            return _respuesta(r, s, frase=frase, pedido=pedido, datos=True)
        res = orbe.ejecutar(r, s, "confirmar_pedido", {})
        if not res.get("ok"):
            raise HTTPException(409, res.get("error", "no se pudo enviar"))
        frase = "enviado" if "enviado" in r["frases"] else "despedida"
        _anotar(r, s, "Confirmó el pedido.", frase)
        return _respuesta(r, s, frase=frase, pedido=res, despedida=True)
    # pedir_todo: repetir el pedido y pedir confirmación por voz
    pedido = orbe.ejecutar(r, s, "ver_pedido", {})
    if not pedido["platos"]:
        return _respuesta(r, s, frase="vacio", pedido=pedido)
    if not _puede_gastar(r, s):
        return _respuesta(r, s, frase="sin_voz", sin_voz=True, pedido=pedido)
    db.contar_turno(s["id"])
    try:
        res = orbe.conversar(r, s, {"role": "user", "content": "[Acción en la pantalla] Tocó «Pedir todo lo seleccionado». "
                                    "Repite el pedido de forma breve (platos y cantidades, sin precios) y pregunta si lo confirma."})
    except orbe.SinRanura:
        return _respuesta(r, s, frase="sin_voz", sin_voz=True, pedido=pedido)
    return _respuesta(r, s, res["texto"], pedido=res["pedido"] or pedido, despedida=bool(res["confirmado"]))


def _mesa(r: dict, s) -> dict:
    if s["mesa"] in ("ejemplo", "domicilio"):
        return {"mesa": None, "personas": 1, "pedidos": [], "total_numero": 0}
    pedidos = db.pedidos_mesa(r["id"], s["mesa"])
    total = sum(p["total"] for p in pedidos)
    return {"mesa": s["mesa"], "yo": s["persona"] or 1, "personas": len(db.sesiones_mesa(r["id"], s["mesa"])),
            "pedidos": [{"persona": p["persona"] or 1, "items": p["items"], "total": orbe.precio(r, p["total"]), "estado": p["estado"]}
                        for p in pedidos],
            "total": orbe.precio(r, total), "total_numero": total}


class Entrega(Credencial):
    nombre: str = Field(min_length=2, max_length=60)
    telefono: str = Field(min_length=7, max_length=20)
    direccion: str = Field(min_length=5, max_length=120)
    barrio: str = Field("", max_length=60)
    zona: str = Field(max_length=20)
    notas: str = Field("", max_length=200)
    pago: str = Field(pattern="^(contra_entrega|nequi|pse)$")
    acepta_datos: bool


@app.post("/v1/domicilio")
def domicilio(e: Entrega, request: Request):
    """El cliente puso su dirección y la forma de pago: el pedido sale para la caja con los datos de entrega."""
    s, r = _sesion(e.sesion, e.secreto, request)
    d = r.get("domicilio")
    if not d:
        raise HTTPException(404, "este restaurante no tiene domicilios")
    if not cobros.activo(r["id"]):
        raise HTTPException(423, "El restaurante no está recibiendo domicilios por ahora. Escríbale por WhatsApp.")
    limitar(f"domicilio-intento:{ip(request)}", 20, 600)
    if not e.acepta_datos:
        raise HTTPException(422, "Para entregar el pedido necesitamos que acepte el uso de sus datos.")
    telefono = "".join(c for c in e.telefono if c.isdigit())
    if not 7 <= len(telefono) <= 15:
        raise HTTPException(422, "Revise el número de teléfono.")
    zona = next((z for z in d.get("zonas", []) if z["id"] == e.zona), None)
    if not zona:
        raise HTTPException(422, "Elija la zona de entrega.")
    if e.pago not in d.get("pagos", []):
        raise HTTPException(422, "Esa forma de pago todavía no está disponible.")
    items = db.carrito(s["id"])
    if not items:
        raise HTTPException(409, "Su pedido está vacío.")
    res = orbe.resumen(r, items)
    if res["total_numero"] < d.get("minimo", 0):
        raise HTTPException(409, f"El pedido mínimo para domicilio es {orbe.precio(r, d['minimo'])}.")
    limitar(f"domicilio:{ip(request)}", 5, 600)                 # pedidos enviados desde un mismo lugar
    entrega = {"nombre": e.nombre.strip(), "telefono": telefono, "direccion": e.direccion.strip(), "barrio": e.barrio.strip(),
               "zona": zona["nombre"], "envio": zona["costo"], "subtotal": res["total_numero"], "pago": e.pago,
               "notas": e.notas.strip(), "seguimiento": secrets.token_urlsafe(12)}
    total = res["total_numero"] + zona["costo"]
    num = db.nuevo_pedido(r["id"], "domicilio", s["id"], items, total, entrega, alerta=db.alerta(s["id"]))
    db.guardar_carrito(s["id"], [])
    frase = "enviado" if "enviado" in r["frases"] else "despedida"
    _anotar(r, s, "Envió el pedido a domicilio.", frase)
    return _respuesta(r, s, frase=frase, despedida=True,
                      pedido={**res, "pedido_numero": num, "envio": zona["costo"], "subtotal": res["total_numero"],
                              "total_numero": total, "pago": e.pago, "tiempo": d.get("tiempo", ""),
                              "seguimiento": entrega["seguimiento"]})


@app.get("/v1/seguimiento/{rid}/{pid}")
def seguimiento(rid: str, pid: int, t: str, request: Request):
    """En qué va el domicilio (solo con el código que recibió quien hizo el pedido)."""
    limitar(f"seguimiento:{ip(request)}", 30, 60)
    p = db.pedido(rid, pid)
    if not p or not p["entrega"] or not hmac.compare_digest(t[:40].encode(), p["entrega"].get("seguimiento", "").encode()):
        raise HTTPException(404, "pedido no encontrado")
    return {"pedido_numero": pid, "estado": p["estado"], "creado": p["creado"], "editable": p["estado"] == "nuevo",
            "platos": [{"id": i["id"], "plato": i["nombre"], "cantidad": i["cantidad"], **({"nota": i["nota"]} if i.get("nota") else {})}
                       for i in p["items"]],
            "subtotal": p["entrega"].get("subtotal"), "envio": p["entrega"].get("envio"), "total_numero": p["total"],
            "direccion": p["entrega"].get("direccion"), "notas": p["entrega"].get("notas", ""), "pago": p["entrega"].get("pago")}


def _domicilio_con_codigo(rid: str, pid: int, t: str):
    p = db.pedido(rid, pid)
    if not p or not p["entrega"] or not hmac.compare_digest(str(t)[:40].encode(), p["entrega"].get("seguimiento", "").encode()):
        raise HTTPException(404, "pedido no encontrado")
    return p


class PlatoCambio(BaseModel):
    id: str = Field(max_length=60)
    cantidad: int = Field(ge=0, le=20)
    nota: str = Field("", max_length=120)


class CambioDomicilio(BaseModel):
    t: str = Field(max_length=40)
    platos: list[PlatoCambio] = Field(default_factory=list, max_length=40)
    direccion: str | None = Field(None, min_length=5, max_length=120)
    notas: str | None = Field(None, max_length=200)
    cancelar: bool = False


@app.post("/v1/domicilio/{rid}/{pid}")
def cambiar_domicilio(rid: str, pid: int, c: CambioDomicilio, request: Request):
    """El cliente cambia o cancela su domicilio. Solo mientras el restaurante no lo haya empezado a preparar."""
    limitar(f"domicilio-cambio:{ip(request)}", 20, 600)
    r = _restaurante(rid)
    exigir_origen(request, r)
    p = _domicilio_con_codigo(rid, pid, c.t)
    if p["estado"] != "nuevo":
        raise HTTPException(409, "El restaurante ya empezó a preparar su pedido: para cambiarlo, escríbale por WhatsApp.")
    if c.cancelar:
        if not db.cancelar_por_cliente(rid, pid):
            raise HTTPException(409, "El restaurante ya empezó a preparar su pedido: para cancelarlo, escríbale por WhatsApp.")
        return seguimiento(rid, pid, c.t, request)
    carta = {x["id"]: x for x in r["menu"]}                  # la cocina recibe los nombres en el idioma del restaurante
    items = []
    for pl in c.platos:
        if pl.cantidad == 0:
            continue
        if pl.id not in carta:
            raise HTTPException(422, "Uno de los platos ya no está en la carta.")
        x = carta[pl.id]
        items.append({"id": x["id"], "nombre": x["nombre"], "precio": x["precio"], "cantidad": pl.cantidad, "nota": pl.nota.strip()})
    if not items:
        raise HTTPException(422, "Su pedido quedaría vacío. Si ya no lo quiere, cancélelo.")
    d = r.get("domicilio") or {}
    subtotal = sum(i["precio"] * i["cantidad"] for i in items)
    if subtotal < d.get("minimo", 0):
        raise HTTPException(409, f"El pedido mínimo para domicilio es {orbe.precio(r, d['minimo'])}.")
    entrega = {**p["entrega"], "subtotal": subtotal}
    if c.direccion is not None:
        entrega["direccion"] = c.direccion.strip()
    if c.notas is not None:
        entrega["notas"] = c.notas.strip()
    if not db.editar_pedido(rid, pid, items, subtotal + entrega.get("envio", 0), entrega):
        raise HTTPException(409, "El restaurante ya empezó a preparar su pedido: para cambiarlo, escríbale por WhatsApp.")
    return seguimiento(rid, pid, c.t, request)


class Calificacion(BaseModel):
    estrellas: int = Field(ge=1, le=5)
    comentario: str = Field("", max_length=500)
    sesion: str = Field("", max_length=64)       # Apex Play: la sesión de la persona en la mesa
    secreto: str = Field("", max_length=64)
    restaurante: str = Field("", max_length=60)  # Apex Domicilios: el pedido y su código de seguimiento
    pedido: int = 0
    t: str = Field("", max_length=40)


@app.post("/v1/resena")
def calificar(c: Calificacion, request: Request):
    """Las estrellas quedan para el restaurante (en su panel) y al cliente se le ofrece dejar su reseña en Google,
    sea cual sea la calificación: Google no permite pedir reseñas solo a los clientes contentos."""
    limitar(f"resena:{ip(request)}", 10, 600)
    if c.pedido and c.restaurante:
        r = _restaurante(c.restaurante)
        exigir_origen(request, r)
        p = _domicilio_con_codigo(c.restaurante, c.pedido, c.t)
        db.guardar_resena(r["id"], f"pedido:{r['id']}:{p['id']}", c.estrellas, c.comentario.strip(), mesa="domicilio", pedido=p["id"])
    else:
        s, r = _sesion(c.sesion, c.secreto, request, abierta=False)          # se puede calificar después de pedir
        db.guardar_resena(r["id"], f"sesion:{s['id']}", c.estrellas, c.comentario.strip(), mesa=s["mesa"])
    return {"ok": True, "google": enlace_google(r)}


class CambioIdioma(Credencial):
    idioma: str = Field(max_length=5)


@app.post("/v1/idioma")
def idioma(c: CambioIdioma, request: Request):
    """El cliente tocó otro idioma: desde ahí el orbe le habla, le entiende y le muestra la carta en ese idioma."""
    s, r = _sesion(c.sesion, c.secreto, request)
    if c.idioma not in (r.get("idiomas") or {}):
        raise HTTPException(404, "idioma no disponible")
    db.cambiar_idioma(s["id"], c.idioma)
    r = config.localizar(_restaurante(s["restaurante"]), c.idioma)
    orbe.precalentar(r)
    return {"frases": _frases(r), "saludo": r["frases"]["saludo"]}


@app.get("/v1/frase/{rid}/{nombre}")
def frase(rid: str, nombre: str, request: Request, idioma: str = ""):
    """Frases fijas del restaurante: se generan una vez y quedan guardadas (no vuelven a costar)."""
    r = config.localizar(_restaurante(rid), idioma[:5])
    limitar(f"frase:{ip(request)}", 120, 60)
    if nombre not in r["frases"]:
        raise HTTPException(404, "frase no existe")
    try:
        audio = orbe.voz(r, r["frases"][nombre])
    except orbe.SinRanura as e:
        log.warning("frase %s falló: %s", nombre, e)
        raise HTTPException(503, "voz no disponible")
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=3600"})


@app.post("/v1/sesion/fin")
async def terminar(request: Request):
    """Llega con sendBeacon (texto plano), por eso se lee el cuerpo a mano."""
    try:
        datos = json.loads(await request.body())
        c = Credencial(sesion=datos["sesion"], secreto=datos["secreto"])
    except Exception:
        raise HTTPException(400, "cuerpo inválido")
    s, _ = _sesion(c.sesion, c.secreto, request, abierta=False)
    db.terminar_sesion(s["id"], str(datos.get("motivo") or "terminó")[:40])
    return {"ok": True}


# ---------------- Panel del mesero (PIN) ----------------
def _panel(request: Request, rid: str) -> dict:
    r = _restaurante(rid)
    limitar(f"panel:{ip(request)}", 120, 60)
    if r.get("caja_abierta") and r.get("ejemplo") and not r.get("domicilio"):
        return r                    # la caja del restaurante de demostración se ve sin PIN (no hay datos de personas)
    dado = request.headers.get("x-apex-pin", "")[:20]
    fallos = _cubos[f"pin-mal:{ip(request)}"]
    if len([t for t in fallos if time.time() - t < 600]) >= 8:      # bloqueado ANTES de probar otro PIN
        raise HTTPException(429, "demasiados intentos, espere 10 minutos")
    try:
        bien = len(dado) >= 4 and orbe.pin_correcto(r.get("pin_de") or r["id"], dado)
    except orbe.SinRanura:
        raise HTTPException(503, "Axtra no responde o el restaurante no tiene PIN (APEX_PIN_... en el .env de Axtra)")
    if not bien:
        limitar(f"pin-mal:{ip(request)}", 8, 600)
        raise HTTPException(401, "PIN incorrecto")
    return r


@app.get("/v1/panel/{rid}")
def panel_estado(rid: str, request: Request):
    r = _panel(request, rid)
    abiertas = db.mesas(rid)
    activas = defaultdict(int)
    for s in db.sesiones_abiertas():
        if s["restaurante"] == rid:
            activas[s["mesa"]] += 1
    return {"restaurante": r["nombre"], "moneda": r.get("moneda", "COP"), "domicilio": bool(r.get("domicilio")),
            "mesas": [{"mesa": m, "abierta": abiertas.get(m, False), "hablando": activas[m] > 0, "personas": activas[m]}
                      for m in r["mesas"]],
            "pedidos": db.pedidos(rid), "llamadas": db.llamadas(rid),
            "uso_mes": db.uso_mes(rid), "topes": r["topes"], "resenas": db.resenas(rid), "google_resenas": enlace_google(r)}


class CambioMesa(BaseModel):
    mesa: str = Field(max_length=20)
    abierta: bool


@app.post("/v1/panel/{rid}/mesa")
def panel_mesa(rid: str, c: CambioMesa, request: Request):
    r = _panel(request, rid)
    if c.mesa not in r["mesas"]:
        raise HTTPException(404, "mesa no existe")
    db.cambiar_mesa(rid, c.mesa, c.abierta)
    return {"ok": True}


class CambioPedido(BaseModel):
    estado: str = Field(pattern="^(nuevo|preparando|en_camino|entregado|cancelado)$")


@app.post("/v1/panel/{rid}/pedido/{pid}")
def panel_pedido(rid: str, pid: int, c: CambioPedido, request: Request):
    _panel(request, rid)
    db.cambiar_pedido(rid, pid, c.estado)
    return {"ok": True}


@app.post("/v1/panel/{rid}/llamada/{lid}")
def panel_llamada(rid: str, lid: int, request: Request):
    _panel(request, rid)
    db.atender_llamada(rid, lid)
    return {"ok": True}


# ---------------- Páginas: demo del menú y panel ----------------
@app.get("/")
def inicio(request: Request):
    # apex.axtra.chat (o cualquier subdominio apex.*) muestra el sitio de la empresa; el resto sigue yendo a la demo
    if request.headers.get("host", "").split(":")[0].startswith("apex."):
        return _pagina("sitio.html")
    return RedirectResponse("/demo")


def _pagina(nombre: str) -> HTMLResponse:
    return HTMLResponse((WEB / nombre).read_text(encoding="utf-8"))


@app.get("/demo")
def demo():
    return _pagina("index.html")


@app.get("/domicilios")
def domicilios():
    return _pagina("domicilios.html")


@app.get("/v1/contenido/{nombre}")
def video_contenido(nombre: str):
    """Los videos del agente de contenido: Instagram los descarga de aquí para publicarlos (nombre imposible de adivinar)."""
    import re as _re
    from fastapi.responses import FileResponse
    if not _re.fullmatch(r"[a-f0-9]{32}\.mp4", nombre):
        raise HTTPException(404, "no existe")
    f = config.DATA_DIR / "contenido" / nombre
    if not f.exists():
        raise HTTPException(404, "no existe")
    return FileResponse(f, media_type="video/mp4")


@app.get("/sitio")
def sitio():
    """Sitio oficial de Apex Corporation, con el asistente que guía el recorrido."""
    return _pagina("sitio.html")


class PedidoVideo(BaseModel):
    idioma: str = Field("es", pattern="^(es|en|pt)$")
    nombre: str = Field(min_length=1, max_length=60)
    ciudad: str = Field("", max_length=60)
    plato: str = Field("", max_length=60)


@app.post("/v1/sitio/video")
def sitio_video(p: PedidoVideo, request: Request):
    """Voz del video «Mire Apex en su restaurante»: seis frases con el nombre del restaurante y su plato,
    dichas por la voz gratis de Apex. El texto lo arma el servidor (el visitante solo pone el nombre, la ciudad y el plato)."""
    limitar(f"sitio-video:{ip(request)}", 6, 600)
    voz_edge, velocidad = guion_sitio.VOCES[p.idioma]
    r = {"id": "sitio", "voz": {"google": "", "edge": voz_edge, "velocidad": velocidad}}

    def decir(linea: dict) -> dict:
        audio = orbe.voz(r, linea["txt"])
        h = hashlib.sha256(audio).hexdigest()[:24]
        f = config.AUDIO_DIR / f"sitio-{h}.mp3"
        if not f.exists():
            f.write_bytes(audio)
        return {**linea, "src": f"/v1/sitio/voz/{h}"}

    try:
        with ThreadPoolExecutor(6) as ex:
            lineas = list(ex.map(decir, guion_sitio.guion(p.idioma, p.nombre, p.ciudad, p.plato)))
    except orbe.SinRanura as e:
        log.warning("voz del video del sitio falló: %s", e)
        raise HTTPException(503, "la voz no está disponible")
    for viejo in config.AUDIO_DIR.glob("sitio-*.mp3"):          # los audios de los videos se guardan dos días
        if time.time() - viejo.stat().st_mtime > 2 * 86400:
            viejo.unlink(missing_ok=True)
    return {"lineas": lineas}


@app.get("/v1/sitio/voz/{h}")
def sitio_voz(h: str):
    f = config.AUDIO_DIR / f"sitio-{h}.mp3"
    if len(h) != 24 or any(ch not in "0123456789abcdef" for ch in h) or not f.exists():
        raise HTTPException(404, "audio no encontrado")
    return Response(f.read_bytes(), media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


# ---------------- Muestras de voz: para escoger cómo suena el orbe ----------------
VOCES_MUESTRA = {   # voces gratis (edge). Las «Multilingual» son las más naturales y hablan varios idiomas.
    "es-CO-SalomeNeural": "Salomé · Colombia · mujer", "es-CO-GonzaloNeural": "Gonzalo · Colombia · hombre (la actual)",
    "es-MX-DaliaNeural": "Dalia · México · mujer", "es-MX-JorgeNeural": "Jorge · México · hombre",
    "es-US-PalomaNeural": "Paloma · Latina (EE. UU.) · mujer", "es-US-AlonsoNeural": "Alonso · Latino (EE. UU.) · hombre",
    "es-AR-ElenaNeural": "Elena · Argentina · mujer", "es-ES-ElviraNeural": "Elvira · España · mujer",
    "es-ES-AlvaroNeural": "Álvaro · España · hombre",
    "en-US-AvaMultilingualNeural": "Ava · multilingüe · mujer", "en-US-EmmaMultilingualNeural": "Emma · multilingüe · mujer",
    "en-US-AndrewMultilingualNeural": "Andrew · multilingüe · hombre", "en-US-BrianMultilingualNeural": "Brian · multilingüe · hombre",
}


@app.get("/v1/voces")
def voces():
    return [{"voz": k, "nombre": v} for k, v in VOCES_MUESTRA.items()]


@app.get("/v1/muestra/{rid}")
def muestra(rid: str, voz: str, request: Request, velocidad: float = 1.0, tono: int = 0):
    """La frase de bienvenida dicha por otra voz (gratis; queda guardada 1 hora)."""
    r = _restaurante(rid)
    limitar(f"muestra:{ip(request)}", 40, 60)
    if voz not in VOCES_MUESTRA:
        raise HTTPException(404, "voz no disponible")
    prueba = {**r, "voz": {"google": "", "edge": voz, "velocidad": min(1.3, max(0.8, velocidad)),
                           "tono": f"{max(-20, min(20, tono)):+d}Hz"}}
    try:
        audio = orbe.voz(prueba, r["frases"]["saludo"])
    except orbe.SinRanura as e:
        log.warning("muestra %s falló: %s", voz, e)
        raise HTTPException(503, "esta voz no está disponible")
    return Response(audio, media_type="audio/mpeg")


@app.get("/voces")
def pagina_voces():
    return _pagina("voces.html")


@app.get("/qr")
def qr():
    return _pagina("qr.html")


@app.get("/v1/mesas/{rid}")
def mesas_publicas(rid: str, request: Request):
    """Para la página de códigos QR: nombre y mesas del restaurante (nada privado)."""
    limitar(f"menu:{ip(request)}", 60, 60)
    r = _restaurante(rid)
    return {"id": r["id"], "nombre": r["nombre"], "mesas": r.get("mesas", []), "idiomas": _idiomas(r)}


# ---------------- Caja de Apex Play: mesas, comandas, llamadas al mesero y la cuenta de cada mesa ----------------
def _inicio_dia_colombia() -> float:
    ahora = time.time()
    return ahora - ((ahora - 5 * 3600) % 86400)


@app.get("/v1/caja/{rid}")
def caja_estado(rid: str, request: Request):
    r = _panel(request, rid)
    abiertas, siempre = db.mesas(rid), bool(r.get("mesas_siempre_abiertas") or r.get("ejemplo"))
    personas = defaultdict(int)
    for s in db.sesiones_abiertas():
        if s["restaurante"] == rid:
            personas[s["mesa"]] += 1
    llamadas = db.llamadas(rid)
    mesas = []
    for m in r["mesas"]:
        cuenta = [p for p in db.pedidos_mesa(rid, m) if not p.get("cobro")]
        mesas.append({"mesa": m, "abierta": siempre or abiertas.get(m, False), "personas": personas[m],
                      "total": sum(p["total"] for p in cuenta), "pedidos": len(cuenta),
                      "activos": sum(p["estado"] in ("nuevo", "preparando") for p in cuenta),
                      "llamadas": [l for l in llamadas if l["mesa"] == m], "alerta": next((p["alerta"] for p in cuenta if p.get("alerta")), ""),
                      "cuenta": cuenta})
    recientes = [p for p in db.pedidos(rid, 80) if p["mesa"] != "domicilio"]
    comandas = [p for p in recientes if p["estado"] in ("nuevo", "preparando")]
    # Lo servido sale de la pantalla después de una hora (queda en el historial, organizado por días y horas)
    servidos = [p for p in recientes if p["estado"] == "entregado" and time.time() - p["creado"] < 3600][:12]
    return {"restaurante": r["nombre"], "moneda": r.get("moneda", "COP"), "ejemplo": bool(r.get("ejemplo")), "siempre_abiertas": siempre,
            "sin_pin": bool(r.get("caja_abierta") and r.get("ejemplo")), "mesas": mesas, "comandas": sorted(comandas, key=lambda p: p["creado"]),
            "servidos": servidos, "llamadas": llamadas, "hoy": db.ventas_desde(rid, _inicio_dia_colombia()), "resenas": db.resenas(rid, 5)}


@app.get("/v1/caja/{rid}/historial")
def caja_historial(rid: str, request: Request, dia: str = ""):
    """El registro de lo vendido: los días con ventas y, para el día elegido, las ventas por hora, por forma de pago y cada pedido."""
    r = _panel(request, rid)
    dias = db.historial_dias(rid)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", dia or ""):
        dia = dias[0]["dia"] if dias else time.strftime("%Y-%m-%d", time.gmtime(time.time() - 5 * 3600))
    pedidos = db.pedidos_dia(rid, dia)
    validos = [p for p in pedidos if p["estado"] != "cancelado"]
    horas, pagos = defaultdict(lambda: {"pedidos": 0, "ventas": 0}), defaultdict(float)
    for p in validos:
        h = time.strftime("%H", time.gmtime(p["creado"] - 5 * 3600))
        horas[h]["pedidos"] += 1; horas[h]["ventas"] += p["total"]
        pagos[p.get("cobro") or ((p.get("entrega") or {}).get("pago") if p.get("entrega") else "") or "sin_cobrar"] += p["total"]
    return {"restaurante": r["nombre"], "moneda": r.get("moneda", "COP"), "dia": dia, "dias": dias,
            "resumen": {"pedidos": len(validos), "ventas": sum(p["total"] for p in validos), "cancelados": len(pedidos) - len(validos),
                        "mesas": len({p["mesa"] for p in validos if p["mesa"] not in ("domicilio", "ejemplo")}),
                        "domicilios": sum(p["mesa"] == "domicilio" for p in validos)},
            "horas": [{"hora": h, **v} for h, v in sorted(horas.items())], "pagos": dict(pagos), "pedidos": pedidos}


@app.get("/v1/caja/{rid}/carta")
def caja_carta(rid: str, request: Request):
    _panel(request, rid)
    r = carta.aplicar(config.restaurante(rid), incluir_ocultos=True)
    return {"hora_local": r.get("hora_local"), "promos_activas": r.get("promos_activas", []), "promos": r.get("promos", []),
            "horarios": {g: carta.hora_bonita(h) for g, h in (r.get("horarios") or {}).items()},
            "grupos": list(dict.fromkeys(p.get("grupo", "") for p in r.get("menu", []))),
            "platos": [{k: p.get(k) for k in ("id", "nombre", "grupo", "precio", "antes", "descripcion", "disponible", "no_disponible",
                                               "horario_texto", "promo", "del_dia", "foto", "oculto", "propio")} for p in r.get("menu", [])]}


class CambioCarta(BaseModel):
    agotado: bool | None = None
    descripcion: str | None = Field(None, max_length=300)
    precio: int | None = Field(None, ge=0, le=10_000_000)
    nombre: str | None = Field(None, min_length=2, max_length=60)
    oculto: bool | None = None


def _plato_de(rid: str, pid: str) -> dict:
    r = carta.aplicar(config.restaurante(rid), incluir_ocultos=True)
    p = next((x for x in r.get("menu", []) if x["id"] == pid), None)
    if not p:
        raise HTTPException(404, "ese plato no está en la carta")
    return p


@app.post("/v1/caja/{rid}/carta/{pid}")
def caja_carta_cambiar(rid: str, pid: str, c: CambioCarta, request: Request):
    """Desde la caja: «se acabó» por el día, menú del día, y cambios permanentes de nombre, descripción, precio u ocultar."""
    _panel(request, rid)
    _plato_de(rid, pid)
    carta.marcar(rid, pid, c.agotado, c.descripcion.strip() if c.descripcion is not None else None, c.precio,
                 nombre=c.nombre.strip() if c.nombre else None, oculto=c.oculto)
    return caja_carta(rid, request)


class PlatoNuevo(BaseModel):
    grupo: str = Field("", max_length=40)
    nombre: str = Field(min_length=2, max_length=60)
    descripcion: str = Field("", max_length=300)
    precio: int = Field(ge=0, le=10_000_000)


@app.post("/v1/caja/{rid}/carta-nuevo")
def caja_plato_nuevo(rid: str, n: PlatoNuevo, request: Request):
    _panel(request, rid)
    if len(db.platos_nuevos(rid)) >= 150:
        raise HTTPException(422, "Esta carta ya tiene muchos platos agregados. Escríbanos para organizarla.")
    pid = "n" + secrets.token_hex(4)
    db.nuevo_plato(rid, pid, n.grupo.strip(), n.nombre.strip(), n.descripcion.strip(), n.precio)
    return {**caja_carta(rid, request), "nuevo": pid}


FOTO_ARCHIVO = re.compile(r"^[a-z0-9_]{1,40}-\d{6,12}\.jpg$")


@app.post("/v1/caja/{rid}/carta/{pid}/foto")
async def caja_plato_foto(rid: str, pid: str, request: Request):
    """La foto llega ya recortada y comprimida por el celular (JPEG de hasta 1600 px). Se guarda y reemplaza la anterior."""
    _panel(request, rid)
    _plato_de(rid, pid)
    datos = await request.body()
    if not datos.startswith(b"\xff\xd8\xff") or len(datos) > 3_000_000:
        raise HTTPException(422, "La foto debe ser JPEG y pesar menos de 3 MB.")
    carpeta = config.DATA_DIR / "fotos" / rid
    carpeta.mkdir(parents=True, exist_ok=True)
    seguro = re.sub(r"[^a-z0-9_]", "_", pid.lower())[:40]
    archivo = f"{seguro}-{int(time.time())}.jpg"
    (carpeta / archivo).write_bytes(datos)
    anterior = (db.carta_estado(rid).get(pid) or {}).get("foto")
    carta.marcar(rid, pid, foto=archivo)
    if anterior and FOTO_ARCHIVO.match(anterior) and anterior != archivo:
        (carpeta / anterior).unlink(missing_ok=True)
    return caja_carta(rid, request)


@app.get("/v1/foto/{rid}/{archivo}")
def foto_plato(rid: str, archivo: str):
    if not re.match(r"^[\w-]{1,60}$", rid) or not FOTO_ARCHIVO.match(archivo):
        raise HTTPException(404, "no existe")
    f = config.DATA_DIR / "fotos" / rid / archivo
    if not f.is_file():
        raise HTTPException(404, "no existe")
    return Response(f.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=31536000, immutable"})


# ---------------- La cuenta del restaurante con Apex (su suscripción) ----------------
@app.get("/v1/caja/{rid}/cuenta")
def caja_cuenta(rid: str, request: Request):
    _panel(request, rid)
    e = cobros.estado(rid)
    if not e:
        return {"suscripcion": None}
    return {"suscripcion": {k: e[k] for k in ("plan", "estado", "en_prueba", "dias", "valor", "proximo_cobro", "mensaje", "activo",
                                              "numero_mes", "cancelar")},
            "como_pagar": cobros.como_pagar(),
            "pagos": [{k: x[k] for k in ("valor", "metodo", "periodo", "creado")} for x in db.pagos(rid, 12)]}


# ---------------- Panel de cobros de Apex (solo la empresa) ----------------
def _admin(request: Request):
    limitar(f"admin:{ip(request)}", 60, 60)
    fallos = _cubos[f"admin-mal:{ip(request)}"]
    if len([t for t in fallos if time.time() - t < 900]) >= 5:
        raise HTTPException(429, "demasiados intentos, espere 15 minutos")
    clave = request.headers.get("x-apex-admin", "")[:80]
    try:
        bien = len(clave) >= 8 and orbe.pin_correcto("admin", clave)
    except orbe.SinRanura:
        raise HTTPException(503, "Falta la clave de administración (APEX_PIN_ADMIN en el .env de Axtra)")
    if not bien:
        limitar(f"admin-mal:{ip(request)}", 5, 900)
        raise HTTPException(401, "clave incorrecta")


def _fila_cobro(e: dict) -> dict:
    r = config.restaurante(e["restaurante"]) or {}
    texto = cobros.recordatorio_whatsapp(e)
    numero = "".join(c for c in (e.get("whatsapp") or "") if c.isdigit())
    if numero and len(numero) == 10:
        numero = "57" + numero                  # celular colombiano sin indicativo
    return {**{k: e[k] for k in ("restaurante", "producto", "plan", "estado", "en_prueba", "dias", "valor", "numero_mes",
                                 "proximo_cobro", "activado", "meses_pagados", "cancelar", "whatsapp", "contacto", "notas")},
            "nombre": r.get("nombre", e["restaurante"]), "mensaje": e["mensaje"], "recordatorio": texto,
            "enlace_whatsapp": f"https://wa.me/{numero}?text={_quote(texto)}" if numero else ""}


@app.get("/v1/admin/cobros")
def admin_cobros(request: Request):
    _admin(request)
    filas = [_fila_cobro(cobros.estado(s["restaurante"])) for s in db.suscripciones()]
    orden = {"pausada": 0, "vencida": 1, "por_vencer": 2, "al_dia": 3, "cancelada": 4}
    filas.sort(key=lambda f: (orden.get(f["estado"], 9), f["proximo_cobro"]))
    con = {f["restaurante"] for f in filas}
    sin = [{"restaurante": rid, "nombre": r.get("nombre", rid), "producto": "domicilios" if r.get("domicilio") else "play"}
           for rid, r in config.restaurantes().items() if rid not in con and not r.get("ejemplo")]
    por_cobrar = sum(f["valor"] for f in filas if f["estado"] in ("vencida", "pausada", "por_vencer"))
    return {"hoy": cobros.hoy().isoformat(), "suscripciones": filas, "sin_suscripcion": sin, "planes": cobros.PLANES,
            "resumen": {"activos": sum(1 for f in filas if f["estado"] not in ("pausada", "cancelada")),
                        "en_prueba": sum(1 for f in filas if f["en_prueba"]), "por_cobrar": por_cobrar,
                        "mensual": sum(f["valor"] for f in filas if f["estado"] not in ("cancelada",) and not f["en_prueba"])}}


class Alta(BaseModel):
    producto: str = Field(pattern="^(play|domicilios)$")
    activado: str = Field("", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    whatsapp: str = Field("", max_length=20)
    contacto: str = Field("", max_length=80)
    notas: str = Field("", max_length=300)
    precio: int | None = Field(None, ge=0, le=10_000_000)
    precio_promo: int | None = Field(None, ge=0, le=10_000_000)
    promo_meses: int | None = Field(None, ge=0, le=60)
    prueba_dias: int | None = Field(None, ge=0, le=90)


@app.post("/v1/admin/cobros/{rid}")
def admin_alta(rid: str, a: Alta, request: Request):
    _admin(request)
    if not config.restaurante(rid):
        raise HTTPException(404, "ese restaurante no existe")
    from datetime import date as _date
    antes = db.suscripcion(rid)
    if antes and antes["producto"] == a.producto and (not a.activado or a.activado == antes["activado"]):
        # solo datos de contacto: no se toca el ciclo de cobro
        db.guardar_suscripcion(rid, whatsapp=a.whatsapp.strip(), contacto=a.contacto.strip(), notas=a.notas.strip())
        return _fila_cobro(cobros.estado(rid))
    activado = _date.fromisoformat(a.activado) if a.activado else None
    e = cobros.crear(rid, a.producto, activado, a.whatsapp.strip(), a.contacto.strip(), a.notas.strip(),
                     a.precio, a.precio_promo, a.promo_meses, a.prueba_dias)
    return _fila_cobro(e)


class PagoMes(BaseModel):
    valor: int | None = Field(None, ge=0, le=10_000_000)
    metodo: str = Field("nequi", pattern="^(nequi|transferencia|efectivo|tarjeta|otro)$")
    referencia: str = Field("", max_length=80)


@app.post("/v1/admin/cobros/{rid}/pago")
def admin_pago(rid: str, p: PagoMes, request: Request):
    _admin(request)
    try:
        e = cobros.pagar(rid, p.valor, p.metodo, p.referencia.strip())
    except ValueError as x:
        raise HTTPException(404, str(x))
    return _fila_cobro(e)


@app.post("/v1/admin/cobros/{rid}/cancelar")
def admin_cancelar(rid: str, request: Request, si: bool = True):
    _admin(request)
    if not db.suscripcion(rid):
        raise HTTPException(404, "ese restaurante no tiene suscripción")
    return _fila_cobro(cobros.cancelar(rid, si))


@app.get("/v1/admin/cobros/{rid}/pagos")
def admin_pagos(rid: str, request: Request):
    _admin(request)
    return {"pagos": db.pagos(rid, 60)}


class Cobro(BaseModel):
    metodo: str = Field(pattern="^(efectivo|datafono|nequi|transferencia|otro)$")


@app.post("/v1/caja/{rid}/mesa/{mesa}/cobrar")
def caja_cobrar(rid: str, mesa: str, c: Cobro, request: Request):
    """Cobra la cuenta de la mesa y la deja libre para los siguientes clientes."""
    r = _panel(request, rid)
    if mesa not in r["mesas"]:
        raise HTTPException(404, "mesa no existe")
    hecho = db.cobrar_mesa(rid, mesa, c.metodo)
    db.cambiar_mesa(rid, mesa, False)                    # se van los clientes: termina su conversación
    if r.get("mesas_siempre_abiertas") or r.get("ejemplo"):
        db.cambiar_mesa(rid, mesa, True)                  # en el demo la mesa queda lista otra vez, con la cuenta en cero
    return {"ok": True, **hecho}


@app.get("/creditos-fotos")
def creditos_fotos():
    """Autoría y licencia de las fotos libres (Wikimedia Commons) de la carta de demostración."""
    return _pagina("creditos-fotos.html")


@app.get("/admin")
def admin():
    return _pagina("admin.html")


@app.get("/caja")
def caja():
    return _pagina("caja.html")


@app.get("/panel")
def panel():
    return _pagina("panel.html")


app.mount("/web", StaticFiles(directory=WEB), name="web")


@app.exception_handler(HTTPException)
async def errores(request: Request, e: HTTPException):
    return JSONResponse({"error": e.detail}, status_code=e.status_code, headers=getattr(e, "headers", None))
