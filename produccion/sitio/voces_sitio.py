"""Narración del recorrido guiado del sitio de Apex Corporation (edge-tts), una frase por archivo.
python voces_sitio.py  →  servidor/apex/web/sitio/voz/{idioma}/{capitulo}-{n}.mp3 y voz/guion.json"""
import os, sys, json, asyncio, subprocess
import numpy as np
import edge_tts
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
from servidor.apex import sitio as guion_video          # el mismo guion que usa el servidor para el video

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "../../servidor/apex/web/sitio/voz")
PROXY = os.getenv("HTTPS_PROXY")
VOCES = {k: (v, f"{round((vel - 1) * 100):+d}%") for k, (v, vel) in guion_video.VOCES.items()}

# (capítulo, sección a mostrar, elemento a resaltar, frases por idioma)
CAPITULOS = [
    ("bienvenida", "#inicio", ".asistente", {
        "es": ["¡Hola! ¿Cómo está? Soy el asistente de Apex Corporation.", "En un par de minutos le muestro cómo la inteligencia artificial puede trabajar en su restaurante.", "Usted solo mire: yo le voy explicando."],
        "en": ["Hi! How are you? I'm the Apex Corporation assistant.", "In a couple of minutes, I'll show you how artificial intelligence can work in your restaurant.", "Just sit back and watch: I'll walk you through it."],
        "pt": ["Olá! Tudo bem? Sou o assistente da Apex Corporation.", "Em poucos minutos, vou mostrar como a inteligência artificial pode trabalhar no seu restaurante.", "É só assistir: eu vou explicando."]}),
    ("hacemos", "#hacemos", ".pilares", {
        "es": ["Creamos tecnología para restaurantes.", "Un mesero virtual que atiende en la mesa, y un canal de domicilios propio, sin comisiones.", "Lo dejamos funcionando a distancia, en toda Colombia y en otros países."],
        "en": ["We build technology for restaurants.", "A virtual waiter that serves at the table, and your own delivery channel, with no commissions.", "We set it up remotely, anywhere in Colombia and in other countries."],
        "pt": ["Criamos tecnologia para restaurantes.", "Um garçom virtual que atende na mesa e um canal de delivery próprio, sem comissões.", "Deixamos funcionando à distância, em toda a Colômbia e em outros países."]}),
    ("play", "#play", "#play .telefono", {
        "es": ["Este es Apex Play.", "El cliente escanea el código QR de la mesa y yo lo atiendo: le muestro la carta con fotos de cada plato y le recomiendo.", "Tomo el pedido por voz, lo envío directo a la cocina, y hablo seis idiomas."],
        "en": ["This is Apex Play.", "Your guest scans the QR code on the table and I take care of them: I show the menu with photos of every dish and make recommendations.", "I take the order by voice, send it straight to the kitchen, and I speak six languages."],
        "pt": ["Este é o Apex Play.", "O cliente escaneia o QR code da mesa e eu o atendo: mostro o cardápio com fotos de cada prato e faço recomendações.", "Anoto o pedido por voz, envio direto para a cozinha e falo seis idiomas."]}),
    ("domicilios", "#domicilios", "#domicilios .telefono", {
        "es": ["Y este es Apex Domicilios: su propio canal de domicilios.", "Sin pagar comisiones por cada pedido.", "Su cliente paga por Nequi o en efectivo, y sigue el pedido en vivo."],
        "en": ["And this is Apex Domicilios: your own delivery channel.", "No commissions on every order.", "Your customer pays with Nequi or cash, and tracks the order live."],
        "pt": ["E este é o Apex Domicilios: o seu próprio canal de delivery.", "Sem pagar comissão por pedido.", "O seu cliente paga pelo Nequi ou em dinheiro, e acompanha o pedido ao vivo."]}),
    ("restaurante", "#su-restaurante", ".formulario", {
        "es": ["Y ahora, lo mejor.", "Escriba aquí el nombre de su restaurante y tres de sus platos.", "Le muestro cómo se vería Apex funcionando en su propio negocio."],
        "en": ["And now, the best part.", "Type your restaurant's name and three of your dishes here.", "I'll show you how Apex would look running in your own business."],
        "pt": ["E agora, o melhor.", "Escreva aqui o nome do seu restaurante e três dos seus pratos.", "Vou mostrar como o Apex ficaria funcionando no seu próprio negócio."]}),
    ("trabajamos", "#trabajamos", ".pasos", {
        "es": ["Así trabajamos: conversamos, configuramos su carta y su voz, y en uno a dos días hábiles queda funcionando.", "Y lo acompañamos todos los días, de seis de la mañana a once de la noche."],
        "en": ["Here's how we work: we talk, we set up your menu and your voice, and in one to two business days you are up and running.", "And we support you every day, from six in the morning to eleven at night."],
        "pt": ["É assim que trabalhamos: conversamos, configuramos seu cardápio e sua voz, e em um a dois dias úteis está funcionando.", "E acompanhamos você todos os dias, das seis da manhã às onze da noite."]}),
    ("precios", "#precios", ".planes", {
        "es": ["Y los precios son sencillos.", "Apex Play cuesta ciento cincuenta mil pesos al mes durante su primer año, por lanzamiento.", "Apex Domicilios cuesta ciento veinte mil pesos al mes, y el primer mes es gratis.", "Sin costo de instalación y sin permanencia: cancela cuando quiera."],
        "en": ["And pricing is simple.", "Apex Play costs one hundred fifty thousand Colombian pesos a month for your first year, at our launch price.", "Apex Domicilios costs one hundred twenty thousand pesos a month, and the first month is free.", "No installation fee and no minimum term: cancel anytime."],
        "pt": ["E os preços são simples.", "O Apex Play custa cento e cinquenta mil pesos colombianos por mês no seu primeiro ano, preço de lançamento.", "O Apex Domicilios custa cento e vinte mil pesos por mês, e o primeiro mês é grátis.", "Sem custo de instalação e sem fidelidade: cancele quando quiser."]}),
    ("contacto", "#contacto", ".cierre .acciones", {
        "es": ["¿Hablamos de su restaurante?", "Escríbanos por WhatsApp o agende una reunión, presencial o virtual.", "Fue un gusto mostrarle Apex."],
        "en": ["Shall we talk about your restaurant?", "Message us on WhatsApp or book a meeting, in person or online.", "It was a pleasure showing you Apex."],
        "pt": ["Vamos falar sobre o seu restaurante?", "Fale conosco pelo WhatsApp ou agende uma reunião, presencial ou online.", "Foi um prazer mostrar a Apex para você."]}),
]

def duracion(f): return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f]))

def envolvente(f, por_segundo=25):
    """Volumen de la voz 25 veces por segundo (0 a 99): el orbe late con esto sin tener que analizar el audio en el teléfono."""
    crudo = subprocess.check_output(["ffmpeg", "-v", "error", "-i", f, "-f", "s16le", "-ac", "1", "-ar", "8000", "-"])
    x = np.frombuffer(crudo, dtype=np.int16).astype(np.float32) / 32768
    n = 8000 // por_segundo; x = x[: len(x) // n * n].reshape(-1, n)
    rms = np.sqrt((x ** 2).mean(axis=1)); tope = max(1e-4, float(np.percentile(rms, 95)))
    return [int(v) for v in np.clip(rms / tope * 99, 0, 99)]

async def decir(txt, idioma, crudo, final):
    voz, vel = VOCES[idioma]
    for intento in range(4):   # el servicio de voz a veces falla de forma pasajera
        try: await edge_tts.Communicate(txt, voz, rate=vel, proxy=PROXY).save(crudo); break
        except edge_tts.exceptions.NoAudioReceived:
            if intento == 3: raise
            await asyncio.sleep(2 * (intento + 1))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", crudo, "-af",
                    "silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                    "highpass=f=80,acompressor=threshold=-20dB:ratio=2.5,loudnorm=I=-16:TP=-1.5", "-ac", "1", "-ar", "24000", "-b:a", "48k", final], check=True)
    os.remove(crudo)

async def grabar():
    previo = {}
    try:
        for c in json.load(open(f"{SALIDA}/guion.json")):
            for idioma, fs in c["frases"].items():
                for n, f in enumerate(fs): previo[(c["id"], idioma, n)] = f
    except FileNotFoundError:
        pass
    guion = []
    for cap, seccion, resalta, frases in CAPITULOS:
        item = {"id": cap, "seccion": seccion, "resalta": resalta, "frases": {}}
        for idioma, lista in frases.items():
            os.makedirs(f"{SALIDA}/{idioma}", exist_ok=True)
            item["frases"][idioma] = []
            for n, txt in enumerate(lista):
                final = f"{SALIDA}/{idioma}/{cap}-{n}.mp3"
                viejo = previo.get((cap, idioma, n))
                if viejo and viejo["txt"] == txt and os.path.exists(final):      # igual que antes: no se regraba
                    item["frases"][idioma].append(viejo); continue
                print("grabando", cap, idioma, n, flush=True)
                await decir(txt, idioma, f"{SALIDA}/{idioma}/_crudo.mp3", final)
                item["frases"][idioma].append({"txt": txt, "src": f"/web/sitio/voz/{idioma}/{cap}-{n}.mp3", "dur": round(duracion(final), 2), "env": envolvente(final)})
        guion.append(item)
    json.dump(guion, open(f"{SALIDA}/guion.json", "w"), ensure_ascii=False, separators=(",", ":"))
    if os.getenv("VIDEO") != "1":
        return
    # Voz genérica del video «Mire Apex en su restaurante» (respaldo si el servidor no puede decir el nombre)
    video = {}
    for idioma in VOCES:
        video[idioma] = []
        for linea in guion_video.guion(idioma):
            final = f"{SALIDA}/{idioma}/video-{linea['escena']}.mp3"
            await decir(linea["txt"], idioma, f"{SALIDA}/{idioma}/_crudo.mp3", final)
            video[idioma].append({**linea, "src": f"/web/sitio/voz/{idioma}/video-{linea['escena']}.mp3"})
    json.dump(video, open(f"{SALIDA}/video.json", "w"), ensure_ascii=False, indent=1)
    for idioma in VOCES: print(idioma, round(sum(f["dur"] for c in guion for f in c["frases"][idioma]), 1), "s")

asyncio.run(grabar())
