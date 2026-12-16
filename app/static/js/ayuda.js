/* =====================================================================================================================
   Ayuda (F18): /ayuda, /ayuda/<tema> y el panel de ayuda (/ayuda/<tema>?panel=1, dentro del panel de app.js, que
   aquí no se carga). Marcado: templates/ayuda.html y templates/ayuda/<tema>.html. Estilos: css/paginas/ayuda.css.

   - Buscador: filtra los temas en la misma página, sin importar tildes ni mayúsculas; dice cuántos hay; Esc lo borra
     (en el panel, con el campo vacío, Esc cierra el panel); Enter lleva al primer tema. Ctrl+F y F1 lo enfocan.
   - Índice (página entera): marca el tema que se está leyendo y lo mantiene a la vista en el índice.
   - Teclas: completa las tablas con el registro de atajos de app.js (Atajos.lista()): «En todo el programa» en la
     tabla data-registro="programa"; en el panel, las de la pantalla de atrás en la tabla data-registro="pantalla" de
     su tema (con atajosVigentes() de esa pantalla, si app.js la tiene; si no, los botones que llevan la tecla escrita).
     Solo agrega lo que la tabla no tiene (data-cubre de cada renglón).
   - «Abrir la carpeta» (Acerca del programa): mostrarCarpeta() de app.js; en el panel, la de la pantalla de atrás.
   Sin innerHTML con datos, sin cuadros del navegador ni ventanas nuevas.
   ===================================================================================================================== */
(() => {
  'use strict';

  /** 'Crédito  Ágil' → 'credito agil': para comparar sin tildes ni mayúsculas */
  const plano = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/\s+/g, ' ').trim();

  /** Como Atajos.normalizar de app.js: 'ctrl+shift+b' → 'Ctrl+Shift+B', 'Control+G' → 'Ctrl+G' */
  function normalizar(tecla) {
    const mods = new Set();
    let k = '';
    for (const p of String(tecla).split('+').map(x => x.trim()).filter(Boolean)) {
      const b = p.toLowerCase();
      if (b === 'ctrl' || b === 'control') mods.add('Ctrl');
      else if (b === 'alt') mods.add('Alt');
      else if (b === 'shift' || b === 'mayús' || b === 'mayus') mods.add('Shift');
      else if (b === 'esc' || b === 'escape') k = 'Esc';
      else if (b === 'enter' || b === 'intro') k = 'Enter';
      else if (/^f\d{1,2}$/.test(b)) k = b.toUpperCase();
      else k = p.length === 1 ? p.toUpperCase() : p[0].toUpperCase() + p.slice(1);
    }
    return [...['Ctrl', 'Alt', 'Shift'].filter(m => mods.has(m)), k].join('+');
  }

  /** Como se ve escrita: 'Alt+ArrowLeft' → 'Alt+←' */
  const FLECHAS = { ArrowLeft: '←', ArrowRight: '→', ArrowUp: '↑', ArrowDown: '↓' };
  const verTecla = t => t.split('+').map(p => FLECHAS[p] || p).join('+');

  /** La ventana de atrás (el panel está en un iframe de la misma pantalla), o null */
  function ventanaDeAtras() {
    try {
      if (window.parent && window.parent !== window && window.parent.document) return window.parent;
    } catch (e) { /* otra procedencia: no se toca */ }
    return null;
  }

  /** Una función global de app.js: la de esta página o, en el panel, la de la pantalla de atrás */
  function funcionDeApp(nombre) {
    if (typeof window[nombre] === 'function') return window[nombre];
    const atras = ventanaDeAtras();
    if (atras && typeof atras[nombre] === 'function') return (...args) => atras[nombre](...args);
    return null;
  }

  /* ------------------------------------------------------------------------------------------------ buscador */
  function iniciarBuscador(raiz, enPanel) {
    const campo = document.getElementById('buscar-ayuda');
    const resultado = document.getElementById('ayuda-resultado');
    const contenedor = document.getElementById('ayuda-temas');
    const nada = document.getElementById('ayuda-nada');
    const otros = document.getElementById('ayuda-otros');
    const indice = raiz.querySelector(':scope > .ayuda-indice');
    if (!campo || !contenedor) return null;

    const temas = [...contenedor.querySelectorAll('article[data-tema]')];
    const grupos = [...contenedor.querySelectorAll(':scope > [role="group"]')];     // solo en la página entera
    const textos = new Map(temas.map(t => [t, plano(t.textContent + ' ' + (t.dataset.palabras || ''))]));
    const titulos = new Map(temas.map(t => [t, plano((t.querySelector('h2') || t).textContent)]));
    const porClave = new Map(temas.map(t => [t.dataset.tema, t]));

    function filtrar() {
      const palabras = plano(campo.value).split(' ').filter(Boolean);
      const buscando = palabras.length > 0;
      let n = 0;
      for (const t of temas) {
        const ver = buscando ? palabras.every(p => textos.get(t).includes(p)) : !(enPanel && t.hasAttribute('data-fuera'));
        t.hidden = !ver;
        if (ver && buscando) n++;
      }
      // En el panel, los temas que tienen lo buscado en su título van primero (en la página entera manda el índice)
      if (enPanel) {
        const enTitulo = t => buscando && palabras.every(p => titulos.get(t).includes(p));
        for (const t of [...temas.filter(enTitulo), ...temas.filter(t => !enTitulo(t))]) contenedor.append(t);
      }
      for (const g of grupos) g.hidden = !g.querySelector('article[data-tema]:not([hidden])');
      if (indice) {
        // Sin resultados, el índice queda completo: de ahí se puede ir a cualquier tema
        for (const li of indice.querySelectorAll('li[data-tema]')) {
          const t = porClave.get(li.dataset.tema);
          li.hidden = buscando && n > 0 && (!t || t.hidden);
        }
        for (const ol of indice.querySelectorAll('ol')) {
          const vacio = !ol.querySelector('li:not([hidden])');
          ol.hidden = vacio;
          const rotulo = ol.previousElementSibling;
          if (rotulo && rotulo.classList.contains('rotulo')) rotulo.hidden = vacio;
        }
      }
      if (otros) otros.hidden = buscando;
      if (nada) nada.hidden = !buscando || n > 0;
      if (resultado) {
        resultado.textContent = !buscando ? '' : n === 0 ? 'No hay temas con esas palabras.'
          : n === 1 ? 'Un tema con esas palabras.' : n + ' temas con esas palabras.';
        resultado.classList.toggle('oculto-visual', buscando && n === 0);   // lo dice el cuadro de abajo
      }
      return n;
    }

    function borrar() {
      if (!campo.value) return false;
      campo.value = '';
      filtrar();
      return true;
    }

    /** Lleva al tema que mejor responde (el que tiene lo buscado en su título; si no, el primero que se ve) y pone el
        foco en su título, para seguir con el teclado */
    function irAlPrimero() {
      const q = plano(campo.value);
      const palabras = q.split(' ').filter(Boolean);
      const visibles = temas.filter(x => !x.hidden);
      const tituloDe = x => plano((x.querySelector('h2') || x).textContent);
      const t = visibles.find(x => tituloDe(x).includes(q))
        || visibles.find(x => palabras.every(p => tituloDe(x).includes(p)))
        || visibles[0];
      if (!t) return;
      const titulo = t.querySelector('h2');
      t.scrollIntoView({ block: 'start' });
      if (titulo) {
        if (!titulo.hasAttribute('tabindex')) titulo.setAttribute('tabindex', '-1');
        titulo.focus({ preventScroll: true });
      }
    }

    campo.addEventListener('input', () => {
      filtrar();
      // Si la lectura iba más abajo, los resultados quedan justo debajo del buscador
      if (!enPanel && campo.value) {
        const caja = raiz.closest('.pagina');
        const arriba = caja ? caja.getBoundingClientRect().top : 0;
        if (raiz.getBoundingClientRect().top < arriba) contenedor.scrollIntoView({ block: 'start' });
      }
    });
    campo.addEventListener('search', filtrar);          // la equis de Edge dentro del campo
    campo.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        // Con texto, Esc lo borra (y no cierra el panel); vacío, sigue de largo: en el panel, lo cierra
        if (borrar()) { e.preventDefault(); e.stopPropagation(); }
      } else if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        if (campo.value) irAlPrimero();
      }
    });
    if (campo.value) filtrar();                          // /ayuda?q=…
    return { campo, filtrar, borrar, temas };
  }

  /* ------------------------------------------------------------------------------------------------ índice */
  function iniciarIndice(raiz, buscador) {
    const indice = raiz.querySelector(':scope > .ayuda-indice');
    const caja = raiz.closest('.pagina');
    if (!indice || !caja || !buscador) return null;
    const enlaces = new Map([...indice.querySelectorAll('a[href^="#"]')].map(a => [a.getAttribute('href').slice(1), a]));
    const banda = raiz.querySelector('.ayuda-buscar');
    let forzado = '', forzadoHasta = 0, pendiente = false;

    function marcar(clave) {
      for (const [k, a] of enlaces) {
        if (k === clave) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current');
      }
      const a = enlaces.get(clave);
      // Que el tema marcado se vea en el índice, si el índice se desplaza aparte (sin mover la página)
      if (a && indice.scrollHeight > indice.clientHeight + 1) {
        const arriba = a.getBoundingClientRect().top - indice.getBoundingClientRect().top + indice.scrollTop;
        if (arriba < indice.scrollTop) indice.scrollTop = Math.max(0, arriba - 40);
        else if (arriba + a.offsetHeight > indice.scrollTop + indice.clientHeight) {
          indice.scrollTop = arriba + a.offsetHeight - indice.clientHeight + 40;
        }
      }
    }

    function revisar() {
      pendiente = false;
      const tope = caja.getBoundingClientRect().top;
      if (banda) banda.toggleAttribute('data-pegado', raiz.getBoundingClientRect().top < tope);
      if (forzado && Date.now() < forzadoHasta) { marcar(forzado); return; }
      forzado = '';
      const visibles = buscador.temas.filter(t => !t.hidden);
      if (!visibles.length) return;
      let actual = visibles[0];
      for (const t of visibles) {
        if (t.getBoundingClientRect().top <= tope + 120) actual = t; else break;
      }
      if (caja.scrollTop + caja.clientHeight >= caja.scrollHeight - 2) actual = visibles[visibles.length - 1];
      marcar(actual.dataset.tema);
    }
    const programar = () => { if (!pendiente) { pendiente = true; requestAnimationFrame(revisar); } };
    caja.addEventListener('scroll', programar, { passive: true });
    window.addEventListener('resize', programar);

    // Enlaces a otro tema (índice y textos): si hay una búsqueda, se borra para que el tema se vea
    raiz.addEventListener('click', e => {
      const a = e.target.closest && e.target.closest('a[href^="#"]');
      if (!a || e.defaultPrevented) return;
      const clave = a.getAttribute('href').slice(1);
      if (!clave || !document.getElementById(clave)) return;
      buscador.borrar();
      forzar(clave);
    });
    /** El tema al que se acaba de ir queda marcado aunque la página no alcance a subirlo hasta arriba */
    function forzar(clave) {
      forzado = clave;
      forzadoHasta = Date.now() + 700;
      marcar(clave);
    }
    revisar();
    return { forzar };
  }

  /* ------------------------------------------------------------------------------------------------ teclas */
  /** Atajos vigentes [{tecla, descripcion, grupo}]: los de esta página o los de la pantalla de atrás */
  function atajosDe(atras) {
    try {
      if (atras) {
        if (typeof atras.atajosVigentes === 'function') return atras.atajosVigentes() || [];
        return botonesConTecla(atras.document);
      }
      if (typeof Atajos !== 'undefined' && Atajos && typeof Atajos.lista === 'function') return Atajos.lista();
    } catch (e) { /* sin registro: quedan las teclas escritas en la ayuda */ }
    return [];
  }

  /** Respaldo, si la pantalla de atrás no ofrece atajosVigentes(): los botones a la vista con la tecla escrita */
  function botonesConTecla(doc) {
    const lista = [];
    for (const b of doc.querySelectorAll('[aria-keyshortcuts]')) {
      if (!b.matches('button, a[href], [role="button"]') || b.disabled || b.closest('[inert], [hidden]')) continue;
      if (!(b.offsetWidth || b.offsetHeight || b.getClientRects().length)) continue;
      const copia = b.cloneNode(true);
      copia.querySelectorAll('.tecla, svg, .giro').forEach(x => x.remove());
      const descripcion = b.getAttribute('aria-label') || copia.textContent.replace(/\s+/g, ' ').trim() || b.title || '';
      for (const k of b.getAttribute('aria-keyshortcuts').split(/\s+/).filter(Boolean)) {
        const tecla = normalizar(k);
        if (/^(Shift\+)?F\d{1,2}$|^(Ctrl|Alt)\+/.test(tecla) && descripcion) {
          lista.push({ tecla, descripcion, grupo: 'En esta pantalla' });
        }
      }
    }
    return lista;
  }

  function filaDeTecla(tecla, descripcion) {
    const tr = document.createElement('tr');
    tr.dataset.cubre = tecla;
    const td = document.createElement('td');
    td.className = 'angosta';
    const chip = document.createElement('span');
    chip.className = 'tecla';
    chip.textContent = verTecla(tecla);
    td.append(chip);
    const celda = document.createElement('td');
    celda.textContent = descripcion;
    tr.append(td, celda);
    return tr;
  }

  /** Agrega a la tabla los atajos que no tiene; la muestra si queda con renglones */
  function completarTabla(tabla, atajos) {
    const cuerpo = tabla.tBodies[0];
    if (!cuerpo) return;
    const cubiertas = new Set();
    for (const tr of cuerpo.querySelectorAll('tr[data-cubre]')) {
      for (const k of tr.dataset.cubre.split(/\s+/).filter(Boolean)) cubiertas.add(normalizar(k));
    }
    for (const a of atajos) {
      const tecla = normalizar(a.tecla);
      if (!tecla || cubiertas.has(tecla) || !a.descripcion) continue;
      cubiertas.add(tecla);
      cuerpo.append(filaDeTecla(tecla, a.descripcion));
    }
    if (cuerpo.rows.length) tabla.hidden = false;
  }

  function iniciarTeclas(raiz, enPanel, temaVista) {
    const tablas = [...document.querySelectorAll('table[data-teclas][data-registro]')];
    if (!tablas.length) return;
    const atras = enPanel ? ventanaDeAtras() : null;
    if (enPanel && !atras) return;
    const atajos = atajosDe(atras);
    if (!atajos.length) return;
    const programa = atajos.filter(a => a.grupo === 'En todo el programa');
    const pantalla = atajos.filter(a => a.grupo !== 'En todo el programa');
    let paginaDeAtras = '';
    try { paginaDeAtras = atras ? (atras.document.body.dataset.pagina || '') : ''; } catch (e) { paginaDeAtras = ''; }
    for (const tabla of tablas) {
      if (tabla.dataset.registro === 'programa') completarTabla(tabla, programa);
      else if (tabla.dataset.registro === 'pantalla' && atras) {
        // Solo en el tema de la pantalla que está detrás del panel
        const tema = tabla.closest('article[data-tema]');
        if (tema && tema.dataset.tema === temaVista && temaVista === paginaDeAtras) completarTabla(tabla, pantalla);
      }
    }
  }

  /* ------------------------------------------------------------------------------------------------ carpeta */
  function iniciarCarpeta() {
    for (const b of document.querySelectorAll('[data-abrir-carpeta]')) {
      const abrir = funcionDeApp('mostrarCarpeta');
      if (!abrir) { b.hidden = true; continue; }
      b.addEventListener('click', async () => {
        if (b.getAttribute('aria-busy') === 'true') return;
        b.setAttribute('aria-busy', 'true');
        b.classList.add('es-cargando');
        try { await abrir(b.dataset.abrirCarpeta || 'datos'); } finally {
          b.removeAttribute('aria-busy');
          b.classList.remove('es-cargando');
        }
      });
    }
  }

  /* ------------------------------------------------------------------------------------------------ manual */
  // «Manual de uso (PDF)»: en este computador, el lector de PDF de Windows lo abre en su propia ventana (el programa
  // sigue donde estaba); desde otro equipo, o sin app.js, el enlace lleva al PDF en esta misma ventana.
  function iniciarManual() {
    for (const enlace of document.querySelectorAll('[data-abrir-manual]')) {
      enlace.addEventListener('click', async e => {
        const api = funcionDeApp('api');
        if (!api) return;
        e.preventDefault();
        if (enlace.getAttribute('aria-busy') === 'true') return;
        enlace.setAttribute('aria-busy', 'true');
        enlace.classList.add('es-cargando');
        try {
          const r = await api('/api/ayuda/abrir-manual', { method: 'POST' });
          if (r && r.ok === false && r.url) location.href = r.url;
        } catch (error) {
          const avisar = funcionDeApp('avisarError');
          if (avisar) avisar(error);
        } finally {
          enlace.removeAttribute('aria-busy');
          enlace.classList.remove('es-cargando');
        }
      });
    }
  }

  /* ------------------------------------------------------------------------------------------------ arranque */
  function iniciar() {
    const raiz = document.querySelector('[data-tema-vista]');
    if (!raiz) return;
    const enPanel = raiz.classList.contains('ayuda-en-panel');
    const temaVista = raiz.dataset.temaVista || '';
    const buscador = iniciarBuscador(raiz, enPanel);

    if (buscador) {
      const enfocar = () => { buscador.campo.focus(); buscador.campo.select(); };
      if (!enPanel && typeof Atajos !== 'undefined' && Atajos && typeof Atajos.registrar === 'function') {
        // En la página de ayuda, Ctrl+F y F1 buscan en la ayuda (F1 no abre la ayuda encima de la ayuda)
        Atajos.registrar({ tecla: 'Ctrl+F', descripcion: 'Buscar en la ayuda', accion: enfocar });
        Atajos.registrar({ tecla: 'F1', descripcion: 'Buscar en la ayuda', accion: enfocar });
      } else if (enPanel) {
        document.addEventListener('keydown', e => {
          if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'f' || e.key === 'F')) { e.preventDefault(); enfocar(); }
        });
      }
    }
    const indice = enPanel ? null : iniciarIndice(raiz, buscador);
    iniciarTeclas(raiz, enPanel, temaVista);
    iniciarCarpeta();
    iniciarManual();

    // Página entera: el tema pedido (/ayuda/<tema> o /ayuda#tema) a la vista
    if (!enPanel) {
      let destino = null;
      try { destino = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null; } catch (e) { destino = null; }
      destino = destino || (temaVista ? document.getElementById(temaVista) : null);
      if (destino && !destino.hidden && destino.matches('article[data-tema]')) {
        if (indice) indice.forzar(destino.dataset.tema);
        requestAnimationFrame(() => destino.scrollIntoView({ block: 'start' }));
      }
    }
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', iniciar);
  else iniciar();
})();
