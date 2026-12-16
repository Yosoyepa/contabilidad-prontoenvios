/* =====================================================================================================================
   Compositor de páginas del manual. Lo llama motor/componer.py en Edge sin ventana, antes de imprimir:

     await __paginarManual()   reparte las piezas de cada flujo (#galera > .flujo) en páginas fijas de #libro,
                               aprieta la portadilla de una parte con muchos capítulos si no cabe, numera
                               («Página N de M») y llena los números de página del índice y de las referencias
     await __revisarManual()   mide cada página y devuelve lo que no cabe, lo que se sale de lado, letras de menos de
                               8 pt, imágenes que no cargaron y fuentes que faltan

   Reglas: cada flujo (un tema, el índice) empieza en página nueva; una pieza no se parte, salvo las tablas
   (.dividible), que siguen en la página siguiente con su encabezado; una pieza .con-siguiente (títulos) nunca queda
   al final de una página, salvo al final del flujo (no hay nada que llevar con ella); las páginas que siguen un tema
   llevan arriba «Título (continúa)». Los flujos que arma el Taller (el índice) llevan data-taller: sus problemas lo
   dicen, para que no se busque el error en el contenido.
   ===================================================================================================================== */
(function () {
  'use strict';
  const MM = 96 / 25.4;
  const libro = () => document.getElementById('libro');
  const propias = cuerpo => [...cuerpo.children].filter(e => !e.classList.contains('continua'));
  const desc = el => (el && (el.dataset.desc || el.className)) || '';

  function nuevaPagina(flujo, continua) {
    const p = document.createElement('section');
    p.className = 'pagina pagina-flujo';
    p.dataset.flujo = flujo.dataset.nombre || '';
    p.dataset.capitulo = flujo.dataset.capitulo || '';
    if (flujo.dataset.taller) p.dataset.taller = flujo.dataset.taller;
    const cuerpo = document.createElement('div');
    cuerpo.className = 'pagina-cuerpo';
    p.appendChild(cuerpo);
    if (continua && flujo.dataset.titulo) {
      const c = document.createElement('p');
      c.className = 'continua';
      c.textContent = flujo.dataset.titulo + ' (continúa)';
      cuerpo.appendChild(c);
    }
    const pie = document.createElement('footer');
    pie.className = 'pie';
    pie.innerHTML = '<span class="pie-izq"></span><span class="pie-der"></span>';
    pie.firstChild.innerHTML = flujo.dataset.pie || '';
    p.appendChild(pie);
    libro().appendChild(p);
    return cuerpo;
  }

  function cabe(cuerpo) {
    const ultimo = cuerpo.lastElementChild;
    if (!ultimo) return true;
    const b = cuerpo.getBoundingClientRect();
    return ultimo.getBoundingClientRect().bottom <= b.bottom + 0.25 && cuerpo.scrollWidth <= cuerpo.clientWidth + 1;
  }

  /* Tabla que no cabe: deja en esta página las filas que quepan y devuelve el resto (con el mismo encabezado). */
  function partir(pieza, cuerpo, sola) {
    const tabla = pieza.querySelector('table');
    if (!tabla || !tabla.tBodies.length) return null;
    const tb = tabla.tBodies[0];
    if (tb.rows.length < 2) return null;
    const resto = pieza.cloneNode(true);
    const tbResto = resto.querySelector('table').tBodies[0];
    tbResto.textContent = '';
    while (!cabe(cuerpo) && tb.rows.length > 1) tbResto.insertBefore(tb.rows[tb.rows.length - 1], tbResto.firstChild);
    const pocas = tb.rows.length < 2 && !sola;
    if (!cabe(cuerpo) || pocas || !tbResto.rows.length) {
      while (tbResto.rows.length) tb.appendChild(tbResto.rows[0]);
      return null;
    }
    resto.removeAttribute('id');
    resto.classList.add('sigue');
    return resto;
  }

  function paginarFlujo(flujo, informe) {
    const cola = [...flujo.children];
    let cuerpo = nuevaPagina(flujo, false);
    let cabezaProblemas = null;
    while (cola.length) {
      const pieza = cola.shift();
      if (pieza.classList.contains('problemas-cabeza')) cabezaProblemas = pieza;
      cuerpo.appendChild(pieza);
      if (cabe(cuerpo)) continue;
      const sola = propias(cuerpo).length === 1;
      if (pieza.classList.contains('dividible')) {
        const resto = partir(pieza, cuerpo, sola);
        if (resto) { cuerpo = nuevaPagina(flujo, true); cola.unshift(resto); continue; }
      }
      if (sola) {
        informe.problemas.push({ que: 'grande', flujo: flujo.dataset.nombre, taller: flujo.dataset.taller || '',
          pieza: desc(pieza), mm: pieza.getBoundingClientRect().height / MM,
          alto: cuerpo.getBoundingClientRect().height / MM });
        continue;
      }
      cuerpo.removeChild(pieza);
      const anterior = cuerpo;
      const llevar = [];
      while (anterior.lastElementChild && anterior.lastElementChild.classList.contains('con-siguiente')
             && propias(anterior).length > 1) {
        llevar.unshift(anterior.lastElementChild);
        anterior.removeChild(anterior.lastElementChild);
      }
      cuerpo = nuevaPagina(flujo, true);
      if (pieza.classList.contains('problema') && cabezaProblemas && !llevar.length) {
        const copia = cabezaProblemas.cloneNode(true);
        copia.classList.remove('con-siguiente');
        cuerpo.appendChild(copia);
      }
      for (const l of llevar) cuerpo.appendChild(l);
      cola.unshift(pieza);
    }
    // La última página del flujo: ahí un título al final no tiene nada que llevar consigo
    cuerpo.parentElement.dataset.ultima = '1';
  }

  function numerar() {
    const paginas = [...libro().children];
    paginas.forEach((p, i) => {
      p.dataset.numero = String(i + 1);
      const der = p.querySelector('.pie-der');
      if (der) der.textContent = 'Página ' + (i + 1) + ' de ' + paginas.length;
    });
    document.querySelectorAll('[data-pagina-de]').forEach(el => {
      const destino = document.getElementById(el.dataset.paginaDe);
      const p = destino && destino.closest('.pagina');
      el.textContent = p ? p.dataset.numero : '?';
    });
  }

  /* Portadilla de una parte con muchos capítulos: si su lista no cabe, se aprieta por pasos (manual.css, «apretada-1»
     a «apretada-3») y se queda en el primero con que cabe. Si ni así cabe, __revisarManual lo dice. */
  function ajustarPortadilla(p) {
    const cuerpo = p.querySelector('.pagina-cuerpo');
    for (const paso of ['apretada-1', 'apretada-2', 'apretada-3']) {
      if (!cuerpo || cabe(cuerpo)) return;
      p.classList.add(paso);
    }
  }

  window.__paginarManual = async function () {
    await document.fonts.ready;
    const informe = { problemas: [] };
    // Los números de página (índice y referencias) se llenan al final, en numerar(): mientras se reparte se mide con
    // el más ancho («000»), para que una referencia al final de una página no se pase cuando llegue su número.
    document.querySelectorAll('[data-pagina-de]').forEach(el => { el.textContent = '000'; });
    for (const f of [...document.getElementById('galera').children]) {
      if (f.classList.contains('pagina')) {
        libro().appendChild(f);
        if (f.classList.contains('portadilla')) ajustarPortadilla(f);
      } else paginarFlujo(f, informe);
    }
    numerar();
    informe.paginas = libro().children.length;
    return informe;
  };

  window.__revisarManual = async function () {
    await Promise.all([...document.images].map(i => (i.decode ? i.decode().catch(() => null) : null)));
    const problemas = [];
    const paginas = [...libro().children];
    const detalle = [];
    paginas.forEach((p, i) => {
      const n = i + 1;
      const cuerpo = p.querySelector('.pagina-cuerpo');
      const flujo = p.dataset.flujo || [...p.classList].filter(c => c !== 'pagina').join(' ');
      const taller = p.dataset.taller || (p.classList.contains('portadilla') ? 'portadilla' : '');
      if (!cuerpo) { detalle.push({ n, flujo, libre: null }); return; }
      const b = cuerpo.getBoundingClientRect();
      let fondo = b.top;
      for (const hijo of cuerpo.children) {
        const r = hijo.getBoundingClientRect();
        fondo = Math.max(fondo, r.bottom);
        if (r.bottom > b.bottom + 0.5) problemas.push({ que: 'sobra', pagina: n, flujo, taller, mm: (r.bottom - b.bottom) / MM, pieza: desc(hijo) });
      }
      cuerpo.querySelectorAll('*').forEach(el => {
        if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') return;
        if (el.closest('.oculto')) return;           // los encabezados de los marcadores no se ven
        const r = el.getBoundingClientRect();
        if (r.width && (r.right > b.right + 0.5 || r.left < b.left - 0.5)) {
          const pieza = el.closest('.pieza');
          problemas.push({ que: 'ancho', pagina: n, flujo, taller, mm: Math.max(r.right - b.right, b.left - r.left) / MM,
                           pieza: (pieza && pieza.dataset.desc) || el.className || el.tagName });
        }
      });
      const mias = propias(cuerpo);
      if (mias.length && mias.every(e => e.classList.contains('con-siguiente')) && !p.dataset.ultima) {
        const siguiente = paginas[i + 1] && paginas[i + 1].querySelector('.pagina-cuerpo');
        problemas.push({ que: 'solo-titulo', pagina: n, flujo, taller, pieza: desc(mias[mias.length - 1]),
                         siguiente: siguiente ? desc(propias(siguiente)[0]) : '' });
      }
      detalle.push({ n, flujo, libre: (b.bottom - fondo) / MM });
    });
    const minimo = 8 * 96 / 72 - 0.02;
    const vistos = new Set();
    const w = document.createTreeWalker(libro(), NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      const t = w.currentNode, el = t.parentElement;
      if (!t.textContent.trim() || !el || el.closest('svg') || vistos.has(el)) continue;
      vistos.add(el);
      const f = parseFloat(getComputedStyle(el).fontSize);
      if (f < minimo) problemas.push({ que: 'letra', pagina: Number(el.closest('.pagina').dataset.numero), pt: f * 72 / 96, texto: t.textContent.trim().slice(0, 50) });
      const familia = getComputedStyle(el).fontFamily;
      if (!/Instrument Sans/.test(familia)) problemas.push({ que: 'familia', pagina: Number(el.closest('.pagina').dataset.numero), texto: t.textContent.trim().slice(0, 50), familia });
    }
    for (const img of libro().querySelectorAll('img')) {
      if (!img.complete || !img.naturalWidth) problemas.push({ que: 'imagen', pagina: Number(img.closest('.pagina').dataset.numero), src: img.getAttribute('src') });
    }
    const cargadas = [...document.fonts].filter(f => /Instrument Sans/.test(f.family) && f.status === 'loaded').map(f => f.weight);
    if (!cargadas.includes('400') || !cargadas.includes('700')) problemas.push({ que: 'fuente', cargadas });
    // Los encabezados, en orden: de ellos salen los marcadores del PDF (generar.py los compara con los del PDF)
    const encabezados = [...libro().querySelectorAll('h1, h2, h3, h4, h5, h6')]
      .map(h => [Number(h.tagName[1]), h.textContent.replace(/\s+/g, ' ').trim()]);
    return { paginas: paginas.length, problemas, detalle, encabezados };
  };
})();
