"""Contrato de prestación de servicios comerciales para closers de venta de Apex (PDF en azul marino y dorado).
Modelo de suscripción (diciembre 2026): 100 % de la primera mensualidad pagada + 15 % de las 11 siguientes.
Uso: python contrato_closer.py <salida.pdf> [--nombre ... --cc ... --ciudad ... --codigo ... --correo ... --whatsapp ... --fecha ... --numero ...]
Sin datos, los campos quedan en línea para llenar a mano. Las condiciones comerciales están en el texto de las cláusulas 4, 5, 10 y 11."""
import os, argparse, asyncio
from html import escape

AQUI = os.path.dirname(os.path.abspath(__file__)) + "/"
FUENTES = open(AQUI + "../../videos/fuentes.html").read() + open(AQUI + "../expediente/fuentes_noir.html").read()
CHROME = next(c for c in ["/opt/pw-browsers/chromium", "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome", "/opt/pw-browsers/chromium-1194/chrome-linux/chrome"] if os.path.exists(c))

ap = argparse.ArgumentParser()
ap.add_argument("salida")
for k in ["nombre", "cc", "ciudad", "codigo", "correo", "whatsapp", "fecha", "numero"]:
    ap.add_argument("--" + k, default="")
A = ap.parse_args()
def campo(v): return f'<b class="v">{escape(v)}</b>' if v else '<span class="l"></span>'
def fila(etiqueta, v): return f'<div class="fila"><i>{etiqueta}</i>{campo(v)}</div>'

LOGO = ('<svg viewBox="0 0 100 100" width="46" height="46"><rect x="1" y="1" width="98" height="98" rx="18" fill="#16253d" stroke="#c9a86b" stroke-width="2"/>'
        '<path d="M27 73 L50 27 L73 73 M36 55 H64" stroke="#c9a86b" stroke-width="7" fill="none" stroke-linejoin="round"/></svg>')

CAPITULOS = [
  ("I", "Objeto y naturaleza del contrato", [
    ("Objeto", "EL CLOSER se obliga a prestar, con autonomía y por su propia cuenta, servicios de prospección, presentación y cierre de ventas de los productos de software e inteligencia artificial de APEX —Apex Play, Apex Domicilios y los demás que APEX autorice por escrito (en adelante, «LOS PRODUCTOS»)— a restaurantes y negocios del sector gastronómico (en adelante, «LOS CLIENTES»), de forma remota y dentro del territorio colombiano."),
    ("Naturaleza independiente", "Este contrato es de naturaleza civil y comercial. No genera relación laboral, subordinación, horario de trabajo, salario ni prestaciones sociales. EL CLOSER organiza libremente su tiempo, lugar y métodos de trabajo; utiliza sus propios equipos y medios (celular, computador e internet) y asume sus gastos. EL CLOSER es responsable de sus aportes al Sistema de Seguridad Social Integral y de sus obligaciones tributarias, en los términos que señale la ley."),
    ("Vigencia", "El contrato tiene una duración de seis (6) meses contados desde la fecha de inicio y se prorrogará automáticamente por periodos iguales, salvo que una de las partes manifieste por escrito su intención de no renovarlo."),
  ]),
  ("II", "Obligaciones de las partes", [
    ("Actividad mínima semanal", "EL CLOSER realizará como mínimo treinta (30) llamadas por semana calendario, de lunes a domingo, a restaurantes distintos y no asignados a otro closer, y las registrará todas en su reporte semanal, haya o no logrado hablar con el encargado. A partir de la tercera semana de vigencia, EL CLOSER agendará además como mínimo dos (2) demostraciones por semana con el dueño, gerente o administrador de un restaurante. EL CLOSER decide libremente los días, horas y lugar en que cumple esta actividad. Como referencia, APEX espera al menos dos (2) ventas cerradas al mes; no tener ninguna venta pagada durante tres (3) meses seguidos permite a APEX terminar el contrato en los términos de la cláusula 19."),
    ("Reporte semanal de llamadas", "Cada semana, a más tardar el domingo a las 8:00 p. m., EL CLOSER enviará a APEX, por WhatsApp o al correo apexcorporation@axtra.chat, el reporte de sus llamadas en un archivo de Excel (.xlsx), con una fila por llamada y la siguiente información por cada llamada: (a) fecha; (b) nombre del restaurante y ciudad; (c) nombre y cargo de la persona contactada; (d) teléfono de contacto; (e) estado: «INTERESADO», «NO INTERESADO» o «SIN CONTACTO» (no contestó o no se logró hablar con el encargado); y (f) observaciones: motivo de la respuesta y próximo paso acordado, por ejemplo la fecha de la reunión o de la demostración. La información reportada debe ser veraz y verificable; APEX podrá confirmarla directamente con los restaurantes."),
    ("Gestión de prospectos interesados", "Cuando un restaurante quede en estado «INTERESADO», EL CLOSER agendará una presentación o demostración, que podrá realizar por videollamada o WhatsApp con el material oficial, y hará el seguimiento hasta el cierre o la negativa definitiva. APEX brindará apoyo comercial cuando EL CLOSER lo solicite."),
    ("Reglas de venta", "EL CLOSER se obliga a: (a) ofrecer LOS PRODUCTOS únicamente con los precios, condiciones y materiales oficiales de APEX; (b) no conceder descuentos, plazos ni beneficios no autorizados por escrito; (c) no prometer funcionalidades, resultados ni tiempos distintos a los informados por APEX; (d) informar al cliente las condiciones vigentes de la suscripción: Apex Play cuesta ciento ochenta mil pesos ($180.000) al mes, con un precio de lanzamiento de ciento cincuenta mil pesos ($150.000) al mes durante sus primeros doce (12) meses; Apex Domicilios cuesta ciento veinte mil pesos ($120.000) al mes y su primer mes es gratis; no hay costo de instalación ni permanencia mínima; la mensualidad se paga por adelantado y, si no se paga dentro de los cinco (5) días siguientes a su fecha, el servicio se pausa; y los meses ya pagados no se devuelven; (e) identificarse siempre como closer de APEX y tratar a los clientes con respeto, sin desacreditar a la competencia; y (f) registrar cada venta cerrada enviando a APEX los datos del restaurante y de su responsable, el producto, el número de mesas cuando aplique y su código de closer."),
    ("Manejo de dinero", "Todo pago de LOS CLIENTES se realizará exclusivamente a las cuentas de APEX. EL CLOSER no está autorizado para recibir dinero, anticipos ni pagos de ningún tipo a nombre de APEX. Si EL CLOSER recibe dinero de clientes, se apropia de sumas de APEX o incurre en cualquier otra conducta ilegal o fraudulenta, APEX terminará el contrato de inmediato, exigirá la devolución de esas sumas y presentará la denuncia penal correspondiente ante las autoridades competentes, sin perjuicio de las demás acciones legales a que haya lugar."),
    ("Obligaciones de APEX", "APEX se obliga a: (a) entregar a EL CLOSER su código personal, el acceso a la demostración, el material de venta y la tabla de precios vigente; (b) brindar apoyo comercial por WhatsApp o correo, de lunes a domingo entre las 6:00 a. m. y las 11:00 p. m.; (c) dejar funcionando, a distancia, LOS PRODUCTOS vendidos dentro de uno (1) a dos (2) días hábiles después de recibir del cliente su carta, sus precios y sus fotos; (d) informar a EL CLOSER cuando se confirme el pago de cada venta; y (e) liquidar y pagar las comisiones en los términos de este contrato."),
  ]),
  ("III", "Comisiones", [
    ("Valor de las comisiones", "Como única remuneración, por cada cliente cuya venta haya cerrado, EL CLOSER recibirá: (a) <b>Primera mensualidad:</b> el cien por ciento (100&nbsp;%) del valor de la primera mensualidad efectivamente pagada por el cliente; y (b) <b>Mensualidades siguientes:</b> el quince por ciento (15&nbsp;%) de cada una de las once (11) mensualidades siguientes efectivamente pagadas por el cliente, de modo que la comisión cubre los primeros doce (12) meses pagados de cada cliente. En Apex Domicilios, el mes de prueba gratis no genera comisión: la primera mensualidad es la primera que el cliente paga. Las mensualidades posteriores a la duodécima no generan comisión. Las comisiones se calculan sin incluir impuestos ni otros servicios."),
    ("Causación de la comisión", "La comisión se causa mes a mes, únicamente por cada mensualidad que el cliente haya pagado a APEX en su totalidad. Las llamadas, demostraciones, prospectos interesados o pruebas gratis sin pago no generan remuneración. Si el cliente no paga o cancela la suscripción, no se causa comisión por esos meses. Si el cliente cancela o deja de pagar antes de pagar su segunda mensualidad, el valor de la comisión de la primera mensualidad se descontará de las comisiones siguientes de EL CLOSER. La comisión del quince por ciento (15&nbsp;%) se causa mientras este contrato esté vigente, salvo lo previsto en la cláusula 19."),
    ("Plazo y forma de pago", "APEX pagará cada comisión en un plazo de entre ocho (8) y quince (15) días calendario, contados desde la fecha en que el cliente pague la mensualidad que la genera, mediante transferencia bancaria o Nequi y previa presentación de la cuenta de cobro de EL CLOSER. APEX practicará las retenciones que ordene la ley."),
    ("Atribución de clientes", "Cada venta se atribuye al closer cuyo código quede registrado primero en la base de APEX. Los restaurantes reportados por EL CLOSER en estado «INTERESADO» quedan asignados a su nombre por sesenta (60) días; si la venta se cierra en ese plazo, la comisión le corresponde aunque APEX intervenga en el cierre. En caso de conflicto entre closers, APEX decidirá según la fecha del primer reporte."),
    ("Política de devoluciones", "APEX no devuelve a LOS CLIENTES las mensualidades ya pagadas. El cliente puede cancelar cuando quiera, avisando antes de su siguiente fecha de cobro, y el servicio sigue activo hasta el final del mes pagado. EL CLOSER deberá informarlo al cliente antes del cierre y no podrá ofrecer devoluciones, garantías de reembolso ni permanencias distintas. Salvo el descuento previsto en la cláusula 11, una comisión ya pagada no se ve afectada si el cliente cancela después."),
  ]),
  ("IV", "Confidencialidad, propiedad y datos", [
    ("Confidencialidad", "EL CLOSER guardará reserva sobre toda la información no pública de APEX a la que acceda: precios internos, márgenes, clientes y prospectos, demostraciones, material de capacitación, estrategias comerciales y funcionamiento de LOS PRODUCTOS. No podrá revelarla, copiarla ni usarla para fines distintos a este contrato. Esta obligación se mantiene durante tres (3) años después de terminado el contrato."),
    ("No desvío de clientes", "Durante la vigencia del contrato y por doce (12) meses después de su terminación, EL CLOSER no ofrecerá a los clientes y prospectos que conoció por medio de APEX productos o servicios competidores, ni los inducirá a terminar su relación con APEX."),
    ("Propiedad intelectual y uso de marca", "Las marcas, nombres, logotipos, personajes (incluido «Orbi»), software, imágenes, videos y materiales de venta son propiedad exclusiva de APEX. EL CLOSER solo podrá usarlos para la promoción autorizada, sin modificarlos, y no podrá crear perfiles, páginas o anuncios a nombre de APEX sin autorización escrita. Tampoco intentará acceder al código, los servidores o los sistemas internos de APEX."),
    ("Protección de datos personales", "EL CLOSER tratará los datos de los restaurantes y de sus representantes conforme a la Ley 1581 de 2012, solo para los fines de este contrato, y no enviará mensajes masivos ni no solicitados. EL CLOSER autoriza a APEX a tratar sus datos personales para la gestión del contrato y el pago de comisiones."),
  ]),
  ("V", "Terminación y disposiciones finales", [
    ("Terminación", "Cualquiera de las partes podrá terminar el contrato en cualquier momento, con aviso escrito de ocho (8) días calendario. APEX podrá terminarlo de inmediato, sin indemnización, si EL CLOSER: (a) no cumple la actividad mínima o no envía el reporte durante dos (2) semanas consecutivas, o no tiene ninguna venta pagada durante tres (3) meses seguidos; (b) reporta información falsa; (c) recibe dinero de clientes o incurre en cualquier conducta ilegal o fraudulenta; o (d) incumple las cláusulas 15, 16 o 17. Al terminar, los prospectos asignados quedan liberados, EL CLOSER devolverá o eliminará el material de APEX y APEX pagará las comisiones causadas hasta la fecha de terminación, incluida la de la primera mensualidad de las ventas cerradas por EL CLOSER que el cliente pague dentro de los treinta (30) días siguientes. Si APEX termina el contrato o decide no renovarlo sin que exista alguna de las causales anteriores, seguirá pagando la comisión del quince por ciento (15&nbsp;%) de los clientes cerrados por EL CLOSER hasta completar sus doce (12) meses pagados. Si la terminación la decide EL CLOSER, o se debe a alguna de las causales anteriores, la comisión del quince por ciento (15&nbsp;%) termina en la fecha de terminación."),
    ("Cláusula penal", "El incumplimiento de las cláusulas 8, 15, 16 o 17 obligará a EL CLOSER a pagar a APEX, a título de pena, la suma de dos millones de pesos ($2.000.000), sin perjuicio del cobro de los perjuicios adicionales que se demuestren."),
    ("Disposiciones finales", "(a) Este contrato se rige por las leyes de la República de Colombia. (b) Las diferencias se resolverán primero por arreglo directo dentro de los quince (15) días siguientes a su notificación y, en su defecto, mediante conciliación. (c) Las notificaciones se harán por escrito a los correos o números de WhatsApp registrados en el cuadro de datos. (d) Las partes aceptan la firma por medios electrónicos, incluida la respuesta «ACEPTO» por WhatsApp o correo, conforme a la Ley 527 de 1999. (e) Este documento reemplaza cualquier acuerdo verbal o mensaje anterior sobre la misma materia."),
  ]),
]
EXTRA = {
  4: '<div class="clave"><div><strong>30</strong><span>llamadas por semana</span></div><div><strong>Dom. 8 p. m.</strong><span>entrega del reporte semanal</span></div><div><strong>2</strong><span>demostraciones por semana (desde la 3.ª)</span></div><div><strong>2 al mes</strong><span>ventas de referencia</span></div></div>',
  10: '<div class="clave"><div><strong>100&nbsp;%</strong><span>de la primera mensualidad pagada</span></div><div><strong>15&nbsp;%</strong><span>de las 11 mensualidades siguientes</span></div><div><strong>$397.500</strong><span>por cliente de Apex Play en su primer año</span></div><div><strong>8 a 15 días</strong><span>pago tras el pago del cliente</span></div></div>',
}

n = 0; cuerpo = ""
for num, titulo, clausulas in CAPITULOS:
    cuerpo += f'<div class="cap"><small>CAPÍTULO {num}</small><h2>{titulo}</h2></div>'
    for t, texto in clausulas:
        n += 1
        cuerpo += f'<p class="cl"><b class="n">Cláusula {n}.</b> <b class="t">{t.upper()}.</b> {texto}</p>' + EXTRA.get(n, "")

CSS = """<style>
@page { size: Letter; }
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font: 9.1pt/1.45 "Figtree", sans-serif; color: #1d2738; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.portada { background: #0f1b2e; color: #fff; border-radius: 10px; padding: 22px 26px 24px; position: relative; overflow: hidden; }
.portada::after { content: ""; position: absolute; right: -150px; bottom: -150px; width: 240px; height: 240px; border: 1.5px solid rgba(201,168,107,.35); border-radius: 50%; }
.marca { display: flex; align-items: center; gap: 12px; }
.marca b { display: block; letter-spacing: .32em; font-size: 9.6pt; font-weight: 700; }
.marca span { display: block; font-size: 6.6pt; letter-spacing: .26em; color: #c9a86b; margin-top: 3px; font-weight: 700; }
.portada h1 { font: italic 700 23pt/1.12 "Playfair Display", Georgia, serif; margin: 20px 0 8px; max-width: 5.2in; }
.portada .sub { font-size: 7.4pt; letter-spacing: .3em; color: #d9bf8c; font-weight: 700; }
.portada .num { position: absolute; top: 24px; right: 26px; text-align: right; font-size: 7.6pt; color: #c9d3e0; line-height: 2; }
.portada .num b { color: #fff; }
.datos { display: grid; grid-template-columns: 1fr 1fr; margin: 12px 0 10px; border: 1px solid #d8c49b; border-radius: 8px; overflow: hidden; background: #fcfaf5; }
.datos > div { padding: 10px 14px 12px; } .datos > div + div { border-left: 1px solid #e6d7b8; }
.datos h4 { font-size: 7.2pt; letter-spacing: .28em; color: #a8823f; margin-bottom: 5px; }
.fila { display: flex; gap: 6px; font-size: 8.5pt; margin: 4px 0; align-items: baseline; }
.fila i { font-style: normal; color: #5d6b80; min-width: 96px; }
.fila .l { flex: 1; border-bottom: 1px solid #9aa6b8; height: 11px; }
.fila .v { flex: 1; color: #0f1b2e; }
.intro { text-align: justify; }
.cap { margin: 12px 0 6px; break-after: avoid; }
.cap small { display: block; font-size: 6.8pt; letter-spacing: .32em; color: #a8823f; font-weight: 700; }
.cap h2 { font: italic 700 14pt "Playfair Display", Georgia, serif; color: #0f1b2e; padding-bottom: 4px; border-bottom: 1.2px solid #c9a86b; }
.cl { margin: 0 0 6px; text-align: justify; }
.cl b.n { color: #a8823f; } .cl b.t { color: #0f1b2e; letter-spacing: .02em; }
.clave { display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid #0f1b2e; border-radius: 8px; overflow: hidden; margin: 1px 0 9px; break-inside: avoid; }
.clave div { padding: 7px 12px 8px; } .clave div + div { border-left: 1px solid #d9dfe8; }
.clave div:nth-child(2) { background: #0f1b2e; border-left: 0; } .clave div:nth-child(2) strong { color: #d9bf8c; } .clave div:nth-child(2) span { color: #c9d3e0; }
.clave strong { display: block; font-size: 12.5pt; font-weight: 800; color: #0f1b2e; } .clave span { font-size: 7.4pt; color: #5d6b80; }
.cierre { margin-top: 8px; text-align: justify; break-inside: avoid; }
.firmas { display: grid; grid-template-columns: 1fr 1fr; gap: 44px; margin-top: 6px; break-inside: avoid; }
.firmas > div { font-size: 8.3pt; line-height: 1.6; }
.firmas .raya { height: 42px; border-bottom: 1.2px solid #0f1b2e; margin-bottom: 5px; }
.firmas h5 { font-size: 7.2pt; letter-spacing: .26em; color: #a8823f; margin-bottom: 3px; }
.anexo { break-before: page; }
.anexo .linea { display: flex; gap: 18px; font-size: 8.5pt; margin: 4px 0 10px; } .anexo .linea span { flex: 1; } .anexo .linea .l { display: inline-block; width: 60%; border-bottom: 1px solid #9aa6b8; height: 10px; }
table { width: 100%; border-collapse: collapse; font-size: 8pt; }
th { background: #0f1b2e; color: #fff; font-weight: 700; padding: 6px 6px; text-align: left; font-size: 7.2pt; letter-spacing: .03em; }
td { border: 1px solid #c8cfda; height: 27px; padding: 3px 6px; vertical-align: middle; }
td.c { text-align: center; color: #a8823f; font-weight: 700; } td.est { font-size: 7.4pt; white-space: nowrap; }
.cb { display: inline-block; width: 8px; height: 8px; border: 1px solid #0f1b2e; vertical-align: -1px; }
.nota { font-size: 7.6pt; color: #5d6b80; margin-top: 6px; }
.resumen { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-top: 10px; }
.resumen div { border: 1px solid #d8c49b; border-radius: 6px; padding: 7px 10px; font-size: 7.6pt; color: #5d6b80; background: #fcfaf5; }
.resumen div b { display: block; height: 16px; border-bottom: 1px solid #9aa6b8; margin-top: 6px; }
.com td { height: 24px; } td.oro { color: #a8823f; font-weight: 800; }
</style>"""

HTML = f"""<!doctype html><html><head><meta charset="utf-8">{FUENTES}{CSS}</head><body>
<div class="portada">
  <div class="marca">{LOGO}<div><b>APEX CORPORATION</b><span>SOFTWARE E INTELIGENCIA ARTIFICIAL</span></div></div>
  <div class="num">CONTRATO N.º <b>{escape(A.numero) if A.numero else "________"}</b><br>FECHA DE INICIO <b>{escape(A.fecha) if A.fecha else "________"}</b></div>
  <h1>Contrato de prestación de servicios comerciales</h1>
  <div class="sub">CLOSER DE VENTAS · MODALIDAD REMOTA · COMISIÓN SOBRE SUSCRIPCIONES</div>
</div>
<div class="datos">
  <div><h4>APEX</h4>{fila("Marca", "APEX CORPORATION")}{fila("Firma por APEX", "Felipe Henao · socio fundador")}{fila("Domicilio", "Tuluá, Valle del Cauca")}{fila("Correo", "apexcorporation@axtra.chat")}{fila("WhatsApp", "310 789 7960")}</div>
  <div><h4>EL CLOSER</h4>{fila("Nombre", A.nombre)}{fila("C.C.", A.cc)}{fila("Ciudad / zona", A.ciudad)}{fila("Código de closer", A.codigo)}{fila("Correo", A.correo)}{fila("WhatsApp", A.whatsapp)}</div>
</div>
<p class="intro">Entre los suscritos, de una parte, <b>APEX CORPORATION</b>, marca de software e inteligencia artificial para restaurantes, con domicilio en Tuluá (Valle del Cauca), en adelante «APEX», representada en este acto por <b>FELIPE HENAO</b>, en su calidad de socio fundador y uno de sus principales dueños, quien actúa en nombre y por cuenta de APEX; y de otra parte, la persona identificada como closer en el cuadro de datos, en adelante «EL CLOSER», se celebra el presente contrato de prestación de servicios comerciales, que se rige por las siguientes cláusulas:</p>
{cuerpo}
<p class="cierre">En constancia, las partes firman el presente contrato en la fecha de inicio indicada. EL CLOSER declara que lo leyó, lo entendió y lo acepta en su totalidad.</p>
<div class="firmas">
  <div><div class="raya"></div><h5>EL CLOSER</h5>Nombre: {escape(A.nombre) if A.nombre else ""}<br>C.C.: {escape(A.cc) if A.cc else ""}<br>Fecha:</div>
  <div><div class="raya"></div><h5>APEX CORPORATION</h5>Felipe Henao<br>Socio fundador, en nombre de APEX<br>Fecha:</div>
</div>
</body></html>"""

PIE = ('<div style="width:100%;font-family:Arial,Helvetica,sans-serif;font-size:7px;color:#7a8698;padding:0 17mm;display:flex;justify-content:space-between;align-items:center">'
       '<span style="letter-spacing:.2em;color:#a8823f;font-weight:700">APEX CORPORATION</span><span>Contrato de prestación de servicios comerciales · Closer de ventas</span>'
       '<span>Iniciales: ______ / ______ &nbsp;·&nbsp; Página <span class="pageNumber"></span> de <span class="totalPages"></span></span></div>')

async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        br = await p.chromium.launch(executable_path=CHROME); pg = await br.new_page()
        await pg.set_content(HTML); await pg.wait_for_timeout(600)
        await pg.pdf(path=A.salida, format="Letter", print_background=True, display_header_footer=True, header_template="<div></div>", footer_template=PIE,
                     margin={"top": "15mm", "bottom": "18mm", "left": "17mm", "right": "17mm"})
        await br.close()
asyncio.run(main()); print("listo", A.salida)
