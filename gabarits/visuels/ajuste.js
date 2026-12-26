/* Fait tenir le texte de chaque page, puis écrit le bilan dans <pre id="bilan">.
   1. les titres géants à leur taille minimale, le reste à 100 % ;
   2. tant que ça déborde, on réduit (le corps ne descend jamais sous 34 px) ;
   3. s'il déborde encore, on compte les mots à couper ; sinon les géants grandissent. */
(async () => {
  await Promise.all([...document.fonts].map((f) => f.load().catch(() => null)));
  const pages = [...document.querySelectorAll('.page')];
  const bilan = pages.map(ajuster);
  const planche = document.querySelector('.planche');
  if (planche) pages.forEach((p) => planche.appendChild(document.createElement('div')).appendChild(p.cloneNode(true)));
  const pre = document.createElement('pre');
  pre.id = 'bilan';
  pre.hidden = true;
  pre.textContent = JSON.stringify(bilan);
  document.body.appendChild(pre);
})();

function ajuster(page, i) {
  const zone = page.querySelector('.zone');
  const flux = page.querySelector('.flux');
  const geants = [...page.querySelectorAll('[data-geant]')];
  const capture = page.querySelector('.capture');
  const tropLarge = () => [...flux.querySelectorAll('*')].some((e) => e.clientWidth && e.scrollWidth > e.clientWidth + 2);
  const deborde = () => flux.offsetHeight > zone.clientHeight + 1
    || (capture && capture.clientHeight < 340) || tropLarge();

  geants.forEach((g) => { g.style.fontSize = g.dataset.min + 'px'; });
  let k = 1;
  while (deborde() && k > 0.6) { k -= 0.02; page.style.setProperty('--k', k.toFixed(2)); }

  let trop = 0;
  let titre = false;
  if (deborde()) {
    const corps = [...flux.querySelectorAll('[data-corps]')];
    const noeuds = [];
    corps.forEach((c) => {
      const marche = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
      while (marche.nextNode()) noeuds.push([marche.currentNode, c]);
    });
    /* Les espaces insécables ne séparent pas deux mots : on les garde ensemble. */
    const mot = /[^ \n\t]+[ \n\t]*$/;
    for (let j = noeuds.length - 1; j >= 0 && deborde(); j -= 1) {
      const [noeud, bloc] = noeuds[j];
      while (mot.test(noeud.nodeValue) && deborde()) {
        trop += noeud.nodeValue.match(mot)[0].trim().split(/\s+/).length;
        noeud.nodeValue = noeud.nodeValue.replace(mot, '');
        if (!bloc.textContent.trim()) bloc.style.display = 'none';
      }
    }
    titre = deborde();
  } else {
    geants.forEach((g) => {
      let bas = Number(g.dataset.min);
      let haut = Number(g.dataset.max);
      while (haut - bas > 2) {
        const milieu = Math.floor((bas + haut) / 2);
        g.style.fontSize = milieu + 'px';
        if (deborde()) haut = milieu; else bas = milieu;
      }
      g.style.fontSize = bas + 'px';
    });
  }
  return { page: i + 1, k: Number(k.toFixed(2)), trop, titre };
}
