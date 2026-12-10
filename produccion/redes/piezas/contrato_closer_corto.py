"""Contrato de closer de Apex en UNA página (PDF tamaño carta + imagen PNG para enviar por WhatsApp).
Solo lo esencial: partes, obligaciones del closer y de APEX, comisiones, pagos y terminación.
Uso: python contrato_closer_corto.py <salida.pdf> [--png salida.png] [--nombre ... --cc ... --ciudad ... --codigo ... --correo ... --whatsapp ... --fecha ... --numero ...]
Sin datos, los campos quedan en línea para llenar a mano."""
import os, argparse, asyncio
from html import escape

AQUI = os.path.dirname(os.path.abspath(__file__)) + "/"
FUENTES = open(AQUI + "../../videos/fuentes.html").read() + open(AQUI + "../expediente/fuentes_noir.html").read()
CHROME = next(c for c in ["/opt/pw-browsers/chromium", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome"] if os.path.exists(c))

ap = argparse.ArgumentParser()
ap.add_argument("salida")
ap.add_argument("--png", default="")
ap.add_argument("--firma", default="", help="PNG transparente con la firma de APEX (no se guarda en el repositorio)")
for k in ["nombre", "cc", "ciudad", "codigo", "correo", "whatsapp", "fecha", "numero"]:
    ap.add_argument("--" + k, default="")
A = ap.parse_args()
def campo(v): return f'<b class="v">{escape(v)}</b>' if v else '<span class="l"></span>'
def fila(etiqueta, v): return f'<div class="fila"><i>{etiqueta}</i>{campo(v)}</div>'
def fila_ciudad_codigo():
    """Si solo viene el código, la ciudad queda en línea para llenar a mano."""
    if A.codigo and not A.ciudad:
        return f'<div class="fila"><i>Ciudad · código</i><span class="l"></span><b class="v" style="flex:0;white-space:nowrap">&nbsp;· código {escape(A.codigo)}</b></div>'
    return fila("Ciudad · código", " · ".join(x for x in [A.ciudad, A.codigo] if x))
def dato(v): return escape(v) if v else "________"
FIRMA = ""
if A.firma:
    import base64
    FIRMA = '<img alt="" src="data:image/png;base64,' + base64.b64encode(open(A.firma, "rb").read()).decode() + '">'

LOGO = ('<svg viewBox="0 0 100 100" width="34" height="34"><rect x="1" y="1" width="98" height="98" rx="18" fill="#16253d" stroke="#c9a86b" stroke-width="2"/>'
        '<path d="M27 73 L50 27 L73 73 M36 55 H64" stroke="#c9a86b" stroke-width="7" fill="none" stroke-linejoin="round"/></svg>')

CLAUSULAS = [
  ("Objeto y naturaleza", "EL CLOSER presta a APEX, de forma remota, independiente y por su propia cuenta, servicios de prospección y cierre de ventas de Apex Play y Apex Domicilios a restaurantes en Colombia. No hay relación laboral, horario ni salario: EL CLOSER organiza su tiempo, usa sus propios medios y responde por su seguridad social e impuestos. Vigencia: seis (6) meses, prorrogables automáticamente por periodos iguales."),
  ("Obligaciones de EL CLOSER", "(a) Hacer mínimo <b>30 llamadas por semana</b> a restaurantes distintos y no asignados a otro closer; (b) desde la tercera semana, agendar mínimo <b>2 demostraciones por semana</b> con el dueño o encargado; (c) enviar cada <b>domingo antes de las 8:00 p. m.</b> el reporte en Excel con una fila por llamada: fecha, restaurante y ciudad, persona contactada, teléfono, estado (Interesado · No interesado · Sin contacto) y observaciones; la información debe ser veraz y APEX podrá verificarla; (d) vender solo con los precios oficiales: <b>Apex Play $150.000/mes</b> los primeros 12 meses y luego $180.000; <b>Apex Domicilios $120.000/mes</b> con el primer mes gratis; sin instalación ni permanencia; la mensualidad se paga por adelantado, el servicio se pausa a los 5 días sin pago y los meses pagados no se devuelven; (e) <b>no recibir dinero de clientes</b>: todo pago va a las cuentas de APEX; (f) no ofrecer descuentos, funciones ni plazos no autorizados; y (g) usar los datos de los restaurantes solo para esta labor (Ley 1581 de 2012) y no compartir la información interna de APEX."),
  ("Obligaciones de APEX", "Entregar a EL CLOSER su código, el acceso a la demostración y el material de venta; darle apoyo por WhatsApp; dejar funcionando cada venta en 1 a 2 días hábiles después de recibir la carta del cliente; avisarle cada pago confirmado y pagar sus comisiones a tiempo."),
  ("Comisiones", "Como única remuneración, por cada cliente que cierre, EL CLOSER recibe: (a) el <b>100&nbsp;% de la primera mensualidad</b> que el cliente pague; y (b) el <b>15&nbsp;% de cada una de las 11 mensualidades siguientes</b> que el cliente pague, hasta completar sus primeros 12 meses pagados. En Apex Domicilios el mes gratis no cuenta: la primera mensualidad es la primera que se paga. Ejemplo: por un cliente de Apex Play ($150.000/mes) EL CLOSER recibe $150.000 el primer mes y $22.500 por cada mes siguiente que el cliente pague; si paga los 12 meses, el total es de $397.500 (en Apex Domicilios, $318.000). Si el cliente cancela antes, EL CLOSER recibe solo lo de los meses pagados."),
  ("Pagos", "La comisión se gana solo cuando el cliente paga; llamadas, demostraciones, interesados o pruebas gratis sin pago no generan comisión. APEX la paga entre 8 y 15 días después de cada pago del cliente, por transferencia o Nequi, contra cuenta de cobro de EL CLOSER y con las retenciones de ley. Si el cliente cancela antes de pagar su segundo mes, la comisión del primero se descuenta de las siguientes. La venta es del closer cuyo código se registre primero; un restaurante reportado como Interesado queda a su nombre por 60 días."),
  ("Terminación", "Cualquiera de las partes puede terminar con aviso escrito de 8 días. APEX puede terminar de inmediato si EL CLOSER incumple la actividad mínima o el reporte dos semanas seguidas, pasa 3 meses sin ninguna venta pagada, reporta información falsa o recibe dinero de clientes. Al terminar, APEX paga las comisiones causadas. Si APEX termina o no renueva sin una de esas causas, sigue pagando el 15&nbsp;% hasta completar los 12 meses de cada cliente; en los demás casos, el 15&nbsp;% termina ese día."),
  ("Firma", "Las partes aceptan la firma electrónica, incluida la respuesta «ACEPTO» por WhatsApp o correo (Ley 527 de 1999). Las diferencias se resolverán primero por arreglo directo."),
]
cuerpo = "".join(f'<p class="cl"><b class="n">{i}.</b> <b class="t">{t.upper()}.</b> {x}</p>' for i, (t, x) in enumerate(CLAUSULAS, 1))
CLAVE = ('<div class="clave"><div><strong>30</strong><span>llamadas por semana</span></div>'
         '<div><strong>100&nbsp;%</strong><span>de la primera mensualidad</span></div>'
         '<div><strong>15&nbsp;%</strong><span>de los meses 2 a 12</span></div>'
         '<div><strong>Hasta $397.500</strong><span>por cliente de Apex Play que pague el año completo</span></div></div>')

CSS = """<style>
@page { size: Letter; margin: 11mm 13mm; }
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font: 8.5pt/1.4 "Figtree", sans-serif; color: #1d2738; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.hoja { width: 100%; }
.portada { background: #0f1b2e; color: #fff; border-radius: 9px; padding: 13px 18px 13px; position: relative; overflow: hidden; }
.portada::after { content: ""; position: absolute; right: -120px; bottom: -130px; width: 200px; height: 200px; border: 1.5px solid rgba(201,168,107,.35); border-radius: 50%; }
.marca { display: flex; align-items: center; gap: 10px; }
.marca b { display: block; letter-spacing: .3em; font-size: 8.6pt; font-weight: 700; }
.marca span { display: block; font-size: 6.2pt; letter-spacing: .24em; color: #c9a86b; margin-top: 2px; font-weight: 700; }
.portada h1 { font: italic 700 16pt/1.1 "Playfair Display", Georgia, serif; margin: 9px 0 4px; }
.portada .sub { font-size: 6.6pt; letter-spacing: .26em; color: #d9bf8c; font-weight: 700; }
.portada .num { position: absolute; top: 14px; right: 18px; text-align: right; font-size: 7pt; color: #c9d3e0; line-height: 1.9; }
.portada .num b { color: #fff; }
.datos { display: grid; grid-template-columns: 1fr 1fr; margin: 8px 0 7px; border: 1px solid #d8c49b; border-radius: 7px; overflow: hidden; background: #fcfaf5; }
.datos > div { padding: 7px 12px 8px; } .datos > div + div { border-left: 1px solid #e6d7b8; }
.datos h4 { font-size: 6.6pt; letter-spacing: .26em; color: #a8823f; margin-bottom: 3px; }
.fila { display: flex; gap: 6px; font-size: 7.8pt; margin: 2.5px 0; align-items: baseline; }
.fila i { font-style: normal; color: #5d6b80; min-width: 82px; }
.fila .l { flex: 1; border-bottom: 1px solid #9aa6b8; height: 10px; }
.fila .v { flex: 1; color: #0f1b2e; }
.intro, .cl { text-align: justify; }
.intro { margin-bottom: 6px; }
.cl { margin: 0 0 6px; }
.cl b.n { color: #a8823f; } .cl b.t { color: #0f1b2e; letter-spacing: .02em; }
.clave { display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid #0f1b2e; border-radius: 7px; overflow: hidden; margin: 3px 0 7px; }
.clave div { padding: 5px 10px 6px; } .clave div + div { border-left: 1px solid #d9dfe8; }
.clave div:nth-child(2) { background: #0f1b2e; border-left: 0; } .clave div:nth-child(2) strong { color: #d9bf8c; } .clave div:nth-child(2) span { color: #c9d3e0; }
.clave strong { display: block; font-size: 11pt; font-weight: 800; color: #0f1b2e; } .clave span { font-size: 6.8pt; color: #5d6b80; }
.firmas { display: grid; grid-template-columns: 1fr 1fr; gap: 40px; margin-top: 18px; }
.firmas > div { font-size: 7.6pt; line-height: 1.5; }
.firmas .raya { height: 30px; border-bottom: 1.2px solid #0f1b2e; margin-bottom: 4px; position: relative; }
.firmas .raya img { position: absolute; left: 18px; bottom: 3px; height: 56px; }
.firmas h5 { font-size: 6.6pt; letter-spacing: .24em; color: #a8823f; margin-bottom: 2px; }
</style>"""

HTML = f"""<!doctype html><html><head><meta charset="utf-8">{FUENTES}{CSS}</head><body><div class="hoja">
<div class="portada">
  <div class="marca">{LOGO}<div><b>APEX CORPORATION</b><span>SOFTWARE E INTELIGENCIA ARTIFICIAL</span></div></div>
  <div class="num">CONTRATO N.º <b>{dato(A.numero)}</b><br>FECHA DE INICIO <b>{dato(A.fecha)}</b></div>
  <h1>Contrato de servicios comerciales · Closer de ventas</h1>
  <div class="sub">MODALIDAD REMOTA · COMISIÓN SOBRE SUSCRIPCIONES</div>
</div>
<div class="datos">
  <div><h4>APEX</h4>{fila("Marca", "APEX CORPORATION")}{fila("Firma por APEX", "Felipe Henao · socio fundador")}{fila("Domicilio", "Tuluá, Valle del Cauca")}{fila("Contacto", "apexcorporation@axtra.chat · 310 789 7960")}</div>
  <div><h4>EL CLOSER</h4>{fila("Nombre", A.nombre)}{fila("C.C.", A.cc)}{fila_ciudad_codigo()}{fila("Correo · WhatsApp", " · ".join(x for x in [A.correo, A.whatsapp] if x))}</div>
</div>
<p class="intro">Entre <b>APEX CORPORATION</b>, en adelante «APEX», representada por <b>FELIPE HENAO</b>, socio fundador y uno de sus principales dueños, quien actúa en nombre de APEX, y la persona identificada arriba como closer, en adelante «EL CLOSER», se celebra este contrato de prestación de servicios comerciales:</p>
{CLAVE}
{cuerpo}
<div class="firmas">
  <div><div class="raya"></div><h5>EL CLOSER</h5>Nombre: {escape(A.nombre)}<br>C.C.: {escape(A.cc)} &nbsp;&nbsp; Fecha:</div>
  <div><div class="raya">{FIRMA}</div><h5>APEX CORPORATION</h5>Felipe Henao · socio fundador, en nombre de APEX<br>Fecha: {escape(A.fecha) if A.firma else ""}</div>
</div>
</div></body></html>"""

async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path=CHROME)
        pg = await br.new_page()
        await pg.set_content(HTML); await pg.wait_for_timeout(600)
        await pg.pdf(path=A.salida, format="Letter", print_background=True, prefer_css_page_size=True)
        if A.png:
            # Imagen para enviar como foto: mismo ancho útil que la hoja, fondo blanco con margen.
            im = await br.new_page(viewport={"width": 760, "height": 1000}, device_scale_factor=2.5)
            await im.set_content(HTML.replace("<body>", '<body style="padding:22px;background:#fff">')); await im.wait_for_timeout(600)
            await im.screenshot(path=A.png, full_page=True)
        await br.close()
asyncio.run(main()); print("listo", A.salida, A.png)
