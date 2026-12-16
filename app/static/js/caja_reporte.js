/* =====================================================================================================================
   Comparar la caja de un día con el reporte de Certipostal (F05). Plantilla: templates/_caja_reporte.html (parcial que
   incluyen la vista Mes y la caja del día). Se carga en el bloque «scripts», antes de Alpine.

   Uso desde cualquier pantalla que incluya el parcial:
     abrirComparacionReporte('2026-03-10')
     window.dispatchEvent(new CustomEvent('abrir-comparacion-reporte', { detail: { fecha: '2026-03-10' } }))

   Dispara en window, cada vez que cambia algo (reporte cargado, guías agregadas, valor o número corregido,
   observación, comparación quitada, guías de otros días guardadas):
     reporte-aplicado      detail: { fecha, estado ('coincide' | 'diferencias' | 'sin_comparar'), n_diferencias, otras }
                           (otras: los demás días que cambiaron, si los hubo)
     pendientes-cambiados  (los pendientes de la barra se vuelven a contar)
   Escucha movimiento-guardado (el editor de la venta que se abre con «Ver»): vuelve a pedir la comparación.

   Datos: /api/conciliacion/… de app/web/calendario.py. Nada se agrega sin confirmación; las casillas de las guías que
   faltan empiezan sin marcar. La pistola, con el cursor en «Buscar o pasar la pistola», busca la guía leída entre las
   diferencias y, si es de las que faltan, la marca.
   ===================================================================================================================== */
'use strict';

/** Abre la comparación de la caja de `fecha` ('AAAA-MM-DD') con el reporte de Certipostal. La página debe incluir
    _caja_reporte.html (si el cuadro todavía no está listo, se abre apenas lo esté). */
function abrirComparacionReporte(fecha) {
  const r = window.ComparacionReporte;
  if (r.comp) { r.comp.abrir(fecha); return; }
  r.pendiente = fecha;
  if (document.readyState === 'complete' && window.Alpine) {
    console.error('abrirComparacionReporte(): esta página no incluye _caja_reporte.html');
  }
}

(() => {
  window.ComparacionReporte = { comp: null, pendiente: null };
  window.addEventListener('abrir-comparacion-reporte', e => {
    const d = e.detail || {};
    if (d.fecha) abrirComparacionReporte(d.fecha);
  });

  const EXTENSIONES = /\.(csv|xlsx|xlsm)$/i;

  /* «martes 10 de marzo» (con el año solo si no es el de hoy) */
  const diaLargo = iso => {
    const t = fechaLarga(iso);
    return String(iso).slice(0, 4) === hoyISO().slice(0, 4) ? t.replace(/ de \d{4}$/, '') : t;
  };
  /* «uno», «uno y dos», «uno, dos y tres» */
  const unir = lista => (lista.length > 1 ? lista.slice(0, -1).join(', ') + ' y ' + lista[lista.length - 1] : lista[0] || '');
  /* «9 y 11 de marzo», «28 de febrero y 2 de marzo» */
  const listaFechas = fechas => {
    const grupos = [];
    for (const f of [...fechas].sort()) {
      const mes = f.slice(0, 7);
      const g = grupos[grupos.length - 1];
      if (g && g.mes === mes) g.dias.push(Number(f.slice(8, 10)));
      else grupos.push({ mes, dias: [Number(f.slice(8, 10))] });
    }
    const anio = hoyISO().slice(0, 4);
    return unir(grupos.map(g => {
      const nombre = nombreMes(Number(g.mes.slice(5, 7)));
      return `${unir(g.dias.map(String))} de ${nombre}${g.mes.slice(0, 4) === anio ? '' : ' de ' + g.mes.slice(0, 4)}`;
    }));
  };
  /* Texto para buscar: sin tildes, en minúscula */
  const normal = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
  /* Número de guía como lo guarda el programa (util.normalizar_guia): sin espacios, en mayúscula */
  const soloGuia = t => String(t ?? '').replace(/\s+/g, '').toUpperCase();

  /* Partes de la guía `a` con las cifras que cambian frente a `b` marcadas: [{texto, distinto}] */
  const segmentos = (a, b) => {
    a = String(a || '');
    b = String(b || '');
    const marcas = new Array(a.length).fill(false);
    if (a.length === b.length) {
      for (let i = 0; i < a.length; i++) marcas[i] = a[i] !== b[i];
    } else {
      let p = 0;
      while (p < a.length && p < b.length && a[p] === b[p]) p++;
      let s = 0;
      while (s < a.length - p && s < b.length - p && a[a.length - 1 - s] === b[b.length - 1 - s]) s++;
      for (let i = p; i < a.length - s; i++) marcas[i] = true;
    }
    const salida = [];
    for (let i = 0; i < a.length; i++) {
      const ultimo = salida[salida.length - 1];
      if (ultimo && ultimo.distinto === marcas[i]) ultimo.texto += a[i];
      else salida.push({ texto: a[i], distinto: marcas[i] });
    }
    return salida;
  };

  /* Errores que se muestran dentro del cuadro (los demás, en un aviso) */
  const EN_EL_CUADRO = [400, 409, 413, 415, 422, 423];

  document.addEventListener('alpine:init', () => {
    Alpine.data('comparacionReporte', () => ({
      abierto: false,
      fecha: '',
      c: null,                    // la comparación (GET /api/conciliacion/{fecha})
      carga: estadoCarga(),
      sinPermiso: false,
      faltan: [],                 // las guías que faltan, editables: {guia, valor_reporte, valor, marcada, pago, cliente, …}
      separadas: [],              // parejas que la persona dijo que son guías distintas: 'reporte|caja'
      q: '',
      encontradaGuia: '',
      lectura: '',
      verEncima: false,           // la lista plegada de las cobradas por encima del reporte
      pagoTodas: '',
      obs: '',
      obsGuardada: '',
      info: null,                 // lo que trajo el último archivo (carga)
      archivo: null,              // ese archivo, para pasarlo a otro día si no era de este
      errorCarga: '',
      errorLista: '',
      subiendo: false,
      encima: false,
      _arrastres: 0,
      guardandoObs: false,
      guardandoOtros: false,
      otrosGuardados: false,
      moviendo: false,
      agregando: false,
      ocupado: false,
      _preguntando: false,        // hay una confirmación abierta (un doble clic no deja otra en fila)
      token: '',
      _raizEl: null,              // el elemento del componente (init)

      /* La raíz del componente. No this.$root: en un método que llamó el botón de un renglón, $root se busca desde ese
         botón, y si el renglón ya salió de su lista («Usar el valor del reporte», «Usar el número del reporte», «Son
         guías distintas») da undefined y el foco se perdía en el cuerpo de la página (QA1-cajero-16). */
      _raiz() { return this._raizEl || this.$root; },

      init() {
        this._raizEl = this.$root;
        const r = window.ComparacionReporte;
        r.comp = this;
        if (r.pendiente) {
          const f = r.pendiente;
          r.pendiente = null;
          this.$nextTick(() => this.abrir(f));
        }
      },

      // ------------------------------------------------------------------------------------------ abrir y cerrar
      abrir(fecha) {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(String(fecha || ''))) return;
        if (this.abierto && fecha === this.fecha) { this.cargar(); return; }
        this._limpiar();
        this.fecha = fecha;
        this.token = tokenEnvio();
        this.abierto = true;
        this.cargar(true);
      },

      _limpiar() {
        Object.assign(this, {
          c: null, faltan: [], separadas: [], q: '', encontradaGuia: '', lectura: '', obs: '', obsGuardada: '',
          info: null, archivo: null, errorCarga: '', errorLista: '', otrosGuardados: false, sinPermiso: false,
          encima: false, _arrastres: 0, pagoTodas: '', verEncima: false,
        });
        this.carga.error = '';
      },

      alCerrar() {
        this._limpiar();
        this.fecha = '';
      },

      /* Algo escrito que se perdería al cerrar: guías marcadas o una observación sin guardar */
      hayCambios() {
        return this.nMarcadas() > 0 || (!!this.c && this.obs.trim() !== this.obsGuardada);
      },

      /* La pregunta al cerrar con algo sin guardar (opción descartar de x-dialogo, que usa Dialogos.pedirCierre):
         con guías marcadas dice lo que pasa con ellas, y con la observación si también se pierde. Con solo una
         observación sin guardar devuelve {}: queda la pregunta general, «¿Descartar lo que escribió?» (PE-28). */
      textoDescartar() {
        const n = this.nMarcadas();
        if (!n) return {};
        const obs = !!this.c && this.obs.trim() !== this.obsGuardada;
        return {
          titulo: n === 1 ? '¿Cerrar sin agregar la guía marcada?' : '¿Cerrar sin agregar las guías marcadas?',
          mensaje: (n === 1 ? 'La guía marcada no se agrega a la caja.' : `Las ${n} guías marcadas no se agregan a la caja.`)
            + (obs ? ' La observación tampoco se guarda.' : ''),
          boton: n === 1 ? 'Cerrar sin agregarla' : 'Cerrar sin agregarlas',
          cancelar: 'Seguir revisando',
        };
      },

      focoInicial() {
        if (!this.c) return null;
        if (!this.c.conciliacion && this.c.puede_cargar) return this.$refs.elegir;
        if (this.c.estado === 'diferencias') return this.$refs.buscar;
        return this._raiz().querySelector('.dialogo-pie [data-cerrar]');
      },

      /* Al llegar la comparación: el foco pasa al lugar útil si todavía está donde lo dejó el cuadro al abrirse */
      _enfocarTrasCargar() {
        const panel = this._raiz().querySelector('.dialogo-reporte');
        const a = document.activeElement;
        if (!panel || (a && panel.contains(a) && a !== panel && !a.matches('[data-cerrar]'))) return;
        const el = this.focoInicial();
        if (el && el.getClientRects().length && !el.disabled) el.focus();
      },

      // -------------------------------------------------------------------------------------------------- datos
      async cargar(primera = false) {
        const fecha = this.fecha;
        const r = await this.carga.correr(async () => {
          try {
            return await api(`/api/conciliacion/${fecha}`, { unico: 'comparacion-reporte' });
          } catch (e) {
            this.sinPermiso = e.status === 403;
            throw e;
          }
        });
        if (!r || !this.abierto || r.fecha !== this.fecha) return;
        this.aplicar(r);
        if (primera) this.$nextTick(() => this._enfocarTrasCargar());
      },

      /* Pone una comparación nueva sin perder lo que la persona marcó o escribió en las guías que siguen faltando */
      aplicar(r) {
        if (!r || r.fecha !== this.fecha) return;
        const previas = new Map(this.faltan.map(f => [f.guia, f]));
        const pago = this._pagoInicial(r);
        this.faltan = (r.faltan || []).map(f => {
          const datos = { valor_reporte: f.valor || 0, parecida: f.parecida || null, destino: f.destino || '',
            destinatario: f.destinatario || '', remitente: f.remitente || '' };
          const p = previas.get(f.guia);
          if (p) {
            if (!this._pagoValido(p.pago, r)) p.pago = pago;
            return Object.assign(p, datos);
          }
          return { guia: f.guia, ...datos, valor: f.valor > 0 ? f.valor : null, marcada: false, pago,
            cliente: f.remitente || '', error: '' };
        });
        const claves = new Set((r.parecidas || []).map(p => p.reporte + '|' + p.caja));
        this.separadas = this.separadas.filter(k => claves.has(k));
        this.c = r;
        const o = (r.conciliacion && r.conciliacion.observaciones) || '';
        if (this.obs.trim() === this.obsGuardada) this.obs = o;      // no pisa lo que se está escribiendo
        this.obsGuardada = o;
        if (!this._pagoValido(this.pagoTodas, r)) this.pagoTodas = pago;
        if (this.encontradaGuia && !this._buscar(this.encontradaGuia)) this.encontradaGuia = '';
      },

      _avisarCambio(otras = []) {
        const c = this.c;
        window.dispatchEvent(new CustomEvent('reporte-aplicado', { detail: {
          fecha: this.fecha, estado: c ? c.estado : null, n_diferencias: c ? c.n_diferencias : 0, otras } }));
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      },

      alCambiarMovimiento() {
        if (this.abierto && this.c) this.cargar();
      },

      // ---------------------------------------------------------------------------------------- cabeza y totales
      /* «Caja del viernes 8 de agosto de 2025 · importada de Excel» (la palabra del calendario) */
      subtitulo() {
        if (!this.fecha) return '';
        const c = this.c;
        const estado = !c ? '' : c.estado_caja === 'importada' ? ' · importada de Excel'
          : c.estado_caja === 'abierta' ? ' · abierta' : c.dia_cerrado ? ' · cerrada' : '';
        return `Caja del ${fechaLarga(this.fecha)}${estado}`;
      },

      textoEstado() {
        const c = this.c;
        if (!c) return '';
        if (c.estado === 'coincide') return 'Coincide';
        if (c.estado === 'diferencias') return plural(c.n_diferencias, 'diferencia', 'diferencias');
        return 'Sin comparar';
      },

      claseEstado() {
        const e = this.c ? this.c.estado : '';
        return e === 'coincide' ? 'estado-bien' : e === 'diferencias' ? 'estado-alerta' : '';
      },

      diaLargo(iso) { return diaLargo(iso || this.fecha); },

      archivosTexto() {
        const a = (this.c && this.c.conciliacion && this.c.conciliacion.archivos) || [];
        if (!a.length) return 'Reporte cargado';
        return a.length === 1 ? a[0] : `${a.length} reportes sumados: ${unir(a)}`;
      },

      cargadoTexto() {
        const k = this.c && this.c.conciliacion;
        if (!k) return '';
        const p = [`${plural(k.guias_reporte, 'guía', 'guías')} por ${pesos(k.valor_reporte)}`];
        if (k.cargada_por_nombre || k.cargada_en) {
          p.push(['Cargado', k.cargada_por_nombre ? `por ${k.cargada_por_nombre}` : '',
                  k.cargada_en ? `el ${marcaTiempo(k.cargada_en)}` : ''].filter(Boolean).join(' '));
        }
        return p.join(' · ');
      },

      /* La diferencia es la de las listas (faltan + por debajo − sobran): no cuentan lo cobrado por encima ni las
         guías de la caja de otro día, que se dicen aparte */
      notaDiferencia() {
        const c = this.c;
        const d = c ? c.totales.diferencia : null;
        if (!d) return '';
        const otras = c.otro_dia.length;
        const sinOtras = otras ? `sin contar ${plural(otras, 'guía', 'guías')} de otro día` : '';
        if (!c.n_diferencias) {
          if (otras) return sinOtras.charAt(0).toUpperCase() + sinOtras.slice(1);
          return this.hayEncima() || c.totales.reporte.valor !== c.totales.caja.valor ? 'Las mismas guías'
            : 'Mismas guías y mismo valor';
        }
        let t;
        if (d.guias > 0) t = `El reporte trae ${plural(d.guias, 'guía', 'guías')} más`;
        else if (d.guias < 0) t = `La caja tiene ${plural(-d.guias, 'guía', 'guías')} más`;
        else if (!c.faltan.length && !c.solo_en_caja.length) t = 'Las mismas guías, distinto valor';
        else t = 'El mismo número de guías';
        return otras ? `${t}, ${sinOtras}` : t;
      },

      claseDif(v) { return v ? 'es-distinta' : 'es-cero'; },

      /* Guías cobradas por encima del valor del reporte (no son diferencia) */
      hayEncima() { return !!(this.c && this.c.totales.encima && this.c.totales.encima.guias); },

      textoCoincide() {
        const c = this.c;
        if (!c) return '';
        // totales.reporte cuenta también las que están en la caja de otro día: no decir que están en ESTA caja
        const total = c.totales.reporte.guias;
        const otras = c.otro_dia.length;
        const n = total - otras;
        // las cobradas por encima del reporte se explican en su lista, justo debajo
        const valor = (c.por_encima || []).length ? '' : ' con el mismo valor';
        if (n <= 0) {
          return otras === 1 ? 'La guía del reporte está en la caja de otro día: se ve abajo.'
            : `Las ${numero(otras)} guías del reporte están en la caja de otro día: se ven abajo.`;
        }
        if (!otras) {
          return (n === 1 ? 'La guía del reporte está en la caja' : `Las ${numero(n)} guías del reporte están en la caja`)
            + `${valor}.`;
        }
        return `${n === 1 ? 'Una' : numero(n)} de las ${numero(total)} guías del reporte ${n === 1 ? 'está' : 'están'} `
          + `en esta caja${valor}; ${otras === 1 ? 'la otra está en la caja de otro día y se ve abajo'
            : `las otras ${numero(otras)} están en la caja de otro día y se ven abajo`}.`;
      },

      // ------------------------------------------------------------------------------------------- las listas
      _parActivo(reporte, caja) { return !this.separadas.includes(reporte + '|' + caja); },

      _coincide(guia, ...textos) {
        const q = normal(this.q);
        if (!q) return true;
        return soloGuia(guia).includes(soloGuia(this.q)) || textos.some(t => normal(t).includes(q));
      },

      pares() {
        if (!this.c) return [];
        return (this.c.parecidas || []).filter(p => this._parActivo(p.reporte, p.caja)
          && (this._coincide(p.reporte) || this._coincide(p.caja)));
      },

      _faltanTodas() { return this.faltan.filter(f => !(f.parecida && this._parActivo(f.guia, f.parecida))); },

      faltanSueltas() {
        return this._faltanTodas().filter(f => this._coincide(f.guia, f.destino, f.destinatario, f.remitente));
      },

      sobranSueltas() {
        if (!this.c) return [];
        return this.c.solo_en_caja.filter(s => !(s.parecida && this._parActivo(s.parecida, s.guia))
          && this._coincide(s.guia, s.movimiento && s.movimiento.tercero, s.movimiento && s.movimiento.destino));
      },

      valorDistinto() { return this.c ? this.c.valor_distinto.filter(v => this._coincide(v.guia)) : []; },

      otroDia() { return this.c ? this.c.otro_dia.filter(o => this._coincide(o.guia)) : []; },

      porEncima() { return this.c ? (this.c.por_encima || []).filter(v => this._coincide(v.guia)) : []; },

      /* La lista plegada se ve al abrirla o al buscar */
      encimaVisible() { return this.verEncima || !!this.q.trim(); },

      hayResultado() {
        return !!(this.pares().length || this.faltanSueltas().length || this.sobranSueltas().length
          || this.valorDistinto().length || this.otroDia().length || this.porEncima().length);
      },

      resumenDiferencias() {
        if (this.lectura) return this.lectura;
        const c = this.c;
        return c ? `${plural(c.n_diferencias, 'diferencia', 'diferencias')} por revisar` : '';
      },

      encontrada(guia) { return !!guia && this.encontradaGuia === guia; },

      segmentos(a, b) { return segmentos(a, b); },

      personas(f) {
        return [f.destinatario ? `Para ${f.destinatario}` : '', f.remitente ? `de ${f.remitente}` : '']
          .filter(Boolean).join(' · ');
      },

      registro(m) {
        if (!m) return '';
        const pago = m.es_credito ? 'A crédito' + (m.tercero ? `, ${m.tercero}` : '') : (m.cuenta || 'Venta');
        return [pago, m.destino].filter(Boolean).join(' · ');
      },

      textoOtroDia(o) {
        return o.lado === 'reporte' ? `Registrada en la caja del ${diaLargo(o.fecha)}`
          : `En el reporte del ${diaLargo(o.fecha)}`;
      },

      notaFaltan() {
        const l = this._faltanTodas();
        const total = l.reduce((s, f) => s + (f.valor_reporte || 0), 0);
        return `${plural(l.length, 'guía', 'guías')} por ${pesos(total)}`
          + (this.puedeCorregir() ? ' · marque las que quiera agregar a la caja' : '');
      },

      notaSobran() {
        const l = this.c ? this.c.solo_en_caja.filter(s => !(s.parecida && this._parActivo(s.parecida, s.guia))) : [];
        return `${plural(l.length, 'guía', 'guías')} por ${pesos(l.reduce((s, x) => s + (x.valor || 0), 0))}`;
      },

      /* «2 guías · el reporte dice $ 3.000 más» */
      notaValor() {
        const l = this.c ? this.c.valor_distinto : [];
        const d = l.reduce((s, v) => s + (v.valor_reporte - v.valor_caja), 0);
        return plural(l.length, 'guía', 'guías')
          + (d ? ` · el reporte dice ${pesos(Math.abs(d))} ${d > 0 ? 'más' : 'menos'}` : '');
      },

      /* «35 guías · $ 245.000 más que el reporte · no cuentan como diferencia» */
      notaEncima() {
        const e = this.c ? this.c.totales.encima : null;
        if (!e || !e.guias) return '';
        return `${plural(e.guias, 'guía', 'guías')} · ${pesos(e.valor)} más que el reporte · no cuentan como diferencia`;
      },

      ver(m) { if (m) editarMovimiento(m); },

      separar(p, boton) {
        const lugar = this._lugarDe(boton);
        this.separadas.push(p.reporte + '|' + p.caja);
        this.lectura = `Las guías ${p.reporte} y ${p.caja} quedaron cada una en su lista.`;
        this.$nextTick(() => this._volverAlLugar(lugar));
      },

      // ------------------------------------------------------------------------------------ buscar y la pistola
      _buscar(guia) {
        const g = soloGuia(guia);
        const c = this.c;
        if (!g || !c) return null;
        const p = (c.parecidas || []).find(x => this._parActivo(x.reporte, x.caja) && (x.reporte === g || x.caja === g));
        if (p) return { guia: g, texto: `posible error de digitación con la guía ${p.reporte === g ? p.caja : p.reporte}` };
        const f = this._faltanTodas().find(x => x.guia === g);
        if (f) return { guia: g, fila: f, texto: 'está en el reporte y falta en la caja' };
        if (c.solo_en_caja.some(x => x.guia === g)) return { guia: g, texto: 'está en la caja y no en el reporte' };
        const v = c.valor_distinto.find(x => x.guia === g);
        if (v) return { guia: g, texto: `en la caja por ${pesos(v.valor_caja)}; el reporte dice ${pesos(v.valor_reporte)}` };
        const o = c.otro_dia.find(x => x.guia === g);
        if (o) return { guia: g, texto: this.textoOtroDia(o).toLowerCase() };
        const e = (c.por_encima || []).find(x => x.guia === g);
        if (e) {
          return { guia: g, encima: true, texto: `cobrada por ${pesos(e.valor_caja)}, por encima de los `
            + `${pesos(e.valor_reporte)} del reporte (no es diferencia)` };
        }
        return null;
      },

      /* La pistola leyó una guía con el cursor en «Buscar o pasar la pistola» (o se escribió completa con Enter) */
      leerGuia(codigo) {
        const g = soloGuia(codigo);
        if (!g) return;
        this.q = '';
        const e = this._buscar(g);
        if (!e) {
          this.encontradaGuia = '';
          this.lectura = `La guía ${g} no está entre las diferencias de este día.`;
          Sonido.error();
          return;
        }
        this.encontradaGuia = e.guia;
        if (e.encima) this.verEncima = true;
        if (e.fila && this.puedeCorregir()) {
          if (!e.fila.marcada) {
            e.fila.marcada = true;
            this.alMarcar(e.fila, false);
          }
          this.lectura = e.fila.valor > 0 ? `Guía ${g} marcada para agregar.`
            : `Guía ${g} marcada: escriba su valor, el reporte no lo trae.`;
          Sonido.ok();
        } else {
          this.lectura = `Guía ${g}: ${e.texto}.`;
        }
        this.$nextTick(() => {      // la fila de la guía (en una pareja, data-guia lleva las dos)
          const fila = this._raiz().querySelector(`tr[data-guia~="${CSS.escape(e.guia)}"]`);
          if (fila) fila.scrollIntoView({ block: 'nearest' });
        });
      },

      /* Enter en la búsqueda: si lo escrito es una guía completa, como si se leyera; si no, solo filtra */
      buscarExacta() {
        const g = soloGuia(this.q);
        if (g && this._buscar(g)) this.leerGuia(g);
      },

      // ------------------------------------------------------------------------------ marcar y agregar las que faltan
      puedeCorregir() { return !!this.c && this.c.puede_corregir; },

      cuentas() { return (this.c && this.c.cuentas) || []; },

      _pagoInicial(r = this.c) {
        const cs = (r && r.cuentas) || [];
        const ef = cs.find(x => x.clave === 'efectivo') || cs.find(x => x.tipo === 'efectivo') || cs[0];
        return ef ? 'c:' + ef.id : 'credito';
      },

      _pagoValido(p, r = this.c) {
        return p === 'credito' || ((r && r.cuentas) || []).some(x => 'c:' + x.id === p);
      },

      _nombrePago(p) {
        if (p === 'credito') return 'Crédito';
        const cu = this.cuentas().find(x => 'c:' + x.id === p);
        return cu ? cu.nombre : '';
      },

      _marcadas() { return this._faltanTodas().filter(f => f.marcada); },

      nMarcadas() { return this._marcadas().length; },

      totalMarcadas() { return this._marcadas().reduce((s, f) => s + (Number(f.valor) || 0), 0); },

      desglose() {
        const grupos = new Map();
        for (const f of this._marcadas()) {
          const k = this._nombrePago(f.pago);
          grupos.set(k, (grupos.get(k) || 0) + (Number(f.valor) || 0));
        }
        return [...grupos].map(([k, v]) => `${k} ${pesos(v)}`).join(' · ');
      },

      alMarcar(f, enfocar = true) {
        this.errorLista = '';
        f.error = '';
        if (f.marcada && !(Number(f.valor) > 0) && enfocar) {
          this.$nextTick(() => {
            const el = document.getElementById('cr-valor-' + f.guia);
            if (el) el.focus();
          });
        }
      },

      marcarTodas(si) {
        for (const f of this.faltanSueltas()) {
          f.marcada = si;
          if (!si) f.error = '';
        }
        this.errorLista = '';
        // «Marcar todas» se oculta al marcarlas y «Quitar marcas» al quitarlas: el foco pasa al otro botón
        this.$nextTick(() => {
          if (!this._focoPerdido()) return;
          this._enfocar(this._raiz().querySelector(`[data-accion="${si ? 'quitar-marcas' : 'marcar-todas'}"]`))
            || this._enfocar(this.focoInicial());
        });
      },

      ponerPagoATodas() {
        for (const f of this._marcadas()) {
          f.pago = this.pagoTodas;
          f.error = '';
        }
      },

      /* Un dato que falta en una guía marcada: el mensaje bajo la lista y el cursor en el campo */
      _errorEn(f, campo, mensaje) {
        this.errorLista = mensaje;
        if (f) {
          f.error = campo;
          this.$nextTick(() => {
            const el = document.getElementById(`cr-${campo}-${f.guia}`);
            if (el) { el.scrollIntoView({ block: 'nearest' }); el.focus(); }
          });
        }
      },

      async agregarMarcadas() {
        if (this.agregando || !this.puedeCorregir()) return;
        const marcadas = this._marcadas();
        if (!marcadas.length) { this.errorLista = 'Marque al menos una guía.'; return; }
        for (const f of marcadas) {
          f.error = '';
          if (!(Number(f.valor) > 0)) {
            this._errorEn(f, 'valor', `La guía ${f.guia} no tiene valor: escríbalo o quítele la marca.`);
            return;
          }
          if (f.pago === 'credito' && !String(f.cliente || '').trim()) {
            this._errorEn(f, 'cliente', `La guía ${f.guia} es a crédito: escriba el cliente.`);
            return;
          }
          if (!this._pagoValido(f.pago)) {
            this._errorEn(f, 'pago', `Elija la forma de pago de la guía ${f.guia}.`);
            return;
          }
        }
        const n = marcadas.length;
        const total = this.totalMarcadas();
        const si = await this._preguntar({
          titulo: `¿Agregar ${plural(n, 'guía', 'guías')} a la caja del ${diaLargo(this.fecha)}?`,
          mensaje: `${n === 1 ? 'Queda registrada como venta' : 'Quedan registradas como ventas'} por ${pesos(total)}.`,
          detalle: this.desglose(),
          boton: n === 1 ? 'Agregar la guía' : `Agregar las ${numero(n)} guías`,
        });
        if (!si) return;
        this.agregando = true;
        this.errorLista = '';
        const guias = marcadas.map(f => {
          const credito = f.pago === 'credito';
          return { guia: f.guia, valor: Number(f.valor), es_credito: credito,
            cuenta_id: credito ? null : Number(String(f.pago).slice(2)),
            cliente: credito ? String(f.cliente || '').trim() : null };
        });
        try {
          const r = await api(`/api/conciliacion/${this.fecha}/agregar`, {
            method: 'POST', body: { guias, token_envio: this.token } });
          this.token = tokenEnvio();
          this.lectura = '';
          this.encontradaGuia = '';
          this.aplicar(r);
          const res = r.resultado || { creados: 0, omitidos: [], valor: 0 };
          const omitidas = res.omitidos || [];
          const detalle = [
            res.creados ? `${res.creados === 1 ? 'Venta' : 'Ventas'} por ${pesos(res.valor)}.` : '',
            // «… 101, 102, 103 y 2 más.» (antes «… 103….»: puntos suspensivos y punto)
            omitidas.length ? `${plural(omitidas.length, 'ya estaba registrada', 'ya estaban registradas')}: `
              + `${omitidas.length > 4 ? `${omitidas.slice(0, 3).join(', ')} y ${omitidas.length - 3} más` : unir(omitidas)}.`
              : '',
          ].filter(Boolean).join(' ');
          avisar(res.creados ? `${plural(res.creados, 'guía agregada', 'guías agregadas')} a la caja`
            : 'No se agregó ninguna guía', { tipo: res.creados ? 'ok' : 'info', detalle });
          this._avisarCambio();
          this.$nextTick(() => this._enfocarTrasAgregar());
        } catch (e) {
          if (EN_EL_CUADRO.includes(e.status)) {
            const texto = e.message || '';
            const m = /gu[ií]a (\S+?)[\s:.,]/i.exec(texto);
            const f = m ? this.faltan.find(x => x.guia === soloGuia(m[1])) : null;
            const campo = /cliente/i.test(texto) ? 'cliente' : /forma de pago/i.test(texto) ? 'pago' : 'valor';
            this._errorEn(f && f.marcada ? f : null, campo, texto);
            if (e.status === 423) this.cargar();
          } else {
            avisarError(e);
          }
        } finally {
          this.agregando = false;
        }
      },

      _enfocarTrasAgregar() {
        if (this._focoPerdido()) this._enfocar(this.focoInicial());
      },

      /* ------------------------------------------------------------------- el foco después de una acción
         El botón que se usó puede irse de la pantalla: el renglón sale de su lista («Usar el valor del reporte»,
         «Usar el número del reporte», «Son guías distintas») o el botón se oculta («Guardar la observación», «Marcar
         todas»). El foco quedaba en el cuerpo de la página y Tab volvía a empezar por «Cerrar» (QA1-cajero-16). */

      /* El foco ya no está en algo visible del cuadro */
      _focoPerdido() {
        const a = document.activeElement;
        const panel = this._raiz().querySelector('.dialogo-reporte');
        return !a || a === document.body || !a.isConnected || !a.getClientRects().length || !panel || !panel.contains(a);
      },

      _enfocar(el) {
        if (!el || !el.isConnected || el.disabled || !el.getClientRects().length) return false;
        el.focus();
        return document.activeElement === el;
      },

      _filas(lista) { return [...lista.querySelectorAll('tbody > tr')].filter(f => f.getClientRects().length); },

      _primerControl(fila) {
        return [...fila.querySelectorAll('button, input, select')].find(el => !el.disabled && el.getClientRects().length);
      },

      /* Dónde está el botón de un renglón: su lista, el número de renglón y qué hace (data-accion) */
      _lugarDe(boton) {
        const fila = boton && boton.closest && boton.closest('tr');
        const lista = fila && fila.closest('section.cr-lista');
        return lista ? { lista, i: this._filas(lista).indexOf(fila), accion: boton.dataset.accion || '' } : null;
      },

      /* El renglón se fue de su lista: el foco pasa al mismo botón del renglón que quedó en su lugar (el siguiente; el
         anterior si era el último); si la lista quedó vacía, al primer renglón de la siguiente lista de diferencias; si
         ya no hay diferencias, a lo de focoInicial(). Solo si el foco se perdió. */
      _volverAlLugar(lugar) {
        if (!this._focoPerdido()) return;
        if (lugar && lugar.i >= 0) {
          const filas = this._filas(lugar.lista);
          const fila = filas[Math.min(lugar.i, filas.length - 1)];
          if (fila && (this._enfocar(fila.querySelector(`[data-accion="${lugar.accion}"]`))
                       || this._enfocar(this._primerControl(fila)))) return;
          const listas = [...this._raiz().querySelectorAll('section.cr-lista[data-diferencias]')]
            .filter(s => s !== lugar.lista && s.getClientRects().length);
          const despues = listas.filter(s => lugar.lista.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING);
          for (const s of [...despues, ...listas.filter(s => !despues.includes(s))]) {
            const f = this._filas(s)[0];
            if (f && this._enfocar(this._primerControl(f))) return;
          }
        }
        this._enfocar(this.focoInicial());
      },

      /* confirmar() de app.js encola las preguntas: con un doble clic en «Agregar las marcadas» (o en «Usar el valor
         del reporte») salía una segunda confirmación igual al aceptar la primera. Una sola a la vez. */
      async _preguntar(opciones) {
        if (this._preguntando) return false;
        this._preguntando = true;
        try { return await confirmar(opciones); } finally { this._preguntando = false; }
      },

      // ----------------------------------------------------------------------------------- corregir una venta
      _errorAccion(e) {
        if (EN_EL_CUADRO.includes(e.status)) {
          avisar(e.message, { tipo: 'atencion' });
          this.cargar();
        } else {
          avisarError(e);
        }
      },

      async usarValor(v, boton) {
        if (this.ocupado) return;
        const lugar = this._lugarDe(boton);
        const si = await this._preguntar({
          titulo: `¿Poner ${pesos(v.valor_reporte)} a la guía ${v.guia}?`,
          mensaje: `En la caja está por ${pesos(v.valor_caja)} y el reporte de Certipostal dice ${pesos(v.valor_reporte)}. `
            + 'La venta queda con el valor del reporte.',
          detalle: 'El cambio queda en el historial de la venta.',
          boton: 'Usar el valor del reporte',
        });
        if (!si) return;
        this.ocupado = true;
        try {
          const r = await api(`/api/conciliacion/${this.fecha}/usar-valor`, {
            method: 'POST', body: { movimiento_id: v.movimiento.id } });
          this.aplicar(r);
          avisar(`Guía ${v.guia}: ahora por ${pesos(v.valor_reporte)}`);
          this._avisarCambio();
        } catch (e) {
          this._errorAccion(e);
        } finally {
          this.ocupado = false;
          this.$nextTick(() => this._volverAlLugar(lugar));
        }
      },

      async usarGuia(p, boton) {
        if (this.ocupado) return;
        const lugar = this._lugarDe(boton);
        const si = await this._preguntar({
          titulo: `¿Cambiar la guía ${p.caja} por ${p.reporte}?`,
          mensaje: `La venta de ${pesos(p.valor)} queda con el número que trae el reporte de Certipostal.`,
          detalle: 'Hágalo solo si el número se escribió mal en la caja. El cambio queda en el historial de la venta.',
          boton: 'Usar el número del reporte',
        });
        if (!si) return;
        this.ocupado = true;
        try {
          const r = await api(`/api/conciliacion/${this.fecha}/usar-guia`, {
            method: 'POST', body: { movimiento_id: p.movimiento.id, guia: p.reporte } });
          this.aplicar(r);
          avisar(`La venta quedó con la guía ${p.reporte}`);
          this._avisarCambio();
        } catch (e) {
          this._errorAccion(e);
        } finally {
          this.ocupado = false;
          this.$nextTick(() => this._volverAlLugar(lugar));
        }
      },

      // ------------------------------------------------------------------------------------------- el archivo
      _conArchivos(e) {
        const t = e.dataTransfer && e.dataTransfer.types;
        return !!t && [...t].includes('Files');
      },

      entrar(e) {
        if (!this._conArchivos(e)) return;
        this._arrastres += 1;
        this.encima = !!this.c && this.c.puede_cargar;
      },

      sobre(e) {
        if (!this._conArchivos(e)) return;
        e.dataTransfer.dropEffect = this.c && this.c.puede_cargar && !this.subiendo ? 'copy' : 'none';
      },

      salir(e) {
        if (!this._conArchivos(e)) return;
        this._arrastres = Math.max(0, this._arrastres - 1);
        if (!this._arrastres) this.encima = false;
      },

      soltar(e) {
        this._arrastres = 0;
        this.encima = false;
        const archivos = e.dataTransfer && e.dataTransfer.files;
        if (!archivos || !archivos.length) return;
        if (archivos.length > 1) {
          avisar('Se leyó solo el primer archivo', { tipo: 'info', detalle: 'Suelte los reportes de a uno: cada uno se suma al anterior.' });
        }
        this.subir(archivos[0]);
      },

      elegido(e) {
        const archivo = e.target.files && e.target.files[0];
        e.target.value = '';
        if (archivo) this.subir(archivo);
      },

      _info(carga) {
        return { otros_dias: [], advertencias: [], catalogo: { nuevas: 0, actualizadas: 0 }, pista: null, ...(carga || {}) };
      },

      async subir(archivo) {
        const c = this.c;
        if (!c || this.subiendo) return;
        if (!c.puede_cargar) {
          avisar(c.mes_cerrado ? c.mes_cerrado.mensaje : 'No se puede comparar este día con el reporte.', { tipo: 'atencion' });
          return;
        }
        const nombre = archivo.name || 'reporte.csv';
        if (!EXTENSIONES.test(nombre)) {
          this.errorCarga = `«${nombre}» no es un reporte de Certipostal. Elija el archivo .csv que descarga de la `
            + 'plataforma o su copia en Excel (.xlsx).';
          return;
        }
        this.errorCarga = '';
        this.subiendo = true;
        const fecha = this.fecha;
        const form = new FormData();
        form.append('archivo', archivo, nombre);
        try {
          const r = await api(`/api/conciliacion/${fecha}/reporte`, { method: 'POST', form });
          if (fecha !== this.fecha) return;
          this.archivo = archivo;
          this.info = this._info(r.carga);
          this.otrosGuardados = false;
          this.lectura = '';
          this.aplicar(r);
          this._avisarCambio();
          this.$nextTick(() => {
            const el = this.focoInicial();
            if (el && el.getClientRects().length) el.focus();
          });
        } catch (e) {
          if (EN_EL_CUADRO.includes(e.status)) this.errorCarga = e.message;
          else avisarError(e);
        } finally {
          this.subiendo = false;
        }
      },

      textoCarga() {
        const i = this.info;
        if (!i) return '';
        const dia = diaLargo(this.fecha);
        // CJ15: el reporte queda guardado al subirlo (con la comparación del día); se dice en cuanto termina de leerlo
        if (!i.ya_estaban) return `${i.archivo} quedó guardado: ${plural(i.guias_dia, 'guía', 'guías')} del ${dia}.`;
        if (!i.nuevas) {
          return i.guias_dia === 1 ? `${i.archivo}: su guía del ${dia} ya estaba en la comparación.`
            : `${i.archivo}: sus ${numero(i.guias_dia)} guías del ${dia} ya estaban en la comparación.`;
        }
        return `${i.archivo} quedó guardado: ${plural(i.nuevas, 'guía nueva', 'guías nuevas')} del ${dia}; `
          + `${numero(i.ya_estaban)} ${i.ya_estaban === 1 ? 'ya estaba' : 'ya estaban'} en la comparación.`;
      },

      textoCatalogo() {
        const i = this.info;
        if (!i) return '';
        const p = [];
        if (i.sin_fecha && i.sin_fecha === i.guias_dia && !i.pista) {
          p.push(`El archivo no trae la fecha de cada guía: se tomaron como del ${diaLargo(this.fecha)}.`);
        }
        const n = i.catalogo.nuevas || 0, a = i.catalogo.actualizadas || 0;
        const cifras = [n ? plural(n, 'nueva', 'nuevas') : '', a ? plural(a, 'actualizada', 'actualizadas') : ''].filter(Boolean);
        p.push('Las guías quedan guardadas: al pasar la pistola por ellas se llenan solos el destino y el valor'
          + (cifras.length ? ` (${cifras.join(', ')}).` : '.'));
        return p.join(' ');
      },

      otrosTitulo() {
        const o = this.info ? this.info.otros_dias : [];
        const n = o.reduce((s, x) => s + (x.guias || 0), 0);
        return `El archivo también trae ${plural(n, 'guía', 'guías')} de ${o.length === 1 ? 'otro día' : 'otros días'}: `
          + `${listaFechas(o.map(x => x.fecha))}.`;
      },

      otrosPorGuardar() { return this.info ? this.info.otros_dias.filter(x => !x.mes_cerrado && !x.sin_permiso) : []; },

      otrosDetalle() {
        const o = this.info ? this.info.otros_dias : [];
        const p = ['No entran en esta comparación.'];
        const cerradas = o.filter(x => x.mes_cerrado);
        const vedadas = o.filter(x => x.sin_permiso && !x.mes_cerrado);
        const ya = o.filter(x => x.comparado && !x.mes_cerrado && !x.sin_permiso);
        if (this.otrosGuardados) {
          p.push('Ya quedaron en la comparación de su día.');
        } else if (this.otrosPorGuardar().length) {
          p.push('Guárdelas en la comparación de su día y no tendrá que volver a cargar el archivo'
            + (ya.length ? ` (en el ${listaFechas(ya.map(x => x.fecha))} se suman a lo que ya había).` : '.'));
        }
        if (cerradas.length) p.push(`Las del ${listaFechas(cerradas.map(x => x.fecha))} no se guardan: ese mes está cerrado.`);
        if (vedadas.length) {
          p.push(`Las del ${listaFechas(vedadas.map(x => x.fecha))} no se guardan: no tiene permiso para ver los `
            + 'movimientos de otros días.');
        }
        return p.join(' ');
      },

      async guardarOtros() {
        if (!this.info || this.guardandoOtros) return;
        this.guardandoOtros = true;
        try {
          const r = await api('/api/conciliacion/otros-dias', {
            method: 'POST', body: { token: this.info.token, excluir: this.fecha } });
          this.otrosGuardados = true;
          const g = r.guardados || [];
          const nuevas = g.reduce((s, x) => s + (x.nuevas || 0), 0);
          if (g.length) {
            avisar(`Guías guardadas en ${g.length === 1 ? 'la comparación del' : 'las comparaciones del'} `
              + listaFechas(g.map(x => x.fecha)), { detalle: `${plural(nuevas, 'guía nueva', 'guías nuevas')}.` });
          } else {
            avisar('No había guías para guardar', { tipo: 'info' });
          }
          this._avisarCambio(g.map(x => x.fecha));
        } catch (e) {
          avisarError(e);
        } finally {
          this.guardandoOtros = false;
          this.$nextTick(() => { if (this._focoPerdido()) this._enfocar(this.focoInicial()); });   // el botón se oculta
        }
      },

      pistaTitulo() { return this.info && this.info.pista ? `¿Es el reporte del ${diaLargo(this.info.pista.fecha)}?` : ''; },

      pistaDetalle() {
        const p = this.info && this.info.pista;
        if (!p) return '';
        return `${numero(p.guias)} de sus ${numero(p.total)} guías están registradas en la caja de ese día. El archivo no `
          + `trae la fecha de cada guía y se tomó como del ${diaLargo(this.fecha)}.`
          + (p.sin_permiso ? ' Para pasarlo a ese día, pídaselo a la administradora: usted no tiene permiso para ver '
            + 'los movimientos de otros días.' : '');
      },

      /* «Pasarlo al …»: no si el cajero no ve ese día (F15, la carga respondería 403) */
      puedeMover() {
        const c = this.c, p = this.info && this.info.pista;
        return !!(p && !p.sin_permiso && this.archivo && c && c.conciliacion && c.conciliacion.archivos.length === 1
          && c.puede_corregir && p.fecha <= hoyISO());
      },

      /* El reporte era de otro día: queda en ese día y se quita de este */
      async moverAlDia() {
        const p = this.info && this.info.pista;
        if (!p || this.moviendo) return;
        const desde = this.fecha;
        const si = await this._preguntar({
          titulo: `¿Pasar el reporte al ${diaLargo(p.fecha)}?`,
          mensaje: `El reporte queda en la comparación del ${diaLargo(p.fecha)} y se quita la del ${diaLargo(desde)}.`,
          detalle: 'La caja de los dos días no cambia.',
          boton: 'Pasar el reporte',
        });
        if (!si) return;
        this.moviendo = true;
        const archivo = this.archivo;
        try {
          const form = new FormData();
          form.append('archivo', archivo, archivo.name || 'reporte.csv');
          const r = await api(`/api/conciliacion/${p.fecha}/reporte`, { method: 'POST', form });
          try {
            await api(`/api/conciliacion/${desde}/quitar`, { method: 'POST' });
          } catch (e) {
            avisar(`El reporte quedó también en el ${diaLargo(desde)}`, { tipo: 'atencion',
              detalle: `No se pudo quitar de ese día: ${e.message}` });
          }
          this._limpiar();
          this.fecha = p.fecha;
          this.token = tokenEnvio();
          this.archivo = archivo;
          this.info = this._info(r.carga);
          this.aplicar(r);
          avisar(`Reporte pasado al ${diaLargo(p.fecha)}`);
          this._avisarCambio([desde]);
        } catch (e) {
          if (EN_EL_CUADRO.includes(e.status) || e.status === 403) this.errorCarga = e.message;
          else avisarError(e);
        } finally {
          this.moviendo = false;
          this.$nextTick(() => { if (this._focoPerdido()) this._enfocar(this.focoInicial()); });   // otro día en el cuadro
        }
      },

      // ---------------------------------------------------------------------------- observación y quitar
      anotadaTexto() {
        const k = this.c && this.c.conciliacion;
        if (!k || !k.observaciones || !k.revisada_por_nombre) return `${this.obs.length} de 500 caracteres`;
        return `Anotada por ${k.revisada_por_nombre}${k.revisada_en ? ' el ' + marcaTiempo(k.revisada_en) : ''}`;
      },

      async guardarObs() {
        if (this.guardandoObs || !this.c) return;
        this.guardandoObs = true;
        const texto = this.obs.trim();
        try {
          const r = await api(`/api/conciliacion/${this.fecha}/observacion`, {
            method: 'POST', body: { observaciones: texto || null } });
          this.obs = texto;
          this.obsGuardada = texto;
          this.aplicar(r);
          avisar(texto ? 'Observación guardada' : 'Observación borrada');
          this._avisarCambio();
        } catch (e) {
          this._errorAccion(e);
        } finally {
          this.guardandoObs = false;
          // guardada, el botón se oculta: el foco vuelve a la observación
          this.$nextTick(() => {
            if (this._focoPerdido()) this._enfocar(this._raiz().querySelector('#cr-obs')) || this._enfocar(this.focoInicial());
          });
        }
      },

      async quitar() {
        if (this.ocupado || !this.c) return;
        const si = await this._preguntar({
          titulo: `¿Quitar la comparación del ${diaLargo(this.fecha)}?`,
          mensaje: 'Se borran las guías del reporte cargadas para este día y la observación. La caja no cambia: las '
            + 'ventas siguen registradas.',
          detalle: 'Puede volver a compararla con el reporte cuando quiera.',
          boton: 'Quitar la comparación', peligro: true, icono: 'papelera',
        });
        if (!si) return;
        this.ocupado = true;
        try {
          const r = await api(`/api/conciliacion/${this.fecha}/quitar`, { method: 'POST' });
          Object.assign(this, { info: null, archivo: null, faltan: [], separadas: [], q: '', lectura: '',
            encontradaGuia: '', obs: '', obsGuardada: '', errorLista: '', errorCarga: '' });
          this.aplicar(r);
          avisar('Comparación quitada', { detalle: 'Las guías siguen guardadas para la pistola.' });
          this._avisarCambio();
          this.$nextTick(() => {
            const el = this.focoInicial();
            if (el && el.getClientRects().length) el.focus();
          });
        } catch (e) {
          this._errorAccion(e);
        } finally {
          this.ocupado = false;
        }
      },
    }));
  });
})();
