/* Apex Play · el orbe de voz (motor económico de Axtra).
 *
 * El teléfono escucha y, cuando el cliente termina de hablar, manda ese pedacito de audio a la puerta.
 * Axtra lo entiende (Groq Whisper), piensa (Groq) y responde con voz (Google). Las frases fijas
 * (saludo, «Muy buena elección», despedida…) ya están grabadas: suenan al instante y no cuestan.
 * Nada de lo que dice el orbe se muestra escrito: solo se escucha.
 * Si el cliente le habla encima mientras el orbe habla, el orbe se calla y lo escucha (sin tocar nada).
 *
 * Uso en el menú de cualquier restaurante:
 *   <script src="https://api.axtra.chat/web/apex-voz.js"></script>
 *   const orbe = new ApexVoz({ api: "https://api.axtra.chat", restaurante: "demo", mesa: "1" });
 *   orbe.onestado = (e) => ...;   // "conectando" | "escuchando" | "oyendo" | "pensando" | "hablando" | "dormido" | "apagado"
 *   orbe.onnivel = (n) => ...;    // 0..1 para animar el orbe (voz del cliente o del orbe)
 *   orbe.onpedido = (p) => ...;   // {platos, total, total_numero} cuando cambia el pedido
 *   orbe.onsinvoz = () => ...;    // falló la voz o se acabó el saldo del mes: mostrar «Llamar al mesero»
 *   orbe.onerror = (msg) => ...;
 *   orbe.ontexto = (t, quien) => ...;  // lo que dijo el orbe ("orbe") o lo que se le entendió al cliente ("cliente")
 *   orbe.onsinmic = () => ...;    // no dio permiso del micrófono: sigue funcionando con botones y voz del orbe
 *   orbe.silencio = true;         // el orbe no suena (solo texto)
 *   botonComenzar.onclick = () => orbe.iniciar();     // debe ser un toque (permiso de audio y micrófono)
 *   botonPedir.onclick = () => orbe.pedirPlato("ajiaco");
 *   botonQuitar.onclick = () => orbe.quitarPlato("ajiaco");
 *   botonConfirmar.onclick = async () => { const r = await orbe.confirmar(); if (r.oferta) ...ofrecer...; };
 *   botonPedirTodo.onclick = () => orbe.pedirTodo();
 *   botonMesero.onclick = () => orbe.llamarMesero();
 */
(function () {
  "use strict";
  const CLAVE = (r, m) => `apex:${r}:${m}`;
  const HZ = 16000;
  // ¿Lo que dijo el orbe termina en pregunta? (¿…?, ？ en japonés) Entonces espera la respuesta sin que lo toquen.
  const esPregunta = (t) => /[?？]["»”)\s]*$/.test(String(t || "").trim());
  const ESPERA_RESPUESTA = 5000, ESPERA_TOQUE = 8000;                                    // lo que necesita el oído: 16 kHz, mono

  /* Junta los pedacitos del micrófono y arma un WAV (16 kHz, 16 bits). El WAV lo entiende cualquier
     servidor y no depende del grabador del navegador (MediaRecorder), que en algunos celulares deja el audio incompleto. */
  function wav(trozos, hzOrigen) {
    let n = 0; for (const t of trozos) n += t.length;
    const todo = new Float32Array(n); let o = 0; for (const t of trozos) { todo.set(t, o); o += t.length; }
    const paso = hzOrigen / HZ, largo = Math.floor(n / paso), datos = new DataView(new ArrayBuffer(44 + largo * 2));
    const txt = (p, s) => { for (let i = 0; i < s.length; i++) datos.setUint8(p + i, s.charCodeAt(i)); };
    txt(0, "RIFF"); datos.setUint32(4, 36 + largo * 2, true); txt(8, "WAVE"); txt(12, "fmt ");
    datos.setUint32(16, 16, true); datos.setUint16(20, 1, true); datos.setUint16(22, 1, true);
    datos.setUint32(24, HZ, true); datos.setUint32(28, HZ * 2, true); datos.setUint16(32, 2, true); datos.setUint16(34, 16, true);
    txt(36, "data"); datos.setUint32(40, largo * 2, true);
    for (let i = 0; i < largo; i++) {                   // promedio simple al bajar de 48 kHz a 16 kHz
      const a = Math.floor(i * paso), b = Math.min(n, Math.floor((i + 1) * paso)); let s = 0;
      for (let j = a; j < b; j++) s += todo[j];
      const v = Math.max(-1, Math.min(1, s / Math.max(1, b - a)));
      datos.setInt16(44 + i * 2, v < 0 ? v * 0x8000 : v * 0x7fff, true);
    }
    return new Blob([datos], { type: "audio/wav" });
  }
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));

  class ApexVoz {
    /* modo "tocar": el orbe escucha solo cuando el cliente lo toca (una frase), así no oye a la mesa de al lado.
       modo "continuo": escucha todo el tiempo. */
    constructor({ api, restaurante, mesa, idioma = "", modo = "tocar" }) {
      Object.assign(this, { api: api.replace(/\/$/, ""), restaurante, mesa, idioma, modo });
      this.estado = "apagado"; this.frases = {}; this.ocupado = false; this.despedida = false;
      for (const k of ["onestado", "onnivel", "onerror", "onpedido", "onsinvoz", "ontexto", "onsinmic"]) this[k] = () => {};
      this.silencio = false;
    }

    _estado(e) { if (e !== this.estado) { this.estado = e; this.onestado(e); } }

    async _post(ruta, cuerpo, extra = {}) {
      const r = await fetch(this.api + ruta, { method: "POST", ...extra,
        headers: { "Content-Type": "application/json", ...(extra.headers || {}) },
        body: extra.body !== undefined ? extra.body : JSON.stringify(cuerpo) });
      const datos = await r.json().catch(() => ({}));
      if (!r.ok) throw Object.assign(new Error(datos.error || `error ${r.status}`), { status: r.status });
      return datos;
    }
    _cred() { return { sesion: this.s.sesion, secreto: this.s.secreto }; }

    async _sesion() {
      let anterior = null;
      try { anterior = JSON.parse(sessionStorage.getItem(CLAVE(this.restaurante, this.mesa)) || "null"); } catch {}
      this.s = await this._post("/v1/sesion", { restaurante: this.restaurante, mesa: this.mesa, anterior, idioma: this.idioma });
      try { sessionStorage.setItem(CLAVE(this.restaurante, this.mesa), JSON.stringify(this._cred())); } catch {}
      if (this.onsesion) this.onsesion(this.s);           // p. ej. «Persona 2»: cada persona de la mesa pide desde su celular
      if (this.s.sin_voz) this.onsinvoz();
    }

    /* 1. «Toque para comenzar»: sesión, micrófono, frases grabadas y saludo. */
    async iniciar({ saludo = true } = {}) {
      if (this.s) { if (this.estado === "dormido") this._escuchar(); return; }
      this._estado("conectando");
      try {
        // El audio se desbloquea dentro del toque (Android/iPhone lo exigen)
        this.ctx = new (window.AudioContext || window.webkitAudioContext)(); this.ctx.resume();
        this.altavoz = new Audio(); this.altavoz.playsInline = true;
        await this._sesion();
        try {          // sin micrófono también sirve: el cliente pide con botones y el orbe le habla
          this.mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
          this.anMic = this.ctx.createAnalyser(); this.anMic.fftSize = 1024;
          const fuente = this.ctx.createMediaStreamSource(this.mic);
          fuente.connect(this.anMic);
          // Toma el sonido crudo del micrófono: guarda siempre el último medio segundo (para no cortar la primera sílaba)
          this.proc = this.ctx.createScriptProcessor(4096, 1, 1);
          this.previo = []; this.pcm = null;
          this.proc.onaudioprocess = (e) => {
            const t = new Float32Array(e.inputBuffer.getChannelData(0));
            if (this.pcm) this.pcm.push(t);
            else { this.previo.push(t); while (this.previo.length * 4096 > this.ctx.sampleRate * 0.5) this.previo.shift(); }
          };
          fuente.connect(this.proc); this.proc.connect(this.ctx.destination);      // la salida va en silencio
        } catch { this.mic = null; this.onsinmic(); }
        this._precargar();
        this.vigia = setInterval(() => this._vigilar(), 60);
        if (saludo) await this._decir({ frase: this.s.frases.saludo, texto: this.s.saludo });
        this._despues();
      } catch (e) {
        this.onerror(e.status === 403 ? "La mesa está cerrada. Pida al mesero que la abra."
                   : e.status === 409 ? "Esta mesa ya tiene el máximo de personas conectadas."
                   : e.name === "NotAllowedError" ? "Permita el micrófono para hablar con el orbe." : "No pude iniciar el orbe: " + e.message);
        this.terminar("error al iniciar");
      }
    }

    /* Descarga una vez las frases fijas: después suenan sin esperar. */
    _precargar() {
      for (const url of Object.values(this.s.frases)) {
        if (this.frases[url]) continue;
        this.frases[url] = fetch(this.api + url).then((r) => r.ok ? r.blob() : null)
          .then((b) => b && URL.createObjectURL(b)).catch(() => null);
      }
    }

    /* Reproduce lo que manda la puerta: una frase grabada (URL) o un audio nuevo (base64). */
    async _decir(res) {
      let url = null, temporal = false;
      if (res.frase) url = await (this.frases[res.frase] || (this.frases[res.frase] = fetch(this.api + res.frase)
        .then((r) => r.ok ? r.blob() : null).then((b) => b && URL.createObjectURL(b)).catch(() => null)));
      else if (res.audio) { url = URL.createObjectURL(new Blob([Uint8Array.from(atob(res.audio), (c) => c.charCodeAt(0))], { type: "audio/mpeg" })); temporal = true; }
      if (res.texto) this.ontexto(res.texto, "orbe");
      if (!url || this.silencio) { if (temporal && url) URL.revokeObjectURL(url); if (res.sin_voz) this.onsinvoz(); return; }
      this._estado("hablando");
      this.envolvente = null; this.corte = 0; this.inicioHabla = Date.now();
      this._envolvente(url);
      await new Promise((listo) => {
        this.alTerminar = listo;
        this.altavoz.onended = this.altavoz.onerror = () => listo();
        this.altavoz.src = url; this.altavoz.play().catch(() => listo());
      });
      this.alTerminar = null;
      this.silencioHasta = Date.now() + 700;
      if (temporal) URL.revokeObjectURL(url);
      if (res.sin_voz) this.onsinvoz();
    }

    _callar() { if (this.altavoz) { this.altavoz.pause(); if (this.alTerminar) this.alTerminar(); } }

    /* Qué tan fuerte suena el orbe en cada momento (cada 50 ms) de lo que va a decir. Sirve para distinguir
       el eco de su propia voz en el micrófono de la voz del cliente que le habla encima. */
    async _envolvente(url) {
      if (!this.mic || !this.ctx) return;
      try {
        const datos = await (await fetch(url)).arrayBuffer();
        const audio = await new Promise((ok, mal) => this.ctx.decodeAudioData(datos, ok, mal));
        const canal = audio.getChannelData(0), paso = Math.floor(audio.sampleRate * 0.05), env = new Float32Array(Math.ceil(canal.length / paso));
        for (let i = 0; i < env.length; i++) {
          let s = 0; const a = i * paso, b = Math.min(canal.length, a + paso);
          for (let j = a; j < b; j++) s += canal[j] * canal[j];
          env[i] = Math.sqrt(s / Math.max(1, b - a));
        }
        if (this.altavoz && this.altavoz.src === url) this.envolvente = env;
      } catch { /* sin envolvente: se usa un umbral más alto */ }
    }

    /* El cliente le habló encima: el orbe se calla y empieza a grabar de una vez (con lo último que se oyó,
       para no perder el comienzo de la frase). */
    _interrumpir() {
      this.corte = 0; this.interrumpio = true; this.esperaRespuesta = false; this.quiereHablar = false;
      const previo = this.previo.slice(-Math.max(1, Math.ceil(this.ctx.sampleRate * 0.35 / 4096)));
      this._callar();
      this.pcm = previo; this.previo = [];
      this.inicioGrab = this.ultimaVoz = Date.now(); this.pico = 0; this.despedida = false;
      this._estado("oyendo");
    }

    _escuchar(ventana = ESPERA_TOQUE) {
      if (!this.mic) { this._estado("listo"); return; }
      this.ventana = ventana;
      this.ultimaVoz = this.inicioEscucha = Date.now(); this.voz = 0; this._estado("escuchando");
    }

    /* Después de hablar: en modo "tocar" queda listo (no escucha) hasta que lo vuelvan a tocar. */
    _despues() {
      if (this.estado === "oyendo") return;                 // le hablaron encima: ya está grabando
      if (this.quiereHablar) { this.quiereHablar = false; this.silencioHasta = 0; return this._escuchar(); }   // lo tocaron mientras hablaba
      if (this.modo === "continuo") return this._escuchar();
      if (this.esperaRespuesta) { this.esperaRespuesta = false; return this._escuchar(ESPERA_RESPUESTA); }  // hizo una pregunta
      this._estado("listo");
    }

    /* El cliente tocó el orbe: escucha una frase. Si el orbe estaba hablando, se calla y escucha. */
    async hablar() {
      if (!this.s) { await this.iniciar({ saludo: false }); if (!this.s) return; }
      if (!this.mic) { this.onsinmic(); return; }
      if (this.estado === "hablando" || this.ocupado) { this.quiereHablar = true; this._callar(); return; }   // escucha apenas se calle
      if (["listo", "dormido"].includes(this.estado)) { this.silencioHasta = 0; this._escuchar(); }
      else if (this.estado === "escuchando") this._estado("listo");             // tocar otra vez: deja de escuchar
    }

    /* Otro idioma: desde ahí el orbe habla, entiende y muestra la carta en ese idioma. */
    async cambiarIdioma(idioma) {
      this.idioma = idioma;
      if (!this.s) return null;
      const r = await this._post("/v1/idioma", { ...this._cred(), idioma });
      Object.assign(this.s, { frases: r.frases, saludo: r.saludo }); this._precargar();
      return r;
    }
    async saludar() { if (!this.s) return; this._callar(); await this._decir({ frase: this.s.frases.saludo, texto: this.s.saludo }); this._despues(); }

    _nivel(an) {
      const d = new Float32Array(an.fftSize); an.getFloatTimeDomainData(d);
      let s = 0; for (const v of d) s += v * v; return Math.sqrt(s / d.length);
    }

    /* Cada 60 ms: ¿el cliente empezó o terminó de hablar? ¿interrumpe al orbe? */
    _vigilar() {
      const habla = () => 0.35 + 0.3 * Math.abs(Math.sin(Date.now() / 90)) * Math.abs(Math.sin(Date.now() / 230));   // el orbe late mientras habla
      if (!this.mic) { this.onnivel(this.estado === "hablando" ? habla() : 0); return; }
      const rms = this._nivel(this.anMic), ahora = Date.now();
      if (this.base === undefined) { this.base = 0.008; this.medidas = 0; }
      if (this.estado === "escuchando" && rms < this.base * 2.5) {           // aprende el ruido del lugar
        this.base = this.base * 0.95 + Math.max(0.004, rms) * 0.05;
      }
      const umbral = Math.max(0.02, this.base * 3.5);          // voz cercana al teléfono, no la de la mesa de al lado
      this.onnivel(this.estado === "hablando" ? habla() : Math.min(1, rms * 8));

      if (this.estado === "hablando" && this.proc && !this.silencio) {
        // ¿El cliente le habla encima? Se compara lo que entra al micrófono con lo fuerte que suena el orbe en ese
        // momento: el eco de su propia voz sube y baja con ella; la voz del cliente se sale de ese patrón.
        let sale = 0.12;                                                             // sin envolvente: se supone que suena
        const env = this.envolvente;
        if (env) { const i = Math.floor((this.altavoz.currentTime || 0) / 0.05); sale = 0;
          for (let k = Math.max(0, i - 5); k <= Math.min(env.length - 1, i + 1); k++) sale = Math.max(sale, env[k]); }   // el eco llega con retraso
        if (this.eco === undefined) this.eco = 0.15;
        const eco = this.eco * Math.max(sale, 0.02);
        const encima = rms > Math.max(umbral * 1.5, eco * 3 + umbral * 0.5);
        if (ahora - this.inicioHabla < 500) {                                        // primer medio segundo: aprende el eco
          if (sale > 0.03) this.eco = Math.min(2, Math.max(this.eco * 0.9, rms / sale));
          return;
        }
        // Sigue el eco despacio y solo con lo que parece eco (no con el comienzo de la voz del cliente, que lo subiría)
        if (!encima && sale > 0.03 && rms / sale < this.eco * 1.5) this.eco = Math.min(2, this.eco * 0.98 + (rms / sale) * 0.02);
        this.corte = encima ? (this.corte || 0) + 60 : Math.max(0, (this.corte || 0) - 30);
        if (this.corte >= 300) return this._interrumpir();                          // ~0,3 s de voz encima: se calla
        return;
      }
      if (this.estado === "escuchando") {
        if (ahora < (this.silencioHasta || 0)) { this.voz = 0; return; }             // eco de lo que el orbe acaba de decir
        this.voz = rms > umbral ? this.voz + 60 : 0;
        if (this.voz >= 180) return this._grabar();
        if (this.modo !== "continuo") { if (ahora - this.inicioEscucha > (this.ventana || ESPERA_TOQUE)) this._estado("listo"); return; }   // no habló
        const quieto = ahora - this.ultimaVoz;
        if (this.despedida && quieto > 10000) return this.terminar("pedido enviado");   // 4. se apaga solo
        if (!this.despedida && quieto > 45000) { this._estado("dormido"); }              // toque el orbe para seguir
      } else if (this.estado === "oyendo") {
        // Fin de la frase: cuando la voz de quien habla (cerca del celular) baja, aunque siga el ruido del restaurante.
        this.pico = Math.max((this.pico || umbral) * 0.997, rms);
        if (rms > Math.max(umbral, this.pico * 0.3)) this.ultimaVoz = ahora;
        // Quien apenas empieza («Quiero…») suele pensar un momento: se le espera más. Un pedido de varios platos cabe
        // completo (antes se cortaba a los 7 segundos).
        const hablado = this.ultimaVoz - this.inicioGrab, espera = hablado < 1500 ? 1100 : 800;
        if (ahora - this.ultimaVoz > espera || ahora - this.inicioGrab > 15000) this._enviar();
      }
    }

    _grabar() {
      if (!this.proc) return;
      this.pcm = this.previo.slice(); this.inicioGrab = this.ultimaVoz = Date.now(); this.despedida = false; this.pico = 0;
      this._estado("oyendo");
    }

    async _enviar() {
      const trozos = this.pcm || []; this.pcm = null; this.previo = [];
      // Se quita el silencio del final (deja 0,25 s): el audio sube más rápido por datos móviles y Whisper no
      // inventa palabras con el ruido del restaurante que quedaba después de la frase.
      let quitar = Math.floor(Math.max(0, (Date.now() - this.ultimaVoz - 250) / 1000) * this.ctx.sampleRate);
      while (quitar > 0 && trozos.length) {
        const u = trozos[trozos.length - 1];
        if (u.length <= quitar) { trozos.pop(); quitar -= u.length; } else { trozos[trozos.length - 1] = u.subarray(0, u.length - quitar); quitar = 0; }
      }
      this._estado("pensando");
      const audio = wav(trozos, this.ctx.sampleRate);
      const interrumpio = this.interrumpio; this.interrumpio = false;
      if (audio.size < 44 + HZ * 2 * 0.4) return this._escuchar();       // menos de 0,4 s: fue un ruido corto
      for (let i = 0; this.ocupado && i < 60; i++) await espera(50);       // le habló encima: termina de cerrar la vuelta anterior
      await this._turno(() => fetch(this.api + "/v1/turno", { method: "POST", body: audio,
        headers: { "Content-Type": audio.type || "application/octet-stream", "X-Apex-Sesion": this.s.sesion, "X-Apex-Secreto": this.s.secreto,
                   ...(interrumpio ? { "X-Apex-Interrumpio": "1" } : {}) } })
        .then(async (r) => { const d = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(d.error || r.status), { status: r.status }); return d; }));
    }

    /* Una vuelta: pide la respuesta, la dice y vuelve a escuchar. Si la sesión venció, la renueva. */
    async _turno(pedir) {
      if (this.ocupado) return; this.ocupado = true;
      try {
        let res;
        try { res = await pedir(); }
        catch (e) { if (e.status !== 410 && e.status !== 401) throw e; await this._sesion(); res = await pedir(); }
        if (res.oido) this.ontexto(res.oido, "cliente");
        if (res.pedido) this.onpedido(res.pedido, res);
        this.esperaRespuesta = !res.despedida && esPregunta(res.texto);
        await this._decir(res);
        if (res.despedida) this.despedida = true;
        if (res.sin_voz) this.pausado = true;
        return res;
      } catch (e) {
        if (e.status === 409) this.onerror(e.message);
        else { this.pausado = true; this.onsinvoz(); this.verPedido(); }   // sin red o sin servidor: resincroniza el pedido
      } finally {
        this.ocupado = false;
        if (this.s && this.estado !== "apagado") {
          if (this.pausado && this.mic) { this.pausado = false; this._estado("listo"); } else this._despues();
        }
      }
    }

    async _accion(tipo, extra = {}) {
      if (!this.s) await this.iniciar({ saludo: false });
      if (!this.s) return {};
      this._callar();
      for (let i = 0; this.ocupado && i < 100; i++) await espera(50);   // toques seguidos: espera el anterior, no lo pierde
      this._estado("pensando");
      return (await this._turno(() => this._post("/v1/accion", { ...this._cred(), tipo, ...extra }))) || {};
    }

    /* 2. Botón «Pedir» de un plato → «Muy buena elección». */
    pedirPlato(platoId, cantidad = 1) { return this._accion("pedir", { plato_id: platoId, cantidad }); }
    /* Pide el pedido real al servidor (por si una respuesta se perdió en el camino). */
    async verPedido() {
      if (!this.s) return;
      try { const r = await this._post("/v1/accion", { ...this._cred(), tipo: "ver" }); if (r.pedido) this.onpedido(r.pedido, r); } catch {}
    }
    /* Lo que ya pidió toda la mesa (cada persona desde su celular). */
    verMesa() { return this._post("/v1/accion", { ...this._cred(), tipo: "mesa" }); }
    /* «Quitar»: el cliente se equivocó. */
    quitarPlato(platoId, cantidad = 1) { return this._accion("quitar", { plato_id: platoId, cantidad }); }
    /* «Confirmar pedido»: la primera vez puede volver con {oferta: id} (el orbe ofrece el postre del día).
       confirmar(id) = «Sí, agregarlo»; confirmar() otra vez = «No, enviar así». */
    confirmar(agregar = "") { return this._accion("confirmar", { plato_id: agregar }); }
    /* Domicilios: el cliente puso su dirección y la forma de pago. Si algo falla (dato inválido, pedido mínimo)
       lanza el error para que la página lo muestre; si sale bien, el orbe se despide. */
    async enviarDomicilio(datos) {
      if (!this.s) throw new Error("Su pedido se venció. Vuelva a elegir los platos, por favor.");
      this._callar();
      const res = await this._post("/v1/domicilio", { ...this._cred(), ...datos });
      if (res.pedido) this.onpedido(res.pedido, res);
      this.despedida = true;
      this._decir(res).then(() => this._despues());
      return res;
    }
    /* Pausar o seguir escuchando (tocar el orbe). */
    alternarEscucha() { if (!this.mic) return; if (this.estado === "dormido") this._escuchar(); else if (this.estado === "escuchando") this._estado("dormido"); }
    /* 3. «Pedir todo lo seleccionado» → repite el pedido y pide confirmación por voz. */
    pedirTodo() { return this._accion("pedir_todo"); }
    /* Respaldo: siempre se puede llamar a un humano, aunque la voz o el micrófono no funcionen. */
    async llamarMesero() {
      if (this.s) return this._accion("mesero");
      if (!this.s) await this._sesion();
      await this._post("/v1/accion", { ...this._cred(), tipo: "mesero" });
      this.onerror("Listo: un mesero va en camino.");
    }

    /* 5. Se apaga y libera la mesa. */
    terminar(motivo = "terminó") {
      clearInterval(this.vigia); this._callar();
      if (this.proc) { this.proc.onaudioprocess = null; try { this.proc.disconnect(); } catch {} }
      if (this.mic) this.mic.getTracks().forEach((t) => t.stop());
      if (this.ctx) this.ctx.close().catch(() => {});
      if (this.s) {
        const cuerpo = JSON.stringify({ ...this._cred(), motivo });
        try { navigator.sendBeacon(this.api + "/v1/sesion/fin", new Blob([cuerpo], { type: "text/plain" })); } catch {}
        try { sessionStorage.removeItem(CLAVE(this.restaurante, this.mesa)); } catch {}
      }
      Object.assign(this, { s: null, mic: null, ctx: null, proc: null, pcm: null, despedida: false, ocupado: false, base: undefined });
      this.onnivel(0); this._estado("apagado");
    }
  }

  window.ApexVoz = ApexVoz;
})();
