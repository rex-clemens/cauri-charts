// « À la radio » (19/12/2026) : écouter une radio en direct. Un seul lecteur ; un clic lance, un second clic arrête.
// Le poste à côté de Sika s'allume quand une radio joue : nom de la station et signal en haut, spectre dessous.
// Les radios n'autorisent pas la lecture de leur son par la page (CORS) : le spectre est animé, il ne mesure pas le son.
(function () {
  var postes = document.querySelector('[data-rd-postes]');
  var lecteur = document.querySelector('[data-rd-lecteur]');
  var etat = document.querySelector('[data-rd-etat]');
  var ecran = document.querySelector('[data-rd-ecran]');
  var nomEcran = document.querySelector('[data-rd-nom]');
  var paysEcran = document.querySelector('[data-rd-pays]');
  var toile = document.querySelector('[data-rd-spectre]');
  if (!postes || !lecteur) return;
  var actif = null, joue = false, repos = nomEcran ? nomEcran.textContent : '';
  var calme = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // spectre : 24 bandes rectangulaires, des graves (fortes) aux aigus (plus faibles)
  var N = 24, niveaux = [], cibles = [];
  for (var i = 0; i < N; i++) { niveaux.push(0.04); cibles.push(0.04); }
  var ctx = toile ? toile.getContext('2d') : null;
  function dessine() {
    if (!ctx) return;
    var w = toile.width, h = toile.height, pas = w / N, larg = pas * 0.72;
    ctx.clearRect(0, 0, w, h);
    for (var i = 0; i < N; i++) {
      if (joue && !calme && Math.random() < 0.35) {
        var base = 0.95 - (i / N) * 0.55;
        cibles[i] = Math.max(0.08, Math.min(1, base * (0.45 + Math.random() * 0.75)));
      } else if (!joue) { cibles[i] = 0.04; }
      else if (calme) { cibles[i] = 0.55 - (i / N) * 0.3; }
      niveaux[i] += (cibles[i] - niveaux[i]) * 0.25;
      var hb = Math.max(4, niveaux[i] * (h - 8)), x = i * pas + (pas - larg) / 2;
      var g = ctx.createLinearGradient(0, h, 0, 0);
      if (joue) { g.addColorStop(0, '#8B52FF'); g.addColorStop(0.6, '#FF3D7F'); g.addColorStop(1, '#FFC23D'); }
      else { g.addColorStop(0, '#2A2245'); g.addColorStop(1, '#2A2245'); }
      ctx.fillStyle = g;
      ctx.fillRect(x, h - hb, larg, hb);
      if (joue) { ctx.fillStyle = 'rgba(255,255,255,.85)'; ctx.fillRect(x, h - hb - 5, larg, 3); }
    }
    if (joue || niveaux.some(function (n) { return n > 0.05; })) requestAnimationFrame(dessine);
  }
  dessine();

  function allume(b, nom) {
    joue = true;
    if (ecran) { ecran.classList.remove('est-connexion'); ecran.classList.add('est-allume'); }
    if (nomEcran) nomEcran.textContent = nom;
    if (paysEcran) paysEcran.textContent = b.getAttribute('data-pays') || '';
    requestAnimationFrame(dessine);
  }
  function eteint() {
    joue = false;
    if (ecran) ecran.classList.remove('est-allume', 'est-connexion');
    if (nomEcran) nomEcran.textContent = repos;
    if (paysEcran) paysEcran.textContent = 'OFF';
    requestAnimationFrame(dessine);
  }
  function stop() {
    lecteur.pause(); lecteur.removeAttribute('src'); lecteur.load();
    if (actif) actif.setAttribute('aria-pressed', 'false');
    actif = null; etat.textContent = ''; eteint();
  }
  function echec(nom) {
    etat.textContent = nom + ' ne répond pas pour le moment. Essayez une autre radio.';
    if (actif) actif.setAttribute('aria-pressed', 'false');
    actif = null; eteint();
  }
  postes.addEventListener('click', function (e) {
    var b = e.target.closest('.rd-poste'); if (!b) return;
    if (b === actif) { stop(); return; }
    stop(); actif = b; b.setAttribute('aria-pressed', 'true');
    var nom = b.querySelector('b').textContent;
    etat.textContent = 'Connexion à ' + nom + '…';
    if (ecran) ecran.classList.add('est-connexion');
    if (nomEcran) nomEcran.textContent = nom;
    lecteur.src = b.getAttribute('data-flux');
    lecteur.play().then(function () { etat.textContent = '♪ En direct sur ' + nom; allume(b, nom); })
      .catch(function () { echec(nom); });
  });
  // choix du pays (19/12/2026 : 16 pays) : seules les radios du pays choisi sont affichées
  var choix = document.querySelector('[data-rd-choix]');
  if (choix) choix.addEventListener('click', function (e) {
    var c = e.target.closest('.rd-choix-b'); if (!c) return;
    var code = c.getAttribute('data-code');
    choix.querySelectorAll('.rd-choix-b').forEach(function (x) { x.setAttribute('aria-selected', x === c ? 'true' : 'false'); });
    postes.querySelectorAll('.rd-poste').forEach(function (p) { p.hidden = p.getAttribute('data-code') !== code && p !== actif; });
  });
  lecteur.addEventListener('error', function () { if (actif) echec(actif.querySelector('b').textContent); });
})();
