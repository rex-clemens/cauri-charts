// « À la radio » (19/12/2026) : écouter une radio en direct. Un seul lecteur ; un clic lance, un second clic arrête.
(function () {
  var postes = document.querySelector('[data-rd-postes]');
  var lecteur = document.querySelector('[data-rd-lecteur]');
  var etat = document.querySelector('[data-rd-etat]');
  if (!postes || !lecteur) return;
  var actif = null;
  function stop() {
    lecteur.pause(); lecteur.removeAttribute('src'); lecteur.load();
    if (actif) actif.setAttribute('aria-pressed', 'false');
    actif = null; etat.textContent = '';
  }
  postes.addEventListener('click', function (e) {
    var b = e.target.closest('.rd-poste'); if (!b) return;
    if (b === actif) { stop(); return; }
    stop(); actif = b; b.setAttribute('aria-pressed', 'true');
    var nom = b.querySelector('b').textContent;
    etat.textContent = 'Connexion à ' + nom + '…';
    lecteur.src = b.getAttribute('data-flux');
    lecteur.play().then(function () { etat.textContent = '♪ En direct sur ' + nom; })
      .catch(function () { etat.textContent = nom + ' ne répond pas pour le moment. Essayez une autre radio.'; b.setAttribute('aria-pressed', 'false'); actif = null; });
  });
  lecteur.addEventListener('error', function () { if (actif) { etat.textContent = 'Cette radio ne répond pas pour le moment. Essayez une autre radio.'; actif.setAttribute('aria-pressed', 'false'); actif = null; } });
})();
