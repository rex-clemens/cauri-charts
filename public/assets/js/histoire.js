// « L'Afrique et son histoire » (13/12/2026) : lecteur YouTube dans une fenêtre et compte à rebours de la première.
(() => {
  const salle = document.querySelector("[data-hs-salle]");
  if (!salle || salle.dataset.pret) return;
  salle.dataset.pret = "1";
  const ecran = salle.querySelector("[data-hs-ecran]"), yt = salle.querySelector("[data-hs-yt]");
  let retour = null;
  const ouvrir = (b) => {
    retour = b;
    ecran.innerHTML = "";
    const f = document.createElement("iframe");
    f.src = b.dataset.hsVideo;
    f.title = b.getAttribute("aria-label") || "YouTube";
    f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    f.allowFullscreen = true;
    ecran.appendChild(f);
    yt.href = b.dataset.hsLien;
    salle.hidden = false;
    document.body.style.overflow = "hidden";
    salle.querySelector("[data-hs-fermer]").focus();
  };
  const fermer = () => {
    salle.hidden = true;
    ecran.innerHTML = "";
    document.body.style.overflow = "";
    if (retour) retour.focus();
  };
  document.querySelectorAll("[data-hs-video]").forEach((b) => b.addEventListener("click", () => ouvrir(b)));
  salle.querySelector("[data-hs-fermer]").addEventListener("click", fermer);
  salle.addEventListener("click", (e) => { if (e.target === salle) fermer(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !salle.hidden) fermer(); });

  // bande-annonce : arrêtée si l'on préfère moins d'animations, en pause pendant la lecture
  const bandes = document.querySelectorAll(".hs-bande");
  const calme = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (calme) bandes.forEach((v) => { v.removeAttribute("autoplay"); v.pause(); });
  new MutationObserver(() => bandes.forEach((v) => (salle.hidden && !calme ? v.play().catch(() => {}) : v.pause())))
    .observe(salle, { attributes: true, attributeFilter: ["hidden"] });

  document.querySelectorAll("[data-hs-compte]").forEach((c) => {
    const fin = Date.parse(c.dataset.hsCompte);
    const champ = (k) => c.querySelector("[data-" + k + "]");
    const tic = () => {
      let r = Math.max(0, Math.floor((fin - Date.now()) / 1000));
      if (!r) { c.hidden = true; return; }
      champ("j").textContent = Math.floor(r / 86400); r %= 86400;
      champ("h").textContent = Math.floor(r / 3600); r %= 3600;
      champ("m").textContent = Math.floor(r / 60);
      champ("s").textContent = r % 60;
      c.hidden = false;
      setTimeout(tic, 1000);
    };
    tic();
  });
})();
