/* Carta viva en la pantalla del cliente (Apex Play y Apex Domicilios):
   - platos agotados hoy o fuera de su horario: se ven apagados y no se pueden pedir;
   - promociones por hora (happy hour): etiqueta propia;
   - platos sin foto: un dibujo según el tipo de plato (sopa, desayuno, bebida, cóctel, postre…). */
(() => {
  const T = {
    es: { agotado: "Agotado hoy", sirve: "Se sirve", promo: "PROMOCIÓN", dia: "MENÚ DEL DÍA" },
    en: { agotado: "Sold out today", sirve: "Served", promo: "PROMO", dia: "TODAY'S SET MENU" },
    fr: { agotado: "Épuisé aujourd'hui", sirve: "Servi", promo: "PROMO", dia: "MENU DU JOUR" },
    pt: { agotado: "Esgotado hoje", sirve: "Servido", promo: "PROMOÇÃO", dia: "PRATO DO DIA" },
    de: { agotado: "Heute ausverkauft", sirve: "Erhältlich", promo: "AKTION", dia: "TAGESMENÜ" },
    ru: { agotado: "Сегодня закончилось", sirve: "Подаётся", promo: "АКЦИЯ", dia: "МЕНЮ ДНЯ" },
    ja: { agotado: "本日売り切れ", sirve: "提供時間", promo: "タイムセール", dia: "本日の定食" },
  };
  const css = `.plato.no-disp{opacity:.55;filter:saturate(.35)}
.plato.no-disp .foto{position:relative}
.no-disp-pill{display:inline-block;font-size:12px;font-weight:700;padding:8px 12px;border-radius:99px;border:1px dashed currentColor;opacity:.9;white-space:nowrap}
.promo-tag{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.12em;background:#ff5d8f;color:#2a0613;padding:3px 7px;border-radius:6px;justify-self:start}
.dia-tag{display:inline-block;font-size:10px;font-weight:800;letter-spacing:.12em;background:#7ee0a1;color:#06210f;padding:3px 7px;border-radius:6px;justify-self:start}`;

  // Dibujos (viewBox 100×100) sobre el fondo oscuro de la foto.
  const plato = (dentro) => `<svg viewBox="0 0 100 100"><ellipse cx="50" cy="56" rx="44" ry="32" fill="#e9eef3"/><ellipse cx="50" cy="56" rx="36" ry="25" fill="#f8fafc"/>${dentro}</svg>`;
  const D = {
    sopa: `<svg viewBox="0 0 100 100"><ellipse cx="50" cy="74" rx="40" ry="9" fill="#0b1422" opacity=".5"/><path d="M12 44h76c0 20-17 32-38 32S12 64 12 44z" fill="#e9eef3"/>
      <ellipse cx="50" cy="44" rx="38" ry="11" fill="#f1c64e"/><ellipse cx="50" cy="44" rx="31" ry="8" fill="#f6d872"/>
      <circle cx="38" cy="43" r="4" fill="#fff3c4"/><circle cx="58" cy="45" r="3.5" fill="#fff3c4"/><path d="M44 40l6 2M60 40l5 3" stroke="#6aa84f" stroke-width="2.4" stroke-linecap="round"/>
      <ellipse cx="70" cy="42" rx="6" ry="3" fill="#7cb342"/><path d="M40 30c-3-5 3-8 0-14M52 28c-3-5 3-8 0-14M64 30c-3-5 3-8 0-14" stroke="#cfe3f5" stroke-width="2" fill="none" opacity=".6" stroke-linecap="round"/></svg>`,
    desayuno: plato(`<ellipse cx="38" cy="54" rx="17" ry="12" fill="#fff"/><circle cx="38" cy="53" r="6.5" fill="#f5b301"/>
      <ellipse cx="65" cy="58" rx="15" ry="11" fill="#f0d79a"/><ellipse cx="65" cy="56" rx="15" ry="11" fill="#f6e3b0"/><path d="M57 52l4 2M66 50l3 3M70 58l3 1" stroke="#d9b36a" stroke-width="1.6" stroke-linecap="round"/>`),
    entrada: plato(`<path d="M22 60a13 13 0 0 1 26 0z" fill="#e7a640"/><path d="M38 56a13 13 0 0 1 26 0z" fill="#f0b552"/><path d="M54 62a13 13 0 0 1 26 0z" fill="#e39d36"/>
      <path d="M24 60h22M40 56h22M56 62h22" stroke="#b86e18" stroke-width="1.6"/><circle cx="72" cy="47" r="5" fill="#7cb342"/><circle cx="72" cy="47" r="3" fill="#c5e1a5"/>`),
    fuerte: plato(`<ellipse cx="36" cy="58" rx="14" ry="10" fill="#fbfbf5"/><path d="M28 55h4M34 60h4M40 54h3" stroke="#e5e2d2" stroke-width="1.5"/>
      <path d="M50 48c8-6 22-4 24 4s-6 14-16 13-14-11-8-17z" fill="#8a4b25"/><path d="M56 52c5-2 10-2 13 1" stroke="#5c2f15" stroke-width="2" fill="none"/>
      <ellipse cx="44" cy="70" rx="9" ry="4" fill="#f2c94c"/><circle cx="66" cy="68" r="4" fill="#6aa84f"/><circle cx="71" cy="66" r="3" fill="#9ccc65"/>`),
    pescado: plato(`<path d="M24 56c10-12 34-12 44 0-10 12-34 12-44 0z" fill="#c9a27a"/><path d="M68 56l12-9v18z" fill="#b98c62"/><circle cx="32" cy="54" r="2" fill="#2b140b"/>
      <path d="M42 50v12M50 49v14M58 50v12" stroke="#a87a50" stroke-width="1.4"/><ellipse cx="74" cy="70" rx="6" ry="3.5" fill="#f2c94c"/><path d="M28 70l8-3" stroke="#6aa84f" stroke-width="3" stroke-linecap="round"/>`),
    tamal: plato(`<path d="M22 60c6-16 50-16 56 0-6 10-50 10-56 0z" fill="#3f7d3a"/><path d="M30 58c6-10 34-10 40 0-6 6-34 6-40 0z" fill="#f2c94c"/>
      <circle cx="44" cy="56" r="3" fill="#b5532a"/><circle cx="55" cy="58" r="2.6" fill="#e07a3f"/><path d="M48 52h6" stroke="#fff" stroke-width="2"/>`),
    bebida: `<svg viewBox="0 0 100 100"><path d="M32 20h36l-5 66H37z" fill="#cfe3f5" opacity=".35"/><path d="M35 40h30l-3.5 44H38.5z" fill="#f5c542"/>
      <path d="M35 40h30" stroke="#fff" stroke-width="2" opacity=".6"/><rect x="55" y="8" width="4" height="44" rx="2" fill="#3fd0ff" transform="rotate(12 57 30)"/>
      <circle cx="66" cy="30" r="9" fill="#7cb342"/><circle cx="66" cy="30" r="6.5" fill="#d4e157"/><circle cx="45" cy="56" r="2.5" fill="#fff" opacity=".7"/><circle cx="52" cy="68" r="2" fill="#fff" opacity=".6"/></svg>`,
    cafe: `<svg viewBox="0 0 100 100"><ellipse cx="50" cy="78" rx="34" ry="8" fill="#e9eef3"/><path d="M26 44h44v18c0 10-10 16-22 16s-22-6-22-16z" fill="#f8fafc"/>
      <path d="M70 48c10 0 10 14 0 14" stroke="#f8fafc" stroke-width="5" fill="none"/><ellipse cx="48" cy="45" rx="21" ry="5" fill="#5c3317"/>
      <path d="M40 34c-3-5 3-8 0-13M50 32c-3-5 3-8 0-13M60 34c-3-5 3-8 0-13" stroke="#cfe3f5" stroke-width="2" fill="none" opacity=".6" stroke-linecap="round"/></svg>`,
    coctel: `<svg viewBox="0 0 100 100"><path d="M20 26h60L50 58z" fill="#cfe3f5" opacity=".35"/><path d="M28 32h44L50 54z" fill="#ffb3c7"/>
      <path d="M50 58v22M36 84h28" stroke="#cfe3f5" stroke-width="4" stroke-linecap="round"/><circle cx="72" cy="28" r="9" fill="#7cb342"/><circle cx="72" cy="28" r="6.5" fill="#d4e157"/>
      <path d="M40 36c2-4 6-4 8 0" stroke="#3e8e41" stroke-width="3" fill="none" stroke-linecap="round"/></svg>`,
    cerveza: `<svg viewBox="0 0 100 100"><path d="M30 26h34v56H30z" fill="#f2a900"/><path d="M64 38c12 0 12 26 0 26" stroke="#cfe3f5" stroke-width="5" fill="none" opacity=".8"/>
      <path d="M28 28c0-10 10-12 14-8 4-6 14-6 16 0 6-2 10 4 8 8z" fill="#fffdf5"/><rect x="30" y="26" width="34" height="56" fill="none" stroke="#cfe3f5" stroke-width="2.5" opacity=".7"/>
      <circle cx="40" cy="50" r="2" fill="#ffe08a"/><circle cx="52" cy="62" r="2.5" fill="#ffe08a"/><circle cx="46" cy="72" r="1.8" fill="#ffe08a"/></svg>`,
    postre: plato(`<path d="M30 62V44l40-10v18z" fill="#f7e3c4"/><path d="M30 44l40-10 6 5-40 10z" fill="#fff6e6"/><path d="M70 34l6 5v18l-6-5z" fill="#ead2ab"/>
      <path d="M30 52l40-10v3L30 55z" fill="#e8b4b8"/><circle cx="54" cy="37" r="4" fill="#d32f2f"/>`),
    generico: plato(`<ellipse cx="50" cy="52" rx="20" ry="12" fill="#d9a35a"/>`),
  };
  const REGLAS = [
    [/sopa|ajiaco|sancocho|changua|caldo|crema|soup|cazuela/i, "sopa"],
    [/tamal/i, "tamal"],
    [/mojarra|pescado|ceviche|trucha|fish|salm[oó]n|camar[oó]n/i, "pescado"],
    [/caf[eé]|tinto|aguapanela|chocolate caliente|t[eé] /i, "cafe"],
    [/cerveza|beer/i, "cerveza"],
    [/c[oó]ctel|mojito|margarita|trago|cocktail/i, "coctel"],
    [/bebida|jugo|limonada|lulo|gaseosa|drink|juice/i, "bebida"],
    [/postre|torta|tres leches|oblea|helado|dessert|cake/i, "postre"],
    [/desayuno|calentado|perico|huevo|omelet|arepa|breakfast/i, "desayuno"],
    [/entrada|empanada|patac[oó]n|starter/i, "entrada"],
    [/fuerte|bandeja|posta|carne|pollo|cerdo|ejecutivo|almuerzo|main/i, "fuerte"],
  ];
  function dibujo(p) {
    const texto = `${p.id || ""} ${p.nombre || ""}`, sec = p.seccion || p.grupo || "";
    for (const [re, k] of REGLAS) if (re.test(texto)) return D[k];
    for (const [re, k] of REGLAS) if (re.test(sec)) return D[k];
    return D.generico;
  }

  function rango(horario, locale) {
    const f = (hhmm) => { const [h, m] = hhmm.trim().split(":").map(Number); const d = new Date(2000, 0, 1, h, m);
      try { return d.toLocaleTimeString(locale, { hour: "numeric", minute: "2-digit" }); } catch { return hhmm; } };
    return (horario || "").split(",").filter((x) => x.includes("-")).map((x) => { const [a, b] = x.split("-"); return `${f(a)}–${f(b)}`; }).join(", ");
  }

  // Lo que la tarjeta muestra según el estado del plato: clase, etiqueta de arriba y aviso en lugar del botón «Pedir».
  function estado(p, idioma = "es", locale = "es-CO") {
    if (!document.getElementById("carta-viva-css")) { const s = document.createElement("style"); s.id = "carta-viva-css"; s.textContent = css; document.head.append(s); }
    const t = T[idioma] || T.es;
    const etiqueta = p.promo ? `<span class="promo-tag">${t.promo}</span>` : p.del_dia ? `<span class="dia-tag">${t.dia}</span>` : "";
    if (p.disponible !== false) return { clase: "", etiqueta, aviso: "" };
    const aviso = p.no_disponible === "agotado" ? t.agotado : `${t.sirve} ${rango(p.horario, locale)}`;
    return { clase: "no-disp", etiqueta, aviso: `<span class="no-disp-pill">${aviso}</span>` };
  }

  window.CartaViva = { dibujo, estado, rango };
})();
