/* Calificación de 1 a 5 estrellas para Apex Play y Apex Domicilios.
   Las estrellas y el comentario llegan al panel del restaurante. Después se le ofrece a TODOS dejar su reseña en Google,
   sea cual sea la calificación: Google no permite pedir reseñas solo a los clientes contentos. */
(() => {
  const T = {
    es: { titulo: "¿Cómo le fue hoy?", sub: "Califique su experiencia", estrella: (n) => `${n} ${n === 1 ? "estrella" : "estrellas"}`,
          mejorar: "¿Qué podemos mejorar? (solo lo lee el restaurante)", gusto: "¿Algo que quiera contarnos? (opcional)", enviar: "Enviar calificación",
          gracias: "¡Gracias por calificarnos!", google: "Dejar mi reseña en Google", google_sub: "Su opinión ayuda a otras personas a encontrar el restaurante.",
          ejemplo: "En el restaurante real, aquí se abre Google para dejar la reseña con un toque.", error: "No se pudo enviar. Intente de nuevo." },
    en: { titulo: "How was everything today?", sub: "Rate your experience", estrella: (n) => `${n} ${n === 1 ? "star" : "stars"}`,
          mejorar: "What could we do better? (only the restaurant reads this)", gusto: "Anything you'd like to tell us? (optional)", enviar: "Send rating",
          gracias: "Thank you for your rating!", google: "Leave my review on Google", google_sub: "Your review helps others find this restaurant.",
          ejemplo: "At a real restaurant, this opens Google so you can leave a review in one tap.", error: "Couldn't send it. Please try again." },
    fr: { titulo: "Comment s'est passé votre repas ?", sub: "Notez votre expérience", estrella: (n) => `${n} ${n === 1 ? "étoile" : "étoiles"}`,
          mejorar: "Que pouvons-nous améliorer ? (seul le restaurant le lit)", gusto: "Quelque chose à nous dire ? (facultatif)", enviar: "Envoyer la note",
          gracias: "Merci pour votre note !", google: "Laisser mon avis sur Google", google_sub: "Votre avis aide d'autres personnes à trouver ce restaurant.",
          ejemplo: "Dans un vrai restaurant, Google s'ouvre ici pour laisser votre avis en un geste.", error: "Envoi impossible. Réessayez." },
    pt: { titulo: "Como foi hoje?", sub: "Avalie sua experiência", estrella: (n) => `${n} ${n === 1 ? "estrela" : "estrelas"}`,
          mejorar: "O que podemos melhorar? (só o restaurante lê)", gusto: "Algo que queira nos contar? (opcional)", enviar: "Enviar avaliação",
          gracias: "Obrigado pela avaliação!", google: "Deixar minha avaliação no Google", google_sub: "Sua opinião ajuda outras pessoas a encontrar o restaurante.",
          ejemplo: "No restaurante real, aqui o Google abre para você avaliar com um toque.", error: "Não foi possível enviar. Tente de novo." },
    de: { titulo: "Wie war es heute?", sub: "Bewerten Sie Ihren Besuch", estrella: (n) => `${n} ${n === 1 ? "Stern" : "Sterne"}`,
          mejorar: "Was können wir besser machen? (liest nur das Restaurant)", gusto: "Möchten Sie uns etwas sagen? (optional)", enviar: "Bewertung senden",
          gracias: "Danke für Ihre Bewertung!", google: "Bewertung auf Google schreiben", google_sub: "Ihre Meinung hilft anderen, dieses Restaurant zu finden.",
          ejemplo: "In einem echten Restaurant öffnet sich hier Google für Ihre Bewertung.", error: "Senden fehlgeschlagen. Bitte erneut versuchen." },
    ru: { titulo: "Как вам сегодня?", sub: "Оцените ваш визит", estrella: (n) => `${n} из 5`,
          mejorar: "Что нам улучшить? (читает только ресторан)", gusto: "Хотите что-то добавить? (необязательно)", enviar: "Отправить оценку",
          gracias: "Спасибо за оценку!", google: "Оставить отзыв в Google", google_sub: "Ваш отзыв помогает другим найти этот ресторан.",
          ejemplo: "В настоящем ресторане здесь откроется Google, чтобы оставить отзыв.", error: "Не удалось отправить. Попробуйте ещё раз." },
    ja: { titulo: "本日はいかがでしたか？", sub: "ご体験を評価してください", estrella: (n) => `星${n}つ`,
          mejorar: "改善点を教えてください（レストランのみが読みます）", gusto: "ご意見があればどうぞ（任意）", enviar: "評価を送信",
          gracias: "ご評価ありがとうございます！", google: "Googleでレビューを書く", google_sub: "あなたのレビューが、ほかのお客様の参考になります。",
          ejemplo: "実際のレストランでは、ここでGoogleが開きレビューを書けます。", error: "送信できませんでした。もう一度お試しください。" },
  };
  const css = `.resena{display:grid;gap:10px;text-align:center;padding:16px;border-radius:16px;border:1px solid rgba(255,255,255,.12);background:rgba(255,255,255,.04)}
.resena h3{font-size:17px;margin:0}.resena .r-sub{font-size:13px;opacity:.75;margin:0}
.resena .estrellas{display:flex;justify-content:center;gap:6px}
.resena .estrellas button{font-size:34px;line-height:1;background:none;border:0;cursor:pointer;color:rgba(255,255,255,.25);padding:4px;transition:transform .15s,color .15s}
.resena .estrellas button.on{color:#f5b301}.resena .estrellas button:active{transform:scale(1.2)}
.resena textarea{width:100%;min-height:64px;border-radius:12px;border:1px solid rgba(255,255,255,.18);background:rgba(0,0,0,.25);color:inherit;padding:10px;font:inherit;resize:vertical}
.resena .r-boton{border:0;border-radius:999px;padding:12px 18px;font:inherit;font-weight:700;cursor:pointer;background:#f5b301;color:#1d1a14}
.resena .r-google{display:inline-flex;justify-content:center;align-items:center;gap:8px;text-decoration:none;border-radius:999px;padding:12px 18px;font-weight:700;background:#fff;color:#1f1f1f}
.resena .r-nota{font-size:12.5px;opacity:.7;margin:0}`;

  function montar(el, { enviar, idioma = "es", ejemplo = false }) {
    if (!document.getElementById("resena-css")) { const s = document.createElement("style"); s.id = "resena-css"; s.textContent = css; document.head.append(s); }
    const t = T[idioma] || T.es;
    let estrellas = 0;
    el.className = "resena"; el.hidden = false;
    el.innerHTML = `<h3>${t.titulo}</h3><p class="r-sub">${t.sub}</p>
      <div class="estrellas" role="radiogroup" aria-label="${t.sub}">${[1, 2, 3, 4, 5].map((n) =>
        `<button type="button" role="radio" aria-checked="false" aria-label="${t.estrella(n)}" data-n="${n}">★</button>`).join("")}</div>
      <div class="r-mas" hidden><textarea maxlength="500"></textarea><button type="button" class="r-boton">${t.enviar}</button><p class="r-nota r-error" hidden>${t.error}</p></div>`;
    const botones = [...el.querySelectorAll(".estrellas button")];
    botones.forEach((b) => b.onclick = () => {
      estrellas = +b.dataset.n;
      botones.forEach((x) => { const on = +x.dataset.n <= estrellas; x.classList.toggle("on", on); x.setAttribute("aria-checked", String(+x.dataset.n === estrellas)); });
      el.querySelector(".r-mas").hidden = false;
      el.querySelector("textarea").placeholder = estrellas <= 3 ? t.mejorar : t.gusto;
    });
    el.querySelector(".r-boton").onclick = async (e) => {
      e.target.disabled = true;
      try {
        const r = await enviar(estrellas, el.querySelector("textarea").value.trim());
        el.innerHTML = `<h3>${t.gracias}</h3>` + (r && r.google
          ? `<a class="r-google" href="${r.google}" target="_blank" rel="noopener"><b style="color:#4285f4">G</b> ${t.google}</a><p class="r-nota">${t.google_sub}</p>`
          : ejemplo ? `<p class="r-nota">${t.ejemplo}</p>` : "");
      } catch { e.target.disabled = false; el.querySelector(".r-error").hidden = false; }
    };
  }
  window.ApexResena = { montar };
})();
