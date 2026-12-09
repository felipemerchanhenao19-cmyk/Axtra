"""Base de datos de los orbes (SQLite). Todo va separado por restaurante.
Axtra (la tarjeta madre) la lee para su pantalla «Negocios»."""
import json
import secrets
import sqlite3
import threading
import time
from datetime import datetime

from . import config

_lock = threading.Lock()
_conn = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.DATA_DIR / "orbes.db", check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS mesas (restaurante TEXT, mesa TEXT, abierta INTEGER DEFAULT 0,
                                              cambiada REAL, PRIMARY KEY (restaurante, mesa));
            CREATE TABLE IF NOT EXISTS sesiones (id TEXT PRIMARY KEY, secreto TEXT, restaurante TEXT, mesa TEXT,
                                                 creada REAL, actividad REAL, fin REAL, motivo_fin TEXT,
                                                 turnos INTEGER DEFAULT 0, historial TEXT DEFAULT '[]',
                                                 carrito TEXT DEFAULT '[]');
            CREATE INDEX IF NOT EXISTS sesiones_mesa ON sesiones (restaurante, mesa, fin);
            CREATE INDEX IF NOT EXISTS sesiones_mes ON sesiones (restaurante, creada);
            CREATE TABLE IF NOT EXISTS consumos (id INTEGER PRIMARY KEY AUTOINCREMENT, restaurante TEXT,
                                                 sesion TEXT, pieza TEXT, proveedor TEXT, cantidad REAL,
                                                 cop REAL, creado REAL);
            CREATE INDEX IF NOT EXISTS consumos_mes ON consumos (restaurante, creado);
            CREATE TABLE IF NOT EXISTS pedidos (id INTEGER PRIMARY KEY AUTOINCREMENT, restaurante TEXT, mesa TEXT,
                                                sesion TEXT, items TEXT, total REAL, estado TEXT DEFAULT 'nuevo',
                                                creado REAL);
            CREATE TABLE IF NOT EXISTS llamadas (id INTEGER PRIMARY KEY AUTOINCREMENT, restaurante TEXT, mesa TEXT,
                                                 motivo TEXT, atendida INTEGER DEFAULT 0, creada REAL);
        """)
        if "idioma" not in {f["name"] for f in _conn.execute("PRAGMA table_info(sesiones)")}:
            _conn.execute("ALTER TABLE sesiones ADD COLUMN idioma TEXT DEFAULT ''")       # bases de datos anteriores
            _conn.commit()
        if "entrega" not in {f["name"] for f in _conn.execute("PRAGMA table_info(pedidos)")}:
            _conn.execute("ALTER TABLE pedidos ADD COLUMN entrega TEXT DEFAULT ''")      # datos del domicilio
            _conn.commit()
        if "persona" not in {f["name"] for f in _conn.execute("PRAGMA table_info(sesiones)")}:
            _conn.execute("ALTER TABLE sesiones ADD COLUMN persona INTEGER DEFAULT 1")    # varias personas por mesa
            _conn.execute("ALTER TABLE pedidos ADD COLUMN persona INTEGER DEFAULT 1")
            _conn.commit()
        if "alerta" not in {f["name"] for f in _conn.execute("PRAGMA table_info(sesiones)")}:
            _conn.execute("ALTER TABLE sesiones ADD COLUMN alerta TEXT DEFAULT ''")     # alergias que mencionó el cliente
            _conn.execute("ALTER TABLE pedidos ADD COLUMN alerta TEXT DEFAULT ''")
            _conn.commit()
        if "cambios" not in {f["name"] for f in _conn.execute("PRAGMA table_info(pedidos)")}:
            _conn.execute("ALTER TABLE pedidos ADD COLUMN cambios INTEGER DEFAULT 0")   # el cliente cambió su domicilio
            _conn.execute("ALTER TABLE pedidos ADD COLUMN editado REAL")
            _conn.commit()
        if "cobro" not in {f["name"] for f in _conn.execute("PRAGMA table_info(pedidos)")}:
            _conn.execute("ALTER TABLE pedidos ADD COLUMN cobro TEXT DEFAULT ''")         # cómo se pagó la cuenta de la mesa
            _conn.execute("ALTER TABLE pedidos ADD COLUMN cobrado REAL")
            _conn.commit()
        _conn.executescript("""
            CREATE TABLE IF NOT EXISTS resenas (id INTEGER PRIMARY KEY AUTOINCREMENT, restaurante TEXT, clave TEXT UNIQUE,
                                                mesa TEXT, pedido INTEGER, estrellas INTEGER, comentario TEXT DEFAULT '',
                                                creada REAL);
            CREATE INDEX IF NOT EXISTS resenas_rest ON resenas (restaurante, creada);
            CREATE TABLE IF NOT EXISTS carta_estado (restaurante TEXT, plato TEXT, agotado REAL DEFAULT 0, descripcion TEXT DEFAULT '',
                                                     precio REAL, actualizado REAL, PRIMARY KEY (restaurante, plato));
            CREATE TABLE IF NOT EXISTS platos_nuevos (restaurante TEXT, id TEXT, grupo TEXT DEFAULT '', nombre TEXT, descripcion TEXT DEFAULT '',
                                                      precio REAL, creado REAL, PRIMARY KEY (restaurante, id));
            CREATE TABLE IF NOT EXISTS suscripciones (restaurante TEXT PRIMARY KEY, producto TEXT, precio INTEGER, precio_promo INTEGER,
                                                      promo_meses INTEGER DEFAULT 0, prueba_dias INTEGER DEFAULT 0, activado TEXT,
                                                      proximo_cobro TEXT, meses_pagados INTEGER DEFAULT 0, cancelar INTEGER DEFAULT 0,
                                                      whatsapp TEXT DEFAULT '', contacto TEXT DEFAULT '', notas TEXT DEFAULT '', creado REAL);
            CREATE TABLE IF NOT EXISTS pagos (id INTEGER PRIMARY KEY AUTOINCREMENT, restaurante TEXT, valor INTEGER, metodo TEXT,
                                              referencia TEXT DEFAULT '', periodo TEXT, creado REAL);
            CREATE INDEX IF NOT EXISTS pagos_rest ON pagos (restaurante, creado);
        """)
        columnas = {f["name"] for f in _conn.execute("PRAGMA table_info(carta_estado)")}
        for col, tipo in (("nombre", "TEXT"), ("oculto", "INTEGER DEFAULT 0"), ("foto", "TEXT")):
            if col not in columnas:                                  # el restaurante edita su carta desde la caja
                _conn.execute(f"ALTER TABLE carta_estado ADD COLUMN {col} {tipo}")
        _conn.commit()
    return _conn


def inicio_mes() -> float:
    hoy = datetime.now()
    return datetime(hoy.year, hoy.month, 1).timestamp()


def _ejecutar(sql: str, args=()):
    with _lock:
        c = conn().execute(sql, args)
        conn().commit()
        return c


# ---------------- Mesas ----------------
def mesa_abierta(rid: str, mesa: str) -> bool:
    f = conn().execute("SELECT abierta FROM mesas WHERE restaurante=? AND mesa=?", (rid, mesa)).fetchone()
    return bool(f and f["abierta"])


def cambiar_mesa(rid: str, mesa: str, abierta: bool):
    _ejecutar("INSERT INTO mesas VALUES (?,?,?,?) ON CONFLICT(restaurante, mesa) DO UPDATE SET "
              "abierta=excluded.abierta, cambiada=excluded.cambiada", (rid, mesa, int(abierta), time.time()))
    if not abierta:   # al cerrar la mesa se corta su conversación
        _ejecutar("UPDATE sesiones SET fin=?, motivo_fin='mesa cerrada' WHERE restaurante=? AND mesa=? AND fin IS NULL",
                  (time.time(), rid, mesa))


def mesas(rid: str) -> dict:
    return {f["mesa"]: bool(f["abierta"])
            for f in conn().execute("SELECT mesa, abierta FROM mesas WHERE restaurante=?", (rid,))}


# ---------------- Sesiones ----------------
def sesion_activa(rid: str, mesa: str):
    return conn().execute("SELECT * FROM sesiones WHERE restaurante=? AND mesa=? AND fin IS NULL "
                          "ORDER BY creada DESC LIMIT 1", (rid, mesa)).fetchone()


def nueva_sesion(sid: str, rid: str, mesa: str, idioma: str = "", persona: int = 1) -> str:
    secreto, ahora = secrets.token_urlsafe(24), time.time()
    _ejecutar("INSERT INTO sesiones (id, secreto, restaurante, mesa, creada, actividad, idioma, persona) VALUES (?,?,?,?,?,?,?,?)",
              (sid, secreto, rid, mesa, ahora, ahora, idioma, persona))
    return secreto


def mesa_abierta_desde(rid: str, mesa: str) -> float:
    """Cuándo se abrió la mesa: lo de antes es de otros clientes."""
    f = conn().execute("SELECT cambiada FROM mesas WHERE restaurante=? AND mesa=?", (rid, mesa)).fetchone()
    return (f["cambiada"] or 0) if f else 0


def sesiones_mesa(rid: str, mesa: str, activas: bool = True) -> list:
    """Las conversaciones de la mesa desde que se abrió (cada persona con su celular)."""
    sql = "SELECT * FROM sesiones WHERE restaurante=? AND mesa=? AND creada>=?" + (" AND fin IS NULL" if activas else "")
    return conn().execute(sql, (rid, mesa, mesa_abierta_desde(rid, mesa))).fetchall()


def siguiente_persona(rid: str, mesa: str) -> int:
    return max([s["persona"] or 1 for s in sesiones_mesa(rid, mesa, activas=False)], default=0) + 1


def turnos_mesa(rid: str, mesa: str) -> int:
    return sum(s["turnos"] for s in sesiones_mesa(rid, mesa, activas=False))


def cambiar_idioma(sid: str, idioma: str):
    _ejecutar("UPDATE sesiones SET idioma=? WHERE id=?", (idioma, sid))


def sesion(sid: str):
    return conn().execute("SELECT * FROM sesiones WHERE id=?", (sid,)).fetchone()


def terminar_sesion(sid: str, motivo: str):
    _ejecutar("UPDATE sesiones SET fin=COALESCE(fin, ?), motivo_fin=COALESCE(motivo_fin, ?) WHERE id=?",
              (time.time(), motivo, sid))


def sesiones_abiertas():
    return conn().execute("SELECT * FROM sesiones WHERE fin IS NULL").fetchall()


def contar_turno(sid: str):
    _ejecutar("UPDATE sesiones SET turnos=turnos+1, actividad=? WHERE id=?", (time.time(), sid))


def historial(sid: str) -> list:
    f = sesion(sid)
    return json.loads(f["historial"]) if f else []


def guardar_historial(sid: str, mensajes: list):
    # Se recorta empezando en un mensaje del cliente, para no partir una llamada a herramienta de su respuesta.
    if len(mensajes) > 24:
        corte = next((i for i in range(len(mensajes) - 24, len(mensajes)) if mensajes[i].get("role") == "user"), 0)
        mensajes = mensajes[corte:]
    _ejecutar("UPDATE sesiones SET historial=?, actividad=? WHERE id=?",
              (json.dumps(mensajes, ensure_ascii=False), time.time(), sid))


def carrito(sid: str) -> list:
    f = sesion(sid)
    return json.loads(f["carrito"]) if f else []


def guardar_carrito(sid: str, items: list):
    _ejecutar("UPDATE sesiones SET carrito=? WHERE id=?", (json.dumps(items, ensure_ascii=False), sid))


# ---------------- Consumo y costo en pesos ----------------
def consumo(rid: str, sid: str, pieza: str, proveedor: str, cantidad: float, cop: float):
    _ejecutar("INSERT INTO consumos (restaurante, sesion, pieza, proveedor, cantidad, cop, creado) "
              "VALUES (?,?,?,?,?,?,?)", (rid, sid, pieza, proveedor, cantidad, cop, time.time()))


def gasto_mes(rid: str) -> float:
    f = conn().execute("SELECT COALESCE(SUM(cop), 0) cop FROM consumos WHERE restaurante=? AND creado>=?",
                       (rid, inicio_mes())).fetchone()
    return round(f["cop"], 2)


def uso_mes(rid: str) -> dict:
    ini = inicio_mes()
    s = conn().execute("SELECT COUNT(*) n, COALESCE(SUM(turnos), 0) t FROM sesiones WHERE restaurante=? AND creada>=?",
                       (rid, ini)).fetchone()
    p = conn().execute("SELECT COUNT(*) n, COALESCE(SUM(total), 0) v FROM pedidos WHERE restaurante=? AND creado>=? "
                       "AND estado!='cancelado'", (rid, ini)).fetchone()
    piezas = {f["pieza"]: round(f["cop"], 2) for f in conn().execute(
        "SELECT pieza, SUM(cop) cop FROM consumos WHERE restaurante=? AND creado>=? GROUP BY pieza", (rid, ini))}
    return {"conversaciones": s["n"], "turnos": s["t"], "pedidos": p["n"], "ventas": p["v"],
            "gasto_cop": gasto_mes(rid), "gasto_por_pieza": piezas}


# ---------------- Pedidos y llamadas al mesero ----------------
def nuevo_pedido(rid: str, mesa: str, sid: str, items: list, total: float, entrega: dict | None = None, persona: int = 1,
                 alerta: str = "") -> int:
    return _ejecutar("INSERT INTO pedidos (restaurante, mesa, sesion, items, total, creado, entrega, persona, alerta) "
                     "VALUES (?,?,?,?,?,?,?,?,?)",
                     (rid, mesa, sid, json.dumps(items, ensure_ascii=False), total, time.time(),
                      json.dumps(entrega, ensure_ascii=False) if entrega else "", persona, (alerta or "")[:400])).lastrowid


def anotar_alerta(sid: str, texto: str) -> bool:
    """Guarda lo que dijo el cliente sobre alergias (se suma a lo anterior). Devuelve True si es la primera vez."""
    f = sesion(sid)
    if not f:
        return False
    previa = f["alerta"] or ""
    if texto[:160] in previa:
        return False
    _ejecutar("UPDATE sesiones SET alerta=? WHERE id=?", ((previa + " · " if previa else "") + texto[:160], sid))
    return not previa


def alerta(sid: str) -> str:
    f = sesion(sid)
    return (f["alerta"] or "") if f else ""


def pedidos_mesa(rid: str, mesa: str) -> list:
    """Lo que ya pidió la mesa desde que se abrió (todas las personas)."""
    return [_pedido_dict(f) for f in conn().execute(
        "SELECT * FROM pedidos WHERE restaurante=? AND mesa=? AND creado>=? AND estado!='cancelado' ORDER BY id",
        (rid, mesa, mesa_abierta_desde(rid, mesa)))]


def _pedido_dict(f) -> dict:
    return dict(f) | {"items": json.loads(f["items"]), "entrega": json.loads(f["entrega"]) if f["entrega"] else None}


def pedidos(rid: str, limite: int = 50) -> list:
    return [_pedido_dict(f) for f in conn().execute(
        "SELECT * FROM pedidos WHERE restaurante=? ORDER BY id DESC LIMIT ?", (rid, limite))]


def pedido(rid: str, pid: int):
    f = conn().execute("SELECT * FROM pedidos WHERE restaurante=? AND id=?", (rid, pid)).fetchone()
    return _pedido_dict(f) if f else None


def carta_estado(rid: str) -> dict:
    return {f["plato"]: dict(f) for f in conn().execute("SELECT * FROM carta_estado WHERE restaurante=?", (rid,))}


def guardar_carta_estado(rid: str, pid: str, agotado: bool | None = None, descripcion: str | None = None,
                         precio: float | None = None, cuando: float | None = None, nombre: str | None = None,
                         oculto: bool | None = None, foto: str | None = None):
    """agotado guarda CUÁNDO se marcó (0 = hay): así «se acabó» vale solo por ese día. actualizado = último cambio de textos o precio.
    nombre, descripción, precio, foto y oculto son cambios permanentes que el restaurante hace desde la caja."""
    cuando = cuando or time.time()
    a = carta_estado(rid).get(pid) or {}
    marca = a.get("agotado") or 0
    if agotado is not None:
        marca = cuando if agotado else 0
    cambia = any(x is not None for x in (descripcion, precio, nombre, oculto, foto))
    _ejecutar("INSERT INTO carta_estado (restaurante, plato, agotado, descripcion, precio, actualizado, nombre, oculto, foto) "
              "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(restaurante, plato) DO UPDATE SET agotado=excluded.agotado, "
              "descripcion=excluded.descripcion, precio=excluded.precio, actualizado=excluded.actualizado, nombre=excluded.nombre, "
              "oculto=excluded.oculto, foto=excluded.foto",
              (rid, pid, marca, descripcion if descripcion is not None else a.get("descripcion", ""),
               precio if precio is not None else a.get("precio"), cuando if cambia else (a.get("actualizado") or 0),
               nombre if nombre is not None else a.get("nombre"), int(oculto) if oculto is not None else int(a.get("oculto") or 0),
               foto if foto is not None else a.get("foto")))


def platos_nuevos(rid: str) -> list:
    return [dict(f) for f in conn().execute("SELECT * FROM platos_nuevos WHERE restaurante=? ORDER BY creado", (rid,))]


def nuevo_plato(rid: str, pid: str, grupo: str, nombre: str, descripcion: str, precio: float):
    _ejecutar("INSERT INTO platos_nuevos (restaurante, id, grupo, nombre, descripcion, precio, creado) VALUES (?,?,?,?,?,?,?)",
              (rid, pid, grupo, nombre, descripcion, precio, time.time()))


# ---------- Suscripciones (cobro mensual) ----------
def suscripcion(rid: str):
    f = conn().execute("SELECT * FROM suscripciones WHERE restaurante=?", (rid,)).fetchone()
    return dict(f) if f else None


def suscripciones() -> list:
    return [dict(f) for f in conn().execute("SELECT * FROM suscripciones ORDER BY proximo_cobro")]


def guardar_suscripcion(rid: str, **campos):
    actual = suscripcion(rid)
    if actual is None:
        _ejecutar("INSERT INTO suscripciones (restaurante, creado) VALUES (?, ?)", (rid, time.time()))
    validos = {"producto", "precio", "precio_promo", "promo_meses", "prueba_dias", "activado", "proximo_cobro", "meses_pagados",
               "cancelar", "whatsapp", "contacto", "notas"}
    for k, v in campos.items():
        if k in validos and v is not None:
            _ejecutar(f"UPDATE suscripciones SET {k}=? WHERE restaurante=?", (v, rid))


def registrar_pago(rid: str, valor: int, metodo: str, referencia: str, periodo: str):
    _ejecutar("INSERT INTO pagos (restaurante, valor, metodo, referencia, periodo, creado) VALUES (?,?,?,?,?,?)",
              (rid, valor, metodo, referencia, periodo, time.time()))


def pagos(rid: str, limite: int = 24) -> list:
    return [dict(f) for f in conn().execute("SELECT * FROM pagos WHERE restaurante=? ORDER BY creado DESC LIMIT ?", (rid, limite))]


def borrar_demo(rid: str, segundos: float):
    """Los restaurantes de demostración se limpian solos: pedidos, llamadas y calificaciones de hace más de N segundos."""
    limite = time.time() - segundos
    _ejecutar("DELETE FROM pedidos WHERE restaurante=? AND creado<?", (rid, limite))
    _ejecutar("DELETE FROM llamadas WHERE restaurante=? AND creada<?", (rid, limite))
    _ejecutar("DELETE FROM resenas WHERE restaurante=? AND creada<?", (rid, limite))
    _ejecutar("DELETE FROM carta_estado WHERE restaurante=? AND MAX(agotado, IFNULL(actualizado, 0))<?", (rid, limite))
    _ejecutar("DELETE FROM platos_nuevos WHERE restaurante=? AND creado<?", (rid, limite))


def historial_dias(rid: str, dias: int = 120) -> list:
    """Lo vendido cada día (hora de Colombia), del más reciente al más antiguo."""
    return [dict(f) for f in conn().execute(
        "SELECT date(creado - 18000, 'unixepoch') AS dia, count(*) AS pedidos, COALESCE(sum(total), 0) AS ventas "
        "FROM pedidos WHERE restaurante=? AND estado!='cancelado' AND creado>=? GROUP BY dia ORDER BY dia DESC",
        (rid, time.time() - dias * 86400))]


def pedidos_dia(rid: str, dia: str) -> list:
    """Todos los pedidos de un día (AAAA-MM-DD, hora de Colombia), del primero al último."""
    return [_pedido_dict(f) for f in conn().execute(
        "SELECT * FROM pedidos WHERE restaurante=? AND date(creado - 18000, 'unixepoch')=? ORDER BY creado", (rid, dia))]


def borrar_pedidos_viejos(rid: str, segundos: float):
    """Los ejemplos no guardan datos de la gente: nombres, teléfonos y direcciones se borran solos."""
    _ejecutar("DELETE FROM pedidos WHERE restaurante=? AND creado<?", (rid, time.time() - segundos))


def cobrar_mesa(rid: str, mesa: str, metodo: str) -> dict:
    """La caja cobró la cuenta de la mesa: los pedidos desde que se abrió quedan pagados con ese método."""
    desde = mesa_abierta_desde(rid, mesa)
    filas = conn().execute("SELECT id, total FROM pedidos WHERE restaurante=? AND mesa=? AND creado>=? AND estado!='cancelado' "
                           "AND COALESCE(cobro, '')=''", (rid, mesa, desde)).fetchall()
    _ejecutar(f"UPDATE pedidos SET cobro=?, cobrado=? WHERE id IN ({','.join('?' * len(filas)) or 'NULL'})",
              (metodo, time.time(), *[f["id"] for f in filas]))
    return {"pedidos": len(filas), "total": sum(f["total"] for f in filas)}


def ventas_desde(rid: str, desde: float) -> dict:
    f = conn().execute("SELECT count(*) AS n, COALESCE(sum(total), 0) AS total, COALESCE(sum(CASE WHEN COALESCE(cobro,'')!='' "
                       "THEN total END), 0) AS cobrado FROM pedidos WHERE restaurante=? AND creado>=? AND estado!='cancelado'",
                       (rid, desde)).fetchone()
    return {"pedidos": f["n"], "ventas": f["total"], "cobrado": f["cobrado"]}


def editar_pedido(rid: str, pid: int, items: list, total: float, entrega: dict | None) -> bool:
    """El cliente cambió su domicilio. Solo se puede mientras el restaurante no lo ha empezado («nuevo»)."""
    c = _ejecutar("UPDATE pedidos SET items=?, total=?, entrega=?, cambios=COALESCE(cambios, 0)+1, editado=? "
                  "WHERE restaurante=? AND id=? AND estado='nuevo'",
                  (json.dumps(items, ensure_ascii=False), total, json.dumps(entrega, ensure_ascii=False) if entrega else "",
                   time.time(), rid, pid))
    return c.rowcount == 1


def cancelar_por_cliente(rid: str, pid: int) -> bool:
    c = _ejecutar("UPDATE pedidos SET estado='cancelado', cambios=COALESCE(cambios, 0)+1, editado=? "
                  "WHERE restaurante=? AND id=? AND estado='nuevo'", (time.time(), rid, pid))
    return c.rowcount == 1


# ---------------- Calificaciones (de 1 a 5 estrellas) ----------------
def guardar_resena(rid: str, clave: str, estrellas: int, comentario: str = "", mesa: str = "", pedido: int | None = None):
    """Una calificación por pedido o por persona en la mesa: si vuelve a calificar, se actualiza."""
    _ejecutar("INSERT INTO resenas (restaurante, clave, mesa, pedido, estrellas, comentario, creada) VALUES (?,?,?,?,?,?,?) "
              "ON CONFLICT(clave) DO UPDATE SET estrellas=excluded.estrellas, comentario=excluded.comentario, creada=excluded.creada",
              (rid, clave, mesa, pedido, estrellas, comentario[:500], time.time()))


def resenas(rid: str, limite: int = 15) -> dict:
    filas = [dict(f) for f in conn().execute("SELECT mesa, pedido, estrellas, comentario, creada FROM resenas "
                                             "WHERE restaurante=? ORDER BY creada DESC LIMIT ?", (rid, limite))]
    mes = conn().execute("SELECT count(*) AS n, avg(estrellas) AS prom FROM resenas WHERE restaurante=? AND creada>=?",
                         (rid, inicio_mes())).fetchone()
    return {"ultimas": filas, "n_mes": mes["n"], "promedio_mes": round(mes["prom"], 1) if mes["prom"] else None}


def cambiar_pedido(rid: str, pid: int, estado: str):
    _ejecutar("UPDATE pedidos SET estado=? WHERE restaurante=? AND id=?", (estado, rid, pid))


def llamar_mesero(rid: str, mesa: str, motivo: str):
    _ejecutar("INSERT INTO llamadas (restaurante, mesa, motivo, creada) VALUES (?,?,?,?)",
              (rid, mesa, motivo, time.time()))


def llamadas(rid: str) -> list:
    return [dict(f) for f in conn().execute(
        "SELECT * FROM llamadas WHERE restaurante=? AND atendida=0 ORDER BY id DESC LIMIT 30", (rid,))]


def atender_llamada(rid: str, lid: int):
    _ejecutar("UPDATE llamadas SET atendida=1 WHERE restaurante=? AND id=?", (rid, lid))
