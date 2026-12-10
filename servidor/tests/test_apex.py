"""Orbes de negocios (Apex Play) con el motor económico de Axtra: mesas, turnos de voz, herramientas,
frases grabadas, costo en pesos, respaldo y panel."""
import base64
import copy
import json
import os
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from servidor.apex import app as apex_app, carta, cobros, config, db, orbe

ORIGEN = {"Origin": "https://api.axtra.chat"}
PIN = {"X-Apex-Pin": "4321"}
WEBM = b"\x1aE\xdf\xa3" + b"\x00" * 3000


class Resp:
    def __init__(self, datos=None, contenido=b"", headers=None, status=200):
        self.datos, self.content, self.headers, self.status_code = datos, contenido, headers or {}, status
        self.text = json.dumps(datos) if datos is not None else ""

    def json(self):
        return self.datos


class AxtraFalso:
    """Simula la ranura de Axtra: oído, cerebro (con un guion de respuestas) y voz."""

    def __init__(self):
        self.oido = "quiero un ajiaco"
        self.guion = []          # mensajes que devolverá el cerebro, en orden
        self.llamadas = []
        self.caido = False

    def __call__(self, ruta, **kw):
        self.llamadas.append((ruta, copy.deepcopy(kw.get("json"))))
        if self.caido:
            raise orbe.SinRanura("Axtra caído")
        if ruta == "/pin":
            return Resp({"ok": kw["json"]["pin"] == "4321"})
        if ruta == "/cobro":
            return Resp({"nequi": "3001112233", "titular": "Apex Corporation", "enlace": "", "whatsapp": "573001112233"})
        if ruta == "/oido":
            return Resp({"texto": self.oido, "segundos": 2.5, "proveedor": "groq"})
        if ruta == "/pensar":
            m = self.guion.pop(0) if self.guion else {"role": "assistant", "content": "Con gusto.", "tool_calls": []}
            if m == "falla":
                raise orbe.SinRanura("el cerebro no respondió")
            return Resp({"mensaje": m, "uso": {"entrada": 3000, "salida": 60}, "proveedor": "groq"})
        if ruta == "/voz":
            prov = "edge" if kw["json"].get("axtra") else "google"            # la voz de Axtra es la gratis
            return Resp(contenido=b"ID3" + kw["json"]["texto"].encode(), headers={"X-Proveedor": prov,
                                                                               "X-Caracteres": str(len(kw["json"]["texto"]))})
        raise AssertionError(ruta)


def herramienta(nombre, args=None, i="1"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"call_{i}", "type": "function", "function": {"name": nombre, "arguments": json.dumps(args or {})}}]}


def texto(t):
    return {"role": "assistant", "content": t, "tool_calls": []}


@pytest.fixture
def axtra(monkeypatch):
    falso = AxtraFalso()
    monkeypatch.setattr(orbe, "_ranura", falso)
    return falso


def hora(h, m=0, dia=7):
    return datetime(2030, 1, dia, h, m, tzinfo=carta.COLOMBIA)


@pytest.fixture(autouse=True)
def hora_fija(monkeypatch):
    """La carta depende de la hora: las pruebas corren a las 11:30 a. m. de Colombia (desayunos y almuerzo abiertos)."""
    monkeypatch.setattr(carta, "ahora", lambda: hora(11, 30))


@pytest.fixture
def c(axtra, monkeypatch):
    original = config.restaurante
    monkeypatch.setattr(config, "restaurante", lambda rid: {**original(rid), "ejemplo": False} if original(rid) else None)
    con = db.conn()
    for t in ("mesas", "sesiones", "pedidos", "llamadas", "consumos", "carta_estado", "platos_nuevos", "suscripciones", "pagos"):
        con.execute(f"DELETE FROM {t}")
    con.commit()
    for f in config.AUDIO_DIR.glob("*.mp3"):
        f.unlink()
    apex_app._cubos.clear()
    return TestClient(apex_app.app)


def abrir(c, mesa="1", abierta=True):
    assert c.post("/v1/panel/demo/mesa", json={"mesa": mesa, "abierta": abierta}, headers=PIN).status_code == 200


def sesion(c, mesa="1", **extra):
    return c.post("/v1/sesion", json={"restaurante": "demo", "mesa": mesa, **extra}, headers=ORIGEN)


def turno(c, s, audio=WEBM):
    return c.post("/v1/turno", content=audio, headers={**ORIGEN, "Content-Type": "audio/webm",
                                                       "X-Apex-Sesion": s["sesion"], "X-Apex-Secreto": s["secreto"]})


def accion(c, s, tipo, **extra):
    return c.post("/v1/accion", json={"sesion": s["sesion"], "secreto": s["secreto"], "tipo": tipo, **extra}, headers=ORIGEN)


@pytest.fixture
def mesas_con_llave(monkeypatch):
    """Un restaurante normal: las mesas las abre el mesero (el demo las tiene siempre abiertas)."""
    original = config.restaurante
    monkeypatch.setattr(config, "restaurante", lambda rid: {**original(rid), "mesas_siempre_abiertas": False} if original(rid) else None)


def test_mesa_cerrada_no_da_sesion(c, mesas_con_llave):
    r = sesion(c)
    assert r.status_code == 403 and "cerrada" in r.json()["error"]


def test_demo_tiene_mesas_siempre_abiertas(c):
    assert sesion(c, "7").status_code == 200


def test_sesion_trae_frases_grabadas(c):
    abrir(c)
    s = sesion(c).json()
    assert s["frases"]["saludo"].startswith("/v1/frase/demo/saludo?") and not s["sin_voz"]
    assert "token" not in s and "clave" not in json.dumps(s)        # la puerta no tiene ninguna llave


def test_frase_fija_se_genera_una_vez(c, axtra):
    a = c.get("/v1/frase/demo/eleccion")
    b = c.get("/v1/frase/demo/eleccion")
    assert a.content == b.content == "ID3Listo, quedó en su pedido. ¿Algo más?".encode()
    assert [x for x, _ in axtra.llamadas].count("/voz") == 1        # la segunda vez sale del caché: gratis
    assert c.get("/v1/frase/demo/inventada").status_code == 404


def test_origen_no_permitido(c):
    abrir(c)
    r = c.post("/v1/sesion", json={"restaurante": "demo", "mesa": "1"}, headers={"Origin": "https://malo.com"})
    assert r.status_code == 403
    pre = c.options("/v1/turno", headers={"Origin": "https://malo.com", "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 403
    ok = c.options("/v1/turno", headers={**ORIGEN, "Access-Control-Request-Method": "POST"})
    assert ok.status_code == 204 and "X-Apex-Sesion" in ok.headers["access-control-allow-headers"]


def test_varias_personas_por_mesa_y_retomar(c):
    abrir(c)
    s1 = sesion(c).json()
    s2 = sesion(c).json()                               # otra persona de la mesa escanea el mismo QR con su celular
    assert s1["persona"] == 1 and s2["persona"] == 2 and s1["sesion"] != s2["sesion"]
    otra = sesion(c, anterior={"sesion": s1["sesion"], "secreto": s1["secreto"]}).json()
    assert otra["sesion"] == s1["sesion"] and otra["retomada"] and otra["persona"] == 1     # el mismo celular sigue donde iba
    falsa = sesion(c, anterior={"sesion": s1["sesion"], "secreto": "inventado"}).json()
    assert falsa["sesion"] != s1["sesion"] and falsa["persona"] == 3                        # sin el secreto no se roba la conversación


def test_la_mesa_suma_los_pedidos_de_cada_persona(c, monkeypatch):
    abrir(c, "3")
    a, b = sesion(c, "3").json(), sesion(c, "3").json()
    accion(c, a, "pedir", plato_id="ajiaco"); accion(c, b, "pedir", plato_id="bandeja")
    assert accion(c, a, "ver").json()["pedido"]["platos"] == [{"id": "ajiaco", "plato": "Ajiaco santafereño", "cantidad": 1}]  # cada carrito es propio
    for quien, numero in ((a, 1), (b, 2)):
        r = accion(c, quien, "confirmar").json()
        if r.get("oferta"):                              # el orbe ofrece una vez la oferta del día; se dice que no
            r = accion(c, quien, "confirmar").json()
        assert r["pedido"]["persona"] == numero
    mesa = accion(c, b, "mesa").json()
    assert [p["persona"] for p in mesa["pedidos"]] == [1, 2] and mesa["total_numero"] == 32000 + 38000 and mesa["personas"] == 2
    panel = c.get("/v1/panel/demo", headers=PIN).json()
    assert {p["persona"] for p in panel["pedidos"] if p["mesa"] == "3"} == {1, 2}
    assert next(m for m in panel["mesas"] if m["mesa"] == "3")["personas"] == 2
    abrir(c, "3", False); abrir(c, "3")                 # nuevos clientes en la mesa: empiezan de cero
    nueva = sesion(c, "3").json()
    assert nueva["persona"] == 1 and accion(c, nueva, "mesa").json()["pedidos"] == []
    monkeypatch.setitem(config.TOPES_POR_DEFECTO, "personas_por_mesa", 1)
    monkeypatch.setattr(config, "restaurante", lambda rid, _orig=config.restaurante: {**_orig(rid), "topes": {**_orig(rid)["topes"], "personas_por_mesa": 1}})
    assert sesion(c, "3").status_code == 409            # tope de personas conectadas en una mesa


@pytest.fixture
def sin_rapido(monkeypatch):
    """El demo responde rápido al pedir (sin volver a pensar); estas pruebas revisan el camino en que sí piensa."""
    antes = config.restaurante
    monkeypatch.setattr(config, "restaurante", lambda rid: {**antes(rid), "experimentos": {}} if antes(rid) else None)


def test_turno_completo_con_herramientas(c, axtra, sin_rapido):
    abrir(c, "2")
    s = sesion(c, "2").json()
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), texto("Excelente, un ajiaco santafereño.")]
    r = turno(c, s).json()
    assert base64.b64decode(r["audio"]) == "ID3Excelente, un ajiaco santafereño.".encode()
    assert r["pedido"]["platos"] == [{"id": "ajiaco", "plato": "Ajiaco santafereño", "cantidad": 1}]
    # El cerebro recibió el menú, las reglas y las herramientas; y la respuesta de la herramienta
    pensar = [j for ruta, j in axtra.llamadas if ruta == "/pensar"]
    assert "Bandeja paisa" in pensar[0]["sistema"] and "38 mil pesos" in pensar[0]["sistema"]
    assert {h["function"]["name"] for h in pensar[0]["herramientas"]} >= {"agregar_plato", "confirmar_pedido", "llamar_mesero"}
    assert pensar[1]["mensajes"][-1]["role"] == "tool" and "Ajiaco" in pensar[1]["mensajes"][-1]["content"]


def test_botones_pedir_y_confirmar_por_voz(c, axtra):
    abrir(c, "3")
    s = sesion(c, "3").json()
    r = accion(c, s, "pedir", plato_id="bandeja", cantidad=2).json()
    assert r["frase"].startswith("/v1/frase/demo/sugerir?") and r["sugerir"] == "limonada" and r["pedido"]["total_numero"] == 76000
    assert "limonada" in r["texto"]
    assert not [x for x, _ in axtra.llamadas if x == "/pensar"]      # la sugerencia es una frase grabada: no gasta cerebro
    axtra.guion = [texto("Su pedido: dos bandejas paisas, 76 mil pesos. ¿Lo confirma?")]
    r = accion(c, s, "pedir_todo").json()
    assert b"Lo confirma" in base64.b64decode(r["audio"])
    axtra.oido = "sí, confírmelo"
    axtra.guion = [herramienta("confirmar_pedido"), texto("Fue un placer atenderlo, si tiene alguna duda indíqueme.")]
    r = turno(c, s).json()
    assert r["despedida"] is True and r["pedido"]["pedido_numero"]
    p = c.get("/v1/panel/demo", headers=PIN).json()
    assert p["pedidos"][0]["mesa"] == "3" and p["pedidos"][0]["total"] == 76000
    assert p["uso_mes"]["pedidos"] == 1 and p["uso_mes"]["ventas"] == 76000


def test_pedir_todo_vacio_y_plato_inexistente(c):
    abrir(c)
    s = sesion(c).json()
    assert accion(c, s, "pedir_todo").json()["frase"].startswith("/v1/frase/demo/vacio?")
    assert accion(c, s, "pedir", plato_id="pizza").status_code == 409


def test_no_entendio_pide_repetir_sin_gastar_cerebro(c, axtra):
    abrir(c)
    s = sesion(c).json()
    axtra.oido = " . "
    assert turno(c, s).json()["frase"].startswith("/v1/frase/demo/repetir?")
    assert "/pensar" not in [x for x, _ in axtra.llamadas]


def test_precio_segun_tipo_de_voz():
    assert orbe.precio_voz("google", "es-US-Chirp3-HD-Charon") == 30.0
    assert orbe.precio_voz("google", "es-US-Neural2-B") == 16.0
    assert orbe.precio_voz("google", "es-US-Standard-A") == 4.0
    assert orbe.precio_voz("edge", "x") == 0.0


def test_costo_en_pesos(c):
    abrir(c)
    s = sesion(c).json()
    turno(c, s)
    gasto = db.uso_mes("demo")["gasto_por_pieza"]
    assert gasto["oido"] == pytest.approx(10 / 3600 * 0.111 * 4000, abs=0.01)         # mínimo 10 s (whisper-large-v3)
    assert gasto["cerebro"] == pytest.approx((3000 * 0.075 + 60 * 0.30) / 1e6 * 4000, abs=0.01)
    assert gasto["voz"] == 0                                             # la voz de Axtra no cuesta
    assert db.gasto_mes("demo") < 5                    # un turno cuesta unos pocos pesos


def test_tope_del_mes_usa_solo_frases_y_mesero(c, axtra, monkeypatch):
    abrir(c)
    s = sesion(c).json()
    r = config.restaurante("demo")
    monkeypatch.setattr(config, "restaurante", lambda rid: {**r, "topes": {**r["topes"], "tope_cop_mes": 0}})
    res = turno(c, s).json()
    assert res["sin_voz"] and res["frase"].startswith("/v1/frase/demo/sin_voz?")
    assert "/oido" not in [x for x, _ in axtra.llamadas]   # no gasta nada más
    assert accion(c, s, "mesero").json()["frase"].startswith("/v1/frase/demo/mesero?")


def test_si_axtra_falla_respaldo_y_mesero(c, axtra):
    abrir(c)
    s = sesion(c).json()
    axtra.caido = True
    res = turno(c, s).json()
    assert res["sin_voz"] is True
    assert accion(c, s, "mesero").status_code == 200                     # el mesero siempre se puede llamar
    axtra.caido = False
    assert c.get("/v1/panel/demo", headers=PIN).json()["llamadas"][0]["mesa"] == "1"


def test_cerrar_mesa_corta_la_conversacion(c):
    abrir(c, "4")
    s = sesion(c, "4").json()
    abrir(c, "4", abierta=False)
    assert turno(c, s).status_code == 410


def test_secreto_falso(c):
    abrir(c)
    s = sesion(c).json()
    assert turno(c, {**s, "secreto": "x" * 20}).status_code == 401


def test_vigilante_cierra_sesiones_quietas(c):
    abrir(c, "5")
    s = sesion(c, "5").json()
    con = db.conn()
    con.execute("UPDATE sesiones SET actividad = actividad - 600"); con.commit()
    apex_app.revisar_sesiones()
    assert db.sesion(s["sesion"])["motivo_fin"] == "sin actividad"


def test_panel_pin_lo_guarda_axtra(c, axtra):
    assert c.get("/v1/panel/demo").status_code == 401
    assert c.get("/v1/panel/demo", headers={"X-Apex-Pin": "0000"}).status_code == 401
    assert ("/pin", {"restaurante": "demo", "pin": "0000"}) in axtra.llamadas


def test_pin_bloqueado_tras_muchos_intentos(c):
    for _ in range(8):
        c.get("/v1/panel/demo", headers={"X-Apex-Pin": "1111"})
    assert c.get("/v1/panel/demo", headers=PIN).status_code == 429      # ni el correcto pasa durante el bloqueo


def test_limite_de_peticiones(c):
    abrir(c)
    assert 429 in [sesion(c).status_code for _ in range(8)]


def test_historial_no_parte_herramientas():
    msgs = [{"role": "user", "content": "x"}] + [herramienta("ver_pedido"), {"role": "tool", "tool_call_id": "call_1", "content": "{}"},
                                                 texto("ok"), {"role": "user", "content": "y"}] * 8
    abrir_db = db.conn()
    abrir_db.execute("INSERT OR REPLACE INTO sesiones (id, secreto, restaurante, mesa, creada) VALUES ('h','s','demo','1',0)")
    abrir_db.commit()
    db.guardar_historial("h", msgs)
    guardado = db.historial("h")
    assert guardado[0]["role"] == "user" and len(guardado) <= 24


def test_menu_y_paginas(c):
    m = c.get("/v1/menu/demo").json()
    assert m["nombre"] == "Su restaurante" and len(m["menu"]) == 27 and "personalidad" not in m
    assert next(p for p in m["menu"] if p["id"] == "torta")["antes"] == 19000
    assert c.get("/demo").status_code == 200 and c.get("/panel").status_code == 200
    assert c.get("/web/apex-voz.js").status_code == 200
    assert c.get("/qr").status_code == 200 and c.get("/web/qrcode.js").status_code == 200
    assert c.get("/v1/mesas/demo").json()["mesas"][0] == "1"
    assert c.get("/", follow_redirects=False).headers["location"] == "/demo"


def test_botones_quitar_oferta_y_enviar_sin_cerebro(c, axtra):
    s = sesion(c, "4").json()
    accion(c, s, "pedir", plato_id="ajiaco")                          # sugiere la limonada (una sola vez)
    assert accion(c, s, "pedir", plato_id="omelet").json()["frase"].startswith("/v1/frase/demo/eleccion?")
    r = accion(c, s, "quitar", plato_id="omelet").json()               # se equivocó: lo quita
    assert r["frase"].startswith("/v1/frase/demo/quitado?") and [p["id"] for p in r["pedido"]["platos"]] == ["ajiaco"]
    r = accion(c, s, "confirmar").json()                                # antes de enviar ofrece el postre
    assert r["frase"].startswith("/v1/frase/demo/oferta?") and r["oferta"] == "torta" and not r.get("despedida")
    r = accion(c, s, "confirmar").json()                                # «No, enviar así»: no insiste
    assert r["frase"].startswith("/v1/frase/demo/enviado?") and r["despedida"] is True and r["pedido"]["pedido_numero"]
    assert not [x for x, _ in axtra.llamadas if x == "/pensar"]
    assert c.get("/v1/panel/demo", headers=PIN).json()["pedidos"][0]["total"] == 32000


def test_oferta_aceptada_se_suma_al_pedido(c):
    s = sesion(c, "5").json()
    accion(c, s, "pedir", plato_id="limonada")
    assert accion(c, s, "confirmar").json()["oferta"] == "torta"
    r = accion(c, s, "confirmar", plato_id="torta").json()             # «Sí, agregarlo»
    assert r["despedida"] and r["pedido"]["total_numero"] == 12000 + 14000


def test_modo_ejemplo_sin_mesas_y_muchas_personas_a_la_vez(axtra):
    """El modelo de ejemplo: un solo link, sin mesas; cada persona tiene su conversación."""
    apex_app._cubos.clear()
    cli = TestClient(apex_app.app)
    a = cli.post("/v1/sesion", json={"restaurante": "demo", "mesa": "ejemplo"}, headers=ORIGEN).json()
    b = cli.post("/v1/sesion", json={"restaurante": "demo", "mesa": "ejemplo"}, headers=ORIGEN).json()
    assert a["ejemplo"] and a["sesion"] != b["sesion"]
    accion(cli, a, "pedir", plato_id="omelet")
    accion(cli, a, "confirmar")
    assert accion(cli, a, "confirmar").json()["pedido"]["pedido_numero"]
    assert accion(cli, b, "pedir_todo").json()["frase"].startswith("/v1/frase/demo/vacio?")     # el pedido de A no se mezcla con B


def test_paginas_sin_cache_y_aguantan_peticiones_raras(c):
    r = c.get("/demo", headers={"Range": "bytes=abc"})                   # una vista previa de enlace rara
    assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
    assert c.get("/web/apex-voz.js").headers["cache-control"] == "no-cache"
    assert "apex-voz.js?v=" in r.text
    assert c.get("/qr", headers={"Range": "bytes=abc"}).status_code == 200


def llamadas(*pares):
    """Un mensaje del cerebro con varias herramientas a la vez."""
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(pares)]}


def _platos(c):
    return {p["plato"]: p["cantidad"] for p in c}


def test_el_orbe_no_agrega_lo_que_el_cliente_no_pidio(c, axtra):
    s = sesion(c, "1").json()
    axtra.oido = "quiero un ajiaco"
    # El cerebro se equivoca: agrega el ajiaco dos veces, con cantidad 3, y una limonada que nadie pidió
    axtra.guion = [llamadas(("agregar_plato", {"plato_id": "ajiaco", "cantidad": 3}), ("agregar_plato", {"plato_id": "ajiaco"}),
                            ("agregar_plato", {"plato_id": "limonada"})), texto("Listo, un ajiaco.")]
    r = turno(c, s).json()
    assert _platos(r["pedido"]["platos"]) == {"Ajiaco santafereño": 1}


def test_la_cantidad_es_la_que_dijo_el_cliente(c, axtra):
    s = sesion(c, "1").json()
    axtra.oido = "me trae dos ajiacos y una limonada de coco"
    axtra.guion = [llamadas(("agregar_plato", {"plato_id": "ajiaco"}), ("agregar_plato", {"plato_id": "limonada", "cantidad": 2})),
                   texto("Con gusto.")]
    assert _platos(turno(c, s).json()["pedido"]["platos"]) == {"Ajiaco santafereño": 2, "Limonada de coco": 1}


def test_si_a_la_sugerencia_si_agrega_y_no_no(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="bandeja")                       # el orbe sugirió la limonada
    axtra.oido = "no gracias"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "limonada"}), texto("Listo.")]
    assert _platos(turno(c, s).json()["pedido"]["platos"]) == {"Bandeja paisa": 1}
    s2 = sesion(c, "2").json()
    accion(c, s2, "pedir", plato_id="bandeja")
    axtra.oido = "sí, por favor"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "limonada"}), texto("Listo.")]
    assert _platos(turno(c, s2).json()["pedido"]["platos"]) == {"Bandeja paisa": 1, "Limonada de coco": 1}


def test_confirmar_por_voz_trae_la_factura_completa(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="ajiaco")
    accion(c, s, "pedir", plato_id="limonada")
    axtra.oido = "sí, confírmelo"
    # Tras confirmar, el cerebro mira el carrito (ya vacío): la factura debe ser la del pedido enviado
    axtra.guion = [herramienta("confirmar_pedido"), herramienta("ver_pedido", i="2"), texto("¡Listo!")]
    r = turno(c, s).json()
    assert r["pedido"]["pedido_numero"] and r["pedido"]["total_numero"] == 44000
    assert _platos(r["pedido"]["platos"]) == {"Ajiaco santafereño": 1, "Limonada de coco": 1}


def test_carta_y_frases_en_otro_idioma(c):
    m = c.get("/v1/menu/demo?idioma=en").json()
    assert m["idioma"] == "en" and {i["codigo"] for i in m["idiomas"]} == {"es", "en", "fr", "pt", "de", "ru", "ja"}
    assert next(p for p in m["menu"] if p["id"] == "limonada")["nombre"] == "Coconut lemonade"
    s = c.post("/v1/sesion", json={"restaurante": "demo", "mesa": "1", "idioma": "ja"}, headers=ORIGEN).json()
    assert s["frases"]["saludo"].endswith("&idioma=ja") and "オーブ" in s["saludo"]
    r = accion(c, s, "pedir", plato_id="bandeja").json()
    assert "ココナッツ" in r["texto"] and r["frase"].endswith("&idioma=ja")
    assert "いらっしゃいませ".encode() in c.get(s["frases"]["saludo"]).content       # la voz falsa repite el texto


def test_cambiar_idioma_en_la_conversacion(c, axtra):
    s = sesion(c, "1").json()
    r = c.post("/v1/idioma", json={**{k: s[k] for k in ("sesion", "secreto")}, "idioma": "en"}, headers=ORIGEN).json()
    assert "welcome" in r["saludo"]
    axtra.oido = "two ajiacos please"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), texto("Two ajiacos.")]
    t = turno(c, s).json()
    assert _platos(t["pedido"]["platos"]) == {"Ajiaco santafereño": 2}
    pensar = [j for ruta, j in axtra.llamadas if ruta == "/pensar"][-1]
    assert "Habla SIEMPRE en English" in pensar["sistema"] and "Coconut lemonade (Limonada de coco)" in pensar["sistema"]
    oido = [kw for ruta, kw in axtra.llamadas if ruta == "/oido"]
    assert c.post("/v1/idioma", json={**{k: s[k] for k in ("sesion", "secreto")}, "idioma": "xx"}, headers=ORIGEN).status_code == 404


def test_el_oido_recibe_idioma_y_nombres_de_los_platos(c, axtra, monkeypatch):
    vistos = []
    original = orbe._ranura
    monkeypatch.setattr(orbe, "_ranura", lambda ruta, **kw: (vistos.append((ruta, kw.get("params"))), original(ruta, **kw))[1])
    s = c.post("/v1/sesion", json={"restaurante": "demo", "mesa": "1", "idioma": "de"}, headers=ORIGEN).json()
    turno(c, s)
    params = next(p for ruta, p in vistos if ruta == "/oido")
    assert params["idioma"] == "de" and "Kokos-Limonade" in params["pista"] and "Bandeja paisa" in params["pista"]


def test_control_de_pedidos_en_japones_y_ruso(c, axtra):
    s = c.post("/v1/sesion", json={"restaurante": "demo", "mesa": "1", "idioma": "ja"}, headers=ORIGEN).json()
    axtra.oido = "アヒアコを二つください"
    axtra.guion = [llamadas(("agregar_plato", {"plato_id": "ajiaco"}), ("agregar_plato", {"plato_id": "torta"})), texto("はい")]
    assert _platos(turno(c, s).json()["pedido"]["platos"]) == {"アヒアコ": 2}
    s2 = c.post("/v1/sesion", json={"restaurante": "demo", "mesa": "2", "idioma": "ru"}, headers=ORIGEN).json()
    accion(c, s2, "pedir", plato_id="omelet")                         # el orbe ofrece el лимонад
    axtra.oido = "да, пожалуйста"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "limonada"}), texto("Хорошо.")]
    assert _platos(turno(c, s2).json()["pedido"]["platos"]) == {"Омлет ранчеро": 1, "Кокосовый лимонад": 1}


def test_muestras_de_voz_para_escoger(c, axtra):
    voces = c.get("/v1/voces").json()
    assert any(v["voz"] == "es-CO-SalomeNeural" for v in voces)
    a = c.get("/v1/muestra/demo?voz=es-MX-DaliaNeural&velocidad=1.08")
    assert a.status_code == 200 and a.content.startswith(b"ID3")
    pedido = [kw for ruta, kw in axtra.llamadas if ruta == "/voz"][-1]
    assert pedido["voz_edge"] == "es-MX-DaliaNeural" and pedido["voz_google"] == "" and pedido["velocidad"] == 1.08
    assert c.get("/v1/muestra/demo?voz=cualquier-cosa").status_code == 404
    assert c.get("/voces").status_code == 200



def test_la_frase_cambia_de_direccion_si_cambia_la_voz(c, monkeypatch):
    antes = sesion(c, "1").json()["frases"]["saludo"]
    original = config.restaurante
    monkeypatch.setattr(config, "restaurante", lambda rid: {**original(rid), "voz": {"edge": "es-MX-DaliaNeural"}})
    apex_app._cubos.clear()
    despues = sesion(c, "2").json()["frases"]["saludo"]
    assert antes != despues and despues.startswith("/v1/frase/demo/saludo?v=")



def test_si_el_cerebro_falla_despues_de_agregar_no_dice_que_fallo(c, axtra, sin_rapido):
    """Lo que vio Felipe: «el sistema de voz está fallando», pero los platos sí quedaban agregados."""
    s = sesion(c, "1").json()
    axtra.oido = "dos ajiacos"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), "falla"]
    r = turno(c, s).json()
    assert not r.get("sin_voz") and r["texto"] == "Anotado: 2 Ajiacos santafereños. ¿Desea algo más?" and r["audio"]
    assert _platos(r["pedido"]["platos"]) == {"Ajiaco santafereño": 2}        # la pantalla ve lo que de verdad se agregó


def test_si_tambien_falla_la_voz_dice_la_frase_grabada_y_no_que_el_sistema_fallo(c, axtra, monkeypatch, sin_rapido):
    s = sesion(c, "1").json()
    axtra.oido = "un ajiaco"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), "falla"]
    monkeypatch.setattr(apex_app.orbe, "voz", lambda *a, **k: (_ for _ in ()).throw(apex_app.orbe.SinRanura("voz caída")))
    r = turno(c, s).json()
    assert not r.get("sin_voz") and r["frase"].startswith("/v1/frase/demo/eleccion?")


def test_anotado_dice_lo_que_quedo_en_cada_idioma():
    es = config.localizar(config.restaurante("demo"), "es")
    assert orbe.anotado(es, [{"accion": "agregar", "plato": "Limonada de coco", "cantidad": 2},
                             {"accion": "agregar", "plato": "Torta de chocolate", "cantidad": 1}]) == \
        "Anotado: 2 Limonadas de coco y Torta de chocolate. ¿Desea algo más?"
    assert orbe.anotado(es, [{"accion": "agregar", "plato": "Bandeja paisa", "cantidad": 3, "nota": "sin chicharrón"}]) == \
        "Anotado: 3 Bandejas paisas con su cambio para la cocina. ¿Desea algo más?"
    en = config.localizar(config.restaurante("demo"), "en")
    assert orbe.anotado(en, [{"accion": "agregar", "plato": "Coconut lemonade", "cantidad": 2},
                             {"accion": "agregar", "plato": "Chocolate cake", "cantidad": 1}]) == "Got it: 2 Coconut lemonades and Chocolate cake. Anything else?"
    assert orbe.anotado(en, [{"accion": "quitar", "plato": "Chocolate cake"}]) == "Done, I removed Chocolate cake from your order. Anything else?"
    fr = config.localizar(config.restaurante("demo"), "fr")
    assert orbe.anotado(fr, [{"accion": "agregar", "plato": "Limonade à la noix de coco", "cantidad": 2}]).startswith("C'est noté : 2 Limonades à la")
    assert orbe.anotado(es, []) == ""


def test_si_falla_todo_igual_manda_el_pedido_real(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="omelet")
    axtra.guion = ["falla"]
    r = turno(c, s).json()
    assert r["sin_voz"] and _platos(r["pedido"]["platos"]) == {"Omelet ranchero": 1}
    v = accion(c, s, "ver").json()
    assert v["audio"] is None and v["frase"] is None and _platos(v["pedido"]["platos"]) == {"Omelet ranchero": 1}



def test_el_orbe_usa_la_voz_de_axtra(c, axtra):
    c.get("/v1/frase/demo/saludo")
    pedido = [kw for ruta, kw in axtra.llamadas if ruta == "/voz"][-1]
    assert pedido["axtra"] is True and pedido["idioma"] == "es"         # la misma voz de Axtra
    c.get("/v1/muestra/demo?voz=es-MX-DaliaNeural&tono=18")
    assert [kw for ruta, kw in axtra.llamadas if ruta == "/voz"][-1]["tono"] == "+18Hz"


def test_el_orbe_no_dice_precios(c, axtra):
    s = sesion(c, "1").json()
    turno(c, s)
    sistema = [j for ruta, j in axtra.llamadas if ruta == "/pensar"][0]["sistema"]
    assert "NO digas precios ni totales" in sistema and "sin precios" in sistema
    r = accion(c, s, "pedir", plato_id="ajiaco")
    o = accion(c, s, "confirmar").json()
    assert o["oferta"] == "torta" and not any(ch.isdigit() for ch in o["texto"])



def test_la_carta_trae_fotos_sin_3d(c):
    m = c.get("/v1/menu/demo").json()
    torta = next(p for p in m["menu"] if p["id"] == "torta")
    assert torta["nombre"] == "Torta de chocolate" and torta["foto"] == "/web/fotos/torta.jpg"
    assert all("modelo3d" not in p for p in m["menu"])                                  # el producto ya no usa 3D
    assert c.get("/web/modelos/torta.glb").status_code == 404
    for pagina in ("/demo", "/domicilios"):
        assert "model-viewer" not in c.get(pagina).text


def test_sitio_de_la_empresa(c):
    r = c.get("/sitio")
    assert r.status_code == 200 and "Apex Corporation" in r.text and "/web/sitio/sitio.js" in r.text
    assert c.get("/", headers={"host": "apex.axtra.chat"}).text == r.text            # el subdominio apex.* abre el sitio
    assert c.get("/", follow_redirects=False).headers["location"] == "/demo"           # el resto sigue yendo a la demo
    guion = c.get("/web/sitio/voz/guion.json").json()
    assert [g["id"] for g in guion][0] == "bienvenida" and {"es", "en", "pt"} <= set(guion[0]["frases"])
    assert [g["id"] for g in guion][-2:] == ["precios", "contacto"]
    todo = " ".join(f["txt"] for g in guion for fs in g["frases"].values() for f in fs) + r.text
    assert "3D" not in todo and "realidad aumentada" not in todo and "automáticamente" not in todo   # nada que no hacemos
    js = c.get("/web/sitio/sitio.js").text
    for viejo in ("5 a 7", "5 to 7", "Instalación remota", "Remote installation", "Instalação remota", "verificación de pagos"):
        assert viejo not in r.text and viejo not in js, viejo                  # ya no se cobra ni se demora la instalación
    assert "$150.000" in r.text and "$120.000" in r.text and "Primer mes gratis" in r.text and "permanencia" in r.text
    for g in guion:
        for frases in g["frases"].values():
            for f in frases:
                assert c.get(f["src"]).status_code == 200 and f["dur"] > 0


def test_video_del_sitio_con_la_voz_de_apex(c, axtra):
    r = c.post("/v1/sitio/video", json={"idioma": "es", "nombre": "El Fogón <b>de</b> Rosa", "ciudad": "Cali", "plato": "Sancocho{}"})
    assert r.status_code == 200
    lineas = r.json()["lineas"]
    assert [l["escena"] for l in lineas] == ["apertura", "mesa", "saludo", "carta", "cocina", "cierre"]
    assert lineas[0]["txt"] == "Una noche cualquiera en El Fogón b de b Rosa, en Cali."       # sin marcas ni símbolos
    assert lineas[3]["txt"].startswith("Hoy le recomiendo Sancocho.")
    voces = [kw for ruta, kw in axtra.llamadas if ruta == "/voz"]
    assert len(voces) == 6 and {v["voz_edge"] for v in voces} == {"es-CO-GonzaloNeural"} and not voces[0]["voz_google"]
    audio = c.get(lineas[2]["src"])
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg" and "Bienvenido a El Fogón".encode() in audio.content
    assert c.get("/v1/sitio/voz/../../config").status_code == 404 and c.get("/v1/sitio/voz/" + "z" * 24).status_code == 404
    en = c.post("/v1/sitio/video", json={"idioma": "en", "nombre": "Casa Rosa"}).json()["lineas"]
    assert en[0]["txt"] == "One night at Casa Rosa." and en[3]["txt"].startswith("Today I recommend the house special")
    assert c.post("/v1/sitio/video", json={"idioma": "fr", "nombre": "x"}).status_code == 422


def test_video_del_sitio_sin_voz_y_con_limite(c, axtra):
    axtra.caido = True
    assert c.post("/v1/sitio/video", json={"nombre": "La Fogata"}).status_code == 503       # el sitio usa la voz grabada genérica
    axtra.caido = False
    codigos = [c.post("/v1/sitio/video", json={"nombre": f"R{i}"}).status_code for i in range(6)]
    assert codigos[-1] == 429                                                                   # 6 videos cada 10 minutos por visitante


def test_frances(c):
    abrir(c, "5")
    m = c.get("/v1/menu/demo?idioma=fr").json()
    assert m["idioma"] == "fr" and any(p["nombre"] == "Limonade à la noix de coco" for p in m["menu"])
    s = sesion(c, "5", idioma="fr").json()
    assert s["saludo"].startswith("Bonjour")
    assert orbe._dijo_si("oui, d'accord") and not orbe._dijo_si("non merci")


def test_turistas_y_alergias(c, axtra):
    abrir(c, "6")
    s = sesion(c, "6").json()
    sistema = orbe.instrucciones(config.localizar(config.restaurante("demo"), ""), "6")
    assert "qué es: El plato más típico de Antioquia" in sistema and "MUCHOS CLIENTES SON TURISTAS" in sistema
    assert "Nunca digas que un plato es seguro" in sistema and "picante: pica poco" in sistema
    # El cliente avisa de una alergia: llega un mesero a confirmar y la alerta viaja con el pedido a la cocina
    axtra.oido = "Soy alérgico al maní, ¿la bandeja paisa tiene maní?"
    axtra.guion = [texto("Según la carta no lleva maní; el mesero lo confirma con la cocina.")]
    turno(c, s)
    llamadas = c.get("/v1/panel/demo", headers=PIN).json()["llamadas"]
    assert any(l["mesa"] == "6" and "maní" in l["motivo"] for l in llamadas)
    axtra.oido = "Yo soy alérgico al maní, de verdad"
    axtra.guion = [texto("Entendido.")]
    turno(c, s)                                           # la segunda vez no vuelve a llamar al mesero
    assert sum("maní" in l["motivo"] for l in c.get("/v1/panel/demo", headers=PIN).json()["llamadas"]) == 1
    accion(c, s, "pedir", plato_id="bandeja")
    r = accion(c, s, "confirmar").json()
    if r.get("oferta"):
        r = accion(c, s, "confirmar").json()
    pedido = next(p for p in c.get("/v1/panel/demo", headers=PIN).json()["pedidos"] if p["mesa"] == "6")
    assert "maní" in pedido["alerta"]
    assert orbe.menciona_alergia("I'm allergic to peanuts") and orbe.menciona_alergia("je suis allergique") and not orbe.menciona_alergia("sin cebolla")


def test_experimento_rapido_responde_con_frase_grabada(c, axtra):
    assert c.post("/v1/panel/pruebas_rapido/mesa", json={"mesa": "1", "abierta": True}, headers=PIN).status_code == 200
    s = c.post("/v1/sesion", json={"restaurante": "pruebas_rapido", "mesa": "1"}, headers=ORIGEN).json()
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), texto("esto no se debe pedir")]
    r = turno(c, s).json()
    # Plato fuerte sin bebida: ofrece la limonada con su frase grabada (vende y suena al instante), sin volver a pensar
    assert r["texto"].startswith("Quedó en su pedido. ¿Le traigo una limonada") and r["frase"].startswith("/v1/frase/pruebas_rapido/sugerir")
    assert r["pedido"]["platos"][0]["id"] == "ajiaco"
    assert [x for x, _ in axtra.llamadas].count("/pensar") == 1          # una sola vuelta del cerebro
    axtra.llamadas.clear(); axtra.oido = "y una bandeja paisa"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "bandeja"}), texto("esto no se debe pedir")]
    r = turno(c, s).json()                                               # ya la ofreció: ahora dice lo que anotó (otra forma)
    assert r["texto"] == "Listo, Bandeja paisa en su pedido. ¿Algo más?" and r["audio"]
    assert [x for x, _ in axtra.llamadas].count("/pensar") == 1
    # Con un cambio para la cocina, el orbe sí piensa su respuesta (reglas de cambios y alergias)
    axtra.llamadas.clear(); axtra.oido = "un omelet ranchero sin cebolla"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "omelet", "nota": "sin cebolla"}), texto("Listo, le aviso a la cocina.")]
    r = turno(c, s).json()
    assert r["texto"] == "Listo, le aviso a la cocina." and [x for x, _ in axtra.llamadas].count("/pensar") == 2
    assert {p["id"]: p.get("nota") for p in r["pedido"]["platos"]}["omelet"] == "sin cebolla"
    assert c.get("/v1/menu/pruebas").status_code == 200                  # el de pruebas normal hereda la carta del demo


def test_platos_con_otra_terminacion_y_sin_falso_buena_eleccion(c, axtra):
    ru = config.localizar(config.restaurante("demo"), "ru")
    bandeja = next(p for p in ru["menu"] if p["id"] == "bandeja")
    assert orbe._nombrado(bandeja, "Здравствуйте, я хочу бандеху пайсу", "Bandeja paisa") == 1   # declinación rusa
    torta = next(p for p in config.restaurante("demo")["menu"] if p["id"] == "torta")
    assert orbe._nombrado(torta, "quiero una tortilla", "") is None                                # no confunde palabras
    # El cerebro falla después de que el plato fue rechazado: no dice «buena elección» con el pedido vacío
    abrir(c, "7")
    s = sesion(c, "7").json()
    axtra.oido = "hola, buenas noches"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "torta"}), "falla"]
    r = turno(c, s).json()
    assert r.get("sin_voz") and not r["pedido"]["platos"]


def test_historial_guarda_las_herramientas_resumidas():
    """Lo que devolvió una herramienta en turnos anteriores se guarda corto: menos tokens en cada turno."""
    from servidor.apex import orbe
    largo = {"role": "tool", "tool_call_id": "1", "content": json.dumps({"ok": True, "platos": [
        {"id": "ajiaco", "plato": "Ajiaco", "cantidad": 2, "nota": "sin alcaparras"}], "total": "76 mil pesos", "total_numero": 76000})}
    corto = json.loads(orbe._compacto(largo)["content"])
    assert corto == {"ok": True, "total": "76 mil pesos", "pedido": "2× Ajiaco (sin alcaparras)"}
    assert orbe._compacto({"role": "user", "content": "hola"}) == {"role": "user", "content": "hola"}
    assert json.loads(orbe._compacto({"role": "tool", "content": json.dumps({"ok": False, "error": "no está"})})["content"]) == {"ok": False, "error": "no está"}


def test_datos_de_la_carta_para_una_alergia():
    """El modelo recibe la lista exacta de la carta: qué platos llevan el alérgeno y cuáles no."""
    es = config.localizar(config.restaurante("demo"), "es")
    d = orbe.datos_alergia(es, "Soy alérgico al huevo, ¿qué me recomienda?")
    con, sin = d.split("LO LLEVAN ")[1].split("; según la carta NO lo llevan ")
    assert "Bandeja paisa" in con and "Omelet" in con and "Torta" in con and "Ajiaco" not in con
    assert "Ajiaco" in sin and "Bandeja" not in sin
    en = config.localizar(config.restaurante("demo"), "en")
    assert "lácteos" in orbe.datos_alergia(en, "I'm lactose intolerant") and "gluten" in orbe.datos_alergia(en, "does the cake have wheat?")
    assert orbe.datos_alergia(en, "two coconut lemonades") == ""                  # «coconut» no es «nuts»
    assert orbe.datos_alergia(es, "quiero un omelet sin cebolla") == ""
    ja = config.localizar(config.restaurante("demo"), "ja")
    assert "huevo" in orbe.datos_alergia(ja, "卵アレルギーです")


def test_la_alergia_llega_al_cerebro_con_los_datos_pero_no_cuenta_como_pedir_platos(c, axtra):
    s = sesion(c, "1").json()
    axtra.oido = "soy alérgico al huevo"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "ajiaco"}), texto("Según la carta el ajiaco no lleva huevo.")]
    r = turno(c, s).json()
    pensado = [j["mensajes"] for x, j in axtra.llamadas if x == "/pensar"][0]
    assert "LO LLEVAN" in pensado[-1]["content"] and pensado[-1]["content"].startswith("soy alérgico al huevo")
    assert not r["pedido"]["platos"]          # nombrar platos en los datos no cuenta como que el cliente los pidió


def test_calificacion_en_la_mesa_despues_de_pedir(c, axtra):
    s = sesion(c, "3").json()
    c.post("/v1/sesion/fin", json={"sesion": s["sesion"], "secreto": s["secreto"], "motivo": "pedido enviado"}, headers=ORIGEN)
    r = c.post("/v1/resena", json={"sesion": s["sesion"], "secreto": s["secreto"], "estrellas": 5}, headers=ORIGEN)
    assert r.status_code == 200 and "google" in r.json()                    # se puede calificar aunque la conversación terminó
    panel = c.get("/v1/panel/demo", headers=PIN).json()["resenas"]
    assert panel["ultimas"][0]["mesa"] == "3" and panel["ultimas"][0]["estrellas"] == 5
    assert c.post("/v1/resena", json={"sesion": s["sesion"], "secreto": "mal", "estrellas": 5}, headers=ORIGEN).status_code == 401
    assert apex_app.enlace_google({"google_resenas": "https://evil.com/x"}) == ""
    assert apex_app.enlace_google({"google_resenas": "https://g.page/r/CabC123/review"}) == "https://g.page/r/CabC123/review"


def test_caja_de_apex_play_cuenta_por_mesa_llamadas_y_cobro(c, axtra, monkeypatch):
    """La caja del demo se ve sin PIN; cada mesa muestra su cuenta, las llamadas al mesero y se cobra."""
    sin_ejemplo = config.restaurante                                        # en las pruebas ningún restaurante es «ejemplo»
    monkeypatch.setattr(config, "restaurante", lambda rid: {**sin_ejemplo(rid), "ejemplo": rid == "demo"} if sin_ejemplo(rid) else None)
    s = sesion(c, "4").json()
    accion(c, s, "pedir", plato_id="bandeja"); accion(c, s, "pedir", plato_id="limonada")
    accion(c, s, "confirmar"); accion(c, s, "confirmar")
    accion(c, s, "mesero")
    caja = c.get("/v1/caja/demo").json()                                   # sin PIN: es la demostración
    m4 = next(m for m in caja["mesas"] if m["mesa"] == "4")
    assert caja["sin_pin"] and m4["total"] == 38000 + 12000 and m4["activos"] == 1 and m4["personas"] == 1
    assert m4["llamadas"] and caja["comandas"][0]["mesa"] == "4" and caja["hoy"]["ventas"] == 50000
    pid = caja["comandas"][0]["id"]
    assert c.post(f"/v1/panel/demo/pedido/{pid}", json={"estado": "entregado"}).status_code == 200
    assert c.post(f"/v1/panel/demo/llamada/{m4['llamadas'][0]['id']}", json={}).status_code == 200
    r = c.post("/v1/caja/demo/mesa/4/cobrar", json={"metodo": "datafono"})
    assert r.status_code == 200 and r.json()["total"] == 50000
    caja = c.get("/v1/caja/demo").json()
    m4 = next(m for m in caja["mesas"] if m["mesa"] == "4")
    assert m4["total"] == 0 and m4["abierta"] and not m4["llamadas"] and caja["hoy"]["cobrado"] == 50000
    assert caja["servidos"][0]["id"] == pid and caja["servidos"][0]["cobro"] == "datafono"
    assert c.post("/v1/caja/demo/mesa/99/cobrar", json={"metodo": "efectivo"}).status_code == 404
    assert c.post("/v1/caja/demo/mesa/4/cobrar", json={"metodo": "bitcoin"}).status_code == 422
    assert c.get("/v1/menu/demo").json()["caja_demo"] is True
    assert c.get("/caja").status_code == 200


def test_caja_de_un_restaurante_real_pide_pin(c, axtra):
    assert c.get("/v1/caja/demo").status_code == 401                 # sin «ejemplo», la caja pide PIN
    assert c.get("/v1/caja/demo", headers=PIN).status_code == 200
    assert c.get("/v1/caja/domicilios").status_code == 401           # domicilios tiene datos de personas: siempre con PIN
    assert c.get("/v1/menu/domicilios").json()["caja_demo"] is False


def test_historial_de_ventas_por_dia_hora_y_forma_de_pago(c, axtra):
    s = sesion(c, "6").json()
    accion(c, s, "pedir", plato_id="ajiaco"); accion(c, s, "confirmar"); accion(c, s, "confirmar")
    c.post("/v1/caja/demo/mesa/6/cobrar", json={"metodo": "nequi"}, headers=PIN)
    h = c.get("/v1/caja/demo/historial", headers=PIN).json()
    assert h["dias"][0]["dia"] == h["dia"] and h["resumen"]["pedidos"] >= 1 and h["pagos"].get("nequi", 0) >= 32000
    assert sum(x["pedidos"] for x in h["horas"]) == h["resumen"]["pedidos"]
    assert any(p["mesa"] == "6" and p["cobro"] == "nequi" for p in h["pedidos"])
    assert c.get("/v1/caja/demo/historial", params={"dia": "2001-01-01"}, headers=PIN).json()["pedidos"] == []
    assert c.get("/v1/caja/demo/historial").status_code == 401                     # con PIN (aquí no es «ejemplo»)


def test_la_demostracion_se_limpia_sola():
    db.nuevo_pedido("demo_limpieza", "1", "s", [], 1000)
    db.llamar_mesero("demo_limpieza", "1", "prueba")
    db._ejecutar("UPDATE pedidos SET creado=creado-3600 WHERE restaurante='demo_limpieza'")
    db.nuevo_pedido("demo_limpieza", "2", "s", [], 2000)
    db.borrar_demo("demo_limpieza", 30 * 60)
    assert [p["mesa"] for p in db.pedidos("demo_limpieza")] == ["2"] and len(db.llamadas("demo_limpieza")) == 1   # la llamada es reciente


# ---------- Carta viva: horarios, agotados, promociones y menú del día ----------

def plato(c, pid, **q):
    return next(p for p in c.get("/v1/menu/demo", params=q).json()["menu"] if p["id"] == pid)


def test_carta_viva_horarios_por_seccion(c, monkeypatch):
    assert plato(c, "pericos")["disponible"] and plato(c, "ajiaco")["disponible"]            # 11:30: desayunos y almuerzo
    monkeypatch.setattr(carta, "ahora", lambda: hora(20, 0))
    p = plato(c, "pericos")
    assert p["disponible"] is False and p["no_disponible"] == "horario" and p["horario_texto"] == "de 6:00 a. m. a 11:30 a. m."
    assert plato(c, "ajiaco")["disponible"] and plato(c, "limonada")["disponible"]          # sin horario = todo el día
    monkeypatch.setattr(carta, "ahora", lambda: hora(23, 30))
    assert plato(c, "ajiaco")["disponible"] is False and plato(c, "mojito")["disponible"]


def test_franjas_que_pasan_la_medianoche():
    assert carta.en_horario("22:00-02:00", hora(1, 0)) and carta.en_horario("22:00-02:00", hora(23, 0))
    assert not carta.en_horario("22:00-02:00", hora(12, 0)) and not carta.en_horario("basura", hora(12, 0))
    assert carta.hora_bonita("12:00-23:59") == "de 12:00 p. m. a 11:59 p. m."


def test_happy_hour_baja_el_precio_solo(c, monkeypatch):
    normal = plato(c, "mojito")
    assert not normal.get("promo") and not normal.get("oferta")
    monkeypatch.setattr(carta, "ahora", lambda: hora(18, 0))
    m = c.get("/v1/menu/demo").json()["menu"]
    mojito = next(p for p in m if p["id"] == "mojito")
    assert mojito["precio"] == 13000 and mojito["antes"] == normal["precio"] and mojito["oferta"] and "Happy hour" in mojito["promo"]
    assert not next(p for p in m if p["id"] == "cerveza").get("promo")                     # la cerveza no entra en la promo


def test_la_caja_marca_agotado_y_vuelve_a_las_4_am(c, monkeypatch):
    assert c.post("/v1/caja/demo/carta/ajiaco", json={"agotado": True}).status_code == 401  # sin PIN no
    r = c.post("/v1/caja/demo/carta/ajiaco", json={"agotado": True}, headers=PIN).json()
    aj = next(p for p in r["platos"] if p["id"] == "ajiaco")
    assert aj["disponible"] is False and aj["no_disponible"] == "agotado"
    s = sesion(c, "4").json()
    assert accion(c, s, "pedir", plato_id="ajiaco").status_code == 409                    # el botón no lo deja pedir
    monkeypatch.setattr(carta, "ahora", lambda: hora(3, 59, dia=8))
    assert plato(c, "ajiaco")["disponible"] is False                                       # sigue siendo «hoy» hasta las 4
    monkeypatch.setattr(carta, "ahora", lambda: hora(12, 0, dia=8))
    assert plato(c, "ajiaco")["disponible"]                                               # día nuevo: vuelve solo
    monkeypatch.setattr(carta, "ahora", lambda: hora(11, 30))
    c.post("/v1/caja/demo/carta/ajiaco", json={"agotado": False}, headers=PIN)
    assert plato(c, "ajiaco")["disponible"]


def test_menu_del_dia_desde_la_caja(c):
    assert c.post("/v1/caja/demo/carta/no-existe", json={"descripcion": "otra cosa"}, headers=PIN).status_code == 404
    r = c.post("/v1/caja/demo/carta/ejecutivo", json={"descripcion": "Sopa de arroz, pollo sudado y jugo de mora", "precio": 21000},
               headers=PIN).json()
    e = next(p for p in r["platos"] if p["id"] == "ejecutivo")
    assert e["descripcion"] == "Sopa de arroz, pollo sudado y jugo de mora" and e["precio"] == 21000 and e["del_dia"]
    c.post("/v1/caja/demo/carta/ejecutivo", json={"agotado": True}, headers=PIN)                  # agotarlo no borra el menú
    e = plato(c, "ejecutivo")
    assert e["descripcion"].startswith("Sopa de arroz") and e["disponible"] is False
    assert "Almuerzo ejecutivo" in c.get("/v1/caja/demo/carta", headers=PIN).json()["horarios"]


def test_el_orbe_sabe_que_hay_y_que_no(c, axtra, monkeypatch):
    monkeypatch.setattr(carta, "ahora", lambda: hora(18, 0))
    c.post("/v1/caja/demo/carta/bandeja", json={"agotado": True}, headers=PIN)
    s = sesion(c, "4").json()
    axtra.oido = "quiero unos huevos pericos"
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "pericos"}), texto("Los pericos son solo en la mañana. ¿Le provoca un ajiaco?")]
    assert turno(c, s).status_code == 200
    prompt = next(kw for ruta, kw in axtra.llamadas if ruta == "/pensar")["sistema"]
    assert "HORA ACTUAL (Colombia): 18:00" in prompt and "Happy hour" in prompt
    lineas = {l.split(" · ")[0][5:]: l for l in prompt.splitlines() if l.startswith("- id=")}
    assert lineas["pericos"].endswith("NO DISPONIBLE AHORA (solo se sirve de 6:00 a. m. a 11:30 a. m.)")
    assert lineas["bandeja"].endswith("NO DISPONIBLE AHORA (se agotó hoy)") and "13 mil pesos" in lineas["mojito"]
    assert "EN PROMOCIÓN AHORA" in lineas["mojito"] and "PROMOCIÓN" not in lineas["cerveza"]
    resultado = [m for ruta, kw in axtra.llamadas if ruta == "/pensar" for m in kw["mensajes"] if m.get("role") == "tool"][-1]
    assert "no está disponible ahora" in resultado["content"]
    assert accion(c, s, "ver").json()["pedido"]["platos"] == []                             # no se coló al pedido


def test_la_demo_tiene_fotos_reales_con_credito(c):
    m = c.get("/v1/menu/demo").json()
    sin_foto = [p["id"] for p in m["menu"] if not p.get("foto")]
    assert sin_foto == []                                                              # todos los platos tienen foto real
    creditos = c.get("/web/fotos/creditos.json").json()
    con_credito = {x["foto"] for x in creditos}
    assert all(x["autor"] and x["licencia_url"].startswith("https://creativecommons.org/") for x in creditos)
    for p in m["menu"]:
        if p["id"] not in ("ajiaco", "bandeja", "limonada", "omelet", "torta"):
            assert p["foto"] in con_credito, p["id"]
            assert c.get(p["foto"]).status_code == 200
    assert m["creditos_fotos"] == "/creditos-fotos" and c.get("/creditos-fotos").status_code == 200
    assert c.get("/v1/menu/domicilios").json()["creditos_fotos"] == "/creditos-fotos"



# ---------- Suscripciones: cobro mensual, prueba gratis y pausa automática ----------

ADMIN = {"X-Apex-Admin": "clave-de-apex-2030"}


def febrero(dia):
    return datetime(2030, 2, dia, 10, 0, tzinfo=carta.COLOMBIA)


@pytest.fixture
def admin(monkeypatch):
    original = orbe.pin_correcto
    monkeypatch.setattr(orbe, "pin_correcto", lambda rid, pin: pin == ADMIN["X-Apex-Admin"] if rid == "admin" else original(rid, pin))


def test_meses_y_precio_de_lanzamiento():
    from datetime import date
    assert cobros.sumar_mes(date(2030, 1, 31)) == date(2030, 2, 28) and cobros.sumar_mes(date(2030, 12, 15)) == date(2031, 1, 15)
    s = {"precio": 180000, "precio_promo": 150000, "promo_meses": 12}
    assert cobros.valor_mes(s, 1) == 150000 and cobros.valor_mes(s, 12) == 150000 and cobros.valor_mes(s, 13) == 180000


def test_apex_play_cobro_recordatorio_y_pausa(c, monkeypatch):
    e = cobros.crear("demo", "play")                                          # 7 de enero de 2030: se paga el primer mes
    assert e["proximo_cobro"] == "2030-01-07" and e["valor"] == 150000 and e["estado"] == "por_vencer" and e["activo"]
    assert e["mensaje"] == "Su mensualidad de $150.000 vence hoy. Tiene hasta el 12 de enero para pagarla."
    e = cobros.pagar("demo", metodo="nequi")
    assert e["proximo_cobro"] == "2030-02-07" and e["meses_pagados"] == 1 and e["estado"] == "al_dia"
    monkeypatch.setattr(carta, "ahora", lambda: febrero(3))   # 3 de febrero
    e = cobros.estado("demo")
    assert e["estado"] == "por_vencer" and "vence el 7 de febrero" in e["mensaje"]
    monkeypatch.setattr(carta, "ahora", lambda: febrero(12))  # 12 de febrero
    assert cobros.estado("demo")["estado"] == "vencida" and cobros.activo("demo")          # 5 días de gracia
    monkeypatch.setattr(carta, "ahora", lambda: febrero(13))  # 13 de febrero
    assert cobros.estado("demo")["estado"] == "pausada" and not cobros.activo("demo")
    assert c.get("/v1/menu/demo").json()["pausado"] is True
    assert sesion(c, "4").status_code == 423                                  # la mesa no toma pedidos
    e = cobros.pagar("demo")                                                  # paga: se reactiva al momento
    assert e["activo"] and e["proximo_cobro"] == "2030-03-07" and not c.get("/v1/menu/demo").json()["pausado"]


def test_doce_meses_de_lanzamiento_y_luego_precio_normal(c):
    cobros.crear("demo", "play")
    for _ in range(12):
        cobros.pagar("demo")
    e = cobros.estado("demo")
    assert e["numero_mes"] == 13 and e["valor"] == 180000
    assert sum(p["valor"] for p in db.pagos("demo")) == 12 * 150000


def test_domicilios_primer_mes_gratis(c, monkeypatch):
    e = cobros.crear("domicilios", "domicilios")
    assert e["en_prueba"] and e["proximo_cobro"] == "2030-02-06" and e["valor"] == 120000 and e["activo"]
    assert e["mensaje"].startswith("Prueba gratis: le quedan 30 días")
    monkeypatch.setattr(carta, "ahora", lambda: febrero(12))  # 12 de febrero
    assert cobros.estado("domicilios")["estado"] == "pausada"
    assert c.post("/v1/sesion", json={"restaurante": "domicilios", "mesa": "domicilio"}, headers=ORIGEN).status_code == 423


def test_cancelar_sin_permanencia(c, monkeypatch):
    cobros.crear("demo", "play"); cobros.pagar("demo")
    assert cobros.cancelar("demo")["activo"]                                  # sigue hasta el final del mes pagado
    monkeypatch.setattr(carta, "ahora", lambda: febrero(7))   # 7 de febrero
    e = cobros.estado("demo")
    assert e["estado"] == "cancelada" and not e["activo"]


def test_panel_de_cobros_de_apex(c, admin):
    assert c.get("/v1/admin/cobros").status_code == 401
    assert c.get("/v1/admin/cobros", headers={"X-Apex-Admin": "otra-clave-x"}).status_code == 401
    r = c.post("/v1/admin/cobros/domicilios", json={"producto": "domicilios", "whatsapp": "300 123 4567", "contacto": "Ana"}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["en_prueba"] and "wa.me/573001234567?text=" in r.json()["enlace_whatsapp"]
    lista = c.get("/v1/admin/cobros", headers=ADMIN).json()
    assert [f["restaurante"] for f in lista["suscripciones"]] == ["domicilios"] and lista["resumen"]["en_prueba"] == 1
    assert "domicilios" not in {f["restaurante"] for f in lista["sin_suscripcion"]}
    r = c.post("/v1/admin/cobros/domicilios/pago", json={"metodo": "nequi", "referencia": "M123"}, headers=ADMIN).json()
    assert r["meses_pagados"] == 1 and r["proximo_cobro"] == "2030-03-06"
    assert c.get("/v1/admin/cobros/domicilios/pagos", headers=ADMIN).json()["pagos"][0]["valor"] == 120000
    cobros._como_pagar.update(datos=None, hasta=0)
    cuenta = c.get("/v1/caja/domicilios/cuenta", headers=PIN).json()          # el restaurante ve su cuenta en la caja
    assert cuenta["suscripcion"]["estado"] == "al_dia" and cuenta["pagos"][0]["metodo"] == "nequi"
    assert cuenta["como_pagar"]["nequi"] == "3001112233"                       # se lo pide a Axtra: la puerta pública no lee el .env
    assert c.get("/admin").status_code == 200


# ---------- El restaurante edita su carta desde la caja ----------

def test_editar_precio_nombre_y_ocultar(c, axtra):
    r = c.post("/v1/caja/demo/carta/ajiaco", json={"precio": 34000, "nombre": "Ajiaco de la abuela", "descripcion": "Con pollo y guascas"},
               headers=PIN)
    assert r.status_code == 200
    aj = plato(c, "ajiaco")
    assert aj["precio"] == 34000 and aj["nombre"] == "Ajiaco de la abuela" and aj["descripcion"] == "Con pollo y guascas"
    assert plato(c, "ajiaco", idioma="en")["nombre"] == "Ajiaco de la abuela"   # lo escrito por el restaurante manda
    c.post("/v1/caja/demo/carta/cafe", json={"oculto": True}, headers=PIN)
    assert "cafe" not in {p["id"] for p in c.get("/v1/menu/demo").json()["menu"]}
    caja = c.get("/v1/caja/demo/carta", headers=PIN).json()
    assert next(p for p in caja["platos"] if p["id"] == "cafe")["oculto"] is True   # en la caja sigue, para volver a mostrarlo
    s = sesion(c, "4").json()
    axtra.guion = [texto("Con gusto.")]
    turno(c, s)
    sistema = [kw for ruta, kw in axtra.llamadas if ruta == "/pensar"][-1]["sistema"]
    assert "Ajiaco de la abuela" in sistema and "34 mil pesos" in sistema and "id=cafe" not in sistema


def test_agregar_plato_y_foto(c):
    r = c.post("/v1/caja/demo/carta-nuevo", json={"grupo": "Postres", "nombre": "Brevas con arequipe", "precio": 9000}, headers=PIN)
    pid = r.json()["nuevo"]
    m = c.get("/v1/menu/demo").json()["menu"]
    ids = [p["id"] for p in m]
    assert pid in ids and ids.index(pid) == max(i for i, p in enumerate(m) if p["grupo"] == "Postres")   # al final de su sección
    jpeg = b"\xff\xd8\xff\xe0" + b"0" * 2000
    assert c.post(f"/v1/caja/demo/carta/{pid}/foto", content=b"no es foto", headers=PIN).status_code == 422
    assert c.post(f"/v1/caja/demo/carta/{pid}/foto", content=jpeg, headers=PIN).status_code == 200
    foto = next(p for p in c.get("/v1/menu/demo").json()["menu"] if p["id"] == pid)["foto"]
    g = c.get(foto)
    assert g.status_code == 200 and g.content == jpeg and g.headers["content-type"] == "image/jpeg"
    assert c.get("/v1/foto/demo/..%2F..%2Forbes.db").status_code == 404
    assert c.post("/v1/caja/demo/carta/ajiaco", json={"precio": 1}).status_code == 401      # sin PIN no se cambia nada


# ---------------- Cambiar un plato que ya está en el pedido ----------------
def _fila_sesion(s):
    return db.sesion(s["sesion"])


def _lineas(r):
    return sorted((p["plato"], p["cantidad"], p.get("nota", "")) for p in r["pedido"]["platos"])


def test_cambiar_plato_reescribe_la_comanda_sin_duplicar(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="bandeja")
    axtra.oido = "la bandeja pero sin frijoles"
    axtra.guion = [herramienta("cambiar_plato", {"plato_id": "bandeja", "nota": "sin frijoles"}), texto("Le aviso a la cocina: sin frijoles.")]
    r = turno(c, s).json()
    assert _lineas(r) == [("Bandeja paisa", 1, "sin frijoles")]


def test_agregar_con_nota_de_un_plato_ya_pedido_es_un_cambio(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="bandeja")
    axtra.oido = "quiero la bandeja paisa sin frijoles"     # el cerebro se equivoca y usa agregar_plato: antes quedaban dos bandejas
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "bandeja", "nota": "sin frijoles"}), texto("Listo, sin frijoles.")]
    assert _lineas(turno(c, s).json()) == [("Bandeja paisa", 1, "sin frijoles")]
    axtra.oido = "y otra bandeja sin frijoles"              # aquí sí pide otra
    axtra.guion = [herramienta("agregar_plato", {"plato_id": "bandeja", "nota": "sin frijoles"}), texto("Listo, otra.")]
    assert _lineas(turno(c, s).json()) == [("Bandeja paisa", 2, "sin frijoles")]


def test_cambiar_solo_una_de_varias(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="bandeja", cantidad=3)
    axtra.oido = "una de las bandejas sin chicharrón"
    axtra.guion = [herramienta("cambiar_plato", {"plato_id": "bandeja", "nota": "sin chicharrón", "cantidad": 1}), texto("Listo.")]
    assert _lineas(turno(c, s).json()) == [("Bandeja paisa", 1, "sin chicharrón"), ("Bandeja paisa", 2, "")]


def test_cambiar_un_plato_que_no_esta_en_el_pedido(c, axtra):
    s = sesion(c, "1").json()
    salida = orbe.ejecutar(config.restaurante("demo"), _fila_sesion(s), "cambiar_plato", {"plato_id": "ajiaco", "nota": "sin pollo"})
    assert not salida["ok"] and "agregar_plato" in salida["error"]


def test_producto_que_no_esta_en_el_menu(c, axtra):
    s = sesion(c, "1").json()
    salida = orbe.ejecutar(config.restaurante("demo"), _fila_sesion(s), "agregar_plato", {"plato_id": "hamburguesa doble"})
    assert not salida["ok"] and salida["no_existe"] and "no lo manejamos" in salida["error"]
    sistema = orbe.instrucciones(config.restaurante("demo"), "1")
    assert "no lo manejamos en el restaurante" in sistema and "Excelente elección" in sistema      # la regla prohíbe el cliché


def test_anotado_con_un_cambio():
    es = {"idioma": "es"}
    assert orbe.anotado(es, [{"accion": "cambiar", "plato": "Bandeja paisa", "cantidad": 1, "nota": "sin frijoles"}]) == \
        "Anotado: Bandeja paisa con su cambio para la cocina. ¿Desea algo más?"


def test_si_el_cliente_interrumpe_el_cerebro_lo_sabe(c, axtra):
    s = sesion(c, "1").json()
    accion(c, s, "pedir", plato_id="bandeja")                        # el orbe estaba hablando de la bandeja
    axtra.oido = "espere, mejor sin frijoles"
    axtra.guion = [texto("Listo.")]
    c.post("/v1/turno", content=WEBM, headers={**ORIGEN, "Content-Type": "audio/webm", "X-Apex-Sesion": s["sesion"],
                                                "X-Apex-Secreto": s["secreto"], "X-Apex-Interrumpio": "1"})
    ultimo = [j for ruta, j in axtra.llamadas if ruta == "/pensar"][-1]["mensajes"][-1]["content"]
    assert ultimo.startswith("espere, mejor sin frijoles") and "te interrumpió" in ultimo
    axtra.guion = [texto("Listo.")]
    turno(c, s)                                                       # sin interrupción: no se agrega nada
    assert "interrumpió" not in [j for ruta, j in axtra.llamadas if ruta == "/pensar"][-1]["mensajes"][-1]["content"]



def test_frases_al_pedir_se_alternan(c):
    s = sesion(c, "1").json()
    dichas = [accion(c, s, "pedir", plato_id=p).json()["frase"].split("?")[0] for p in ("limonada", "torta", "obleas", "limonada", "torta")]
    assert dichas[:4] == ["/v1/frase/demo/eleccion", "/v1/frase/demo/eleccion_2", "/v1/frase/demo/eleccion_3", "/v1/frase/demo/eleccion_4"]
    assert dichas[4] == "/v1/frase/demo/eleccion"                        # vuelve a la que hace más tiempo no dice


def test_variantes_no_se_heredan_en_otro_idioma():
    r = config.restaurante("demo")
    en = config.localizar(r, "en")["frases"]
    assert en["eleccion_2"] == "Noted. What else can I get you?"
    sin = config.localizar({**r, "idiomas": {**r["idiomas"], "en": {**r["idiomas"]["en"], "frases": {"eleccion": "Done."}}}}, "en")["frases"]
    assert "eleccion_2" not in sin and sin["eleccion"] == "Done."        # nunca una variante en español en una mesa en inglés


def test_anotado_alterna_la_forma_de_decirlo():
    es = {"idioma": "es"}
    c1 = [{"accion": "agregar", "plato": "Ajiaco santafereño", "cantidad": 1}]
    textos = {orbe.anotado(es, c1, vez) for vez in range(4)}
    assert len(textos) == 4 and all("Ajiaco santafereño" in t for t in textos)


def test_la_voz_de_axtra_queda_guardada_para_siempre(c, axtra, monkeypatch):
    r = {**config.restaurante("demo"), "voz": {"axtra": True, "edge": "es-ES-AlvaroNeural"}}
    orbe.voz(r, "Prueba de caché")
    for f in config.AUDIO_DIR.glob("*.edge.mp3"):                       # aunque el archivo tenga más de una hora
        os.utime(f, (1, 1))
    orbe.voz(r, "Prueba de caché")
    assert [x for x, _ in axtra.llamadas].count("/voz") == 1
