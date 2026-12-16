/* =====================================================================================================================
   Movimientos (app/templates/movimientos.html): todo lo registrado, con filtros, totales y páginas de 50.

   Componente «movimientos» (Alpine.data). Los filtros viven en la dirección (G15), que leen y escriben también Inicio,
   Pendientes, Informes, Clientes, Importar y el buscador de arriba:
     /movimientos?desde&hasta&todas=1&tipo&cuenta_id&categoria_id&tercero_id&q&estado&soporte&valor_min&orden&pagina
                  &importacion
   - Sin fechas, sin texto y sin cliente: el mes en curso hasta hoy (y la dirección queda limpia).
   - Con texto, cliente o importación y sin fechas, o con todas=1: todas las fechas.
   - importacion=<id> («Ver movimientos» de Importar, PE-38): solo lo que trajo ese archivo, con una ficha que se
     quita: «Importados de «archivo»» (el nombre, de GET /api/importaciones/{id}; si no se puede, «de un archivo»).
   - tipo: ingreso | gasto | entrega | credito | transferencia (las pestañas); egreso (gastos y entregas, el filtro de
     antes) queda como un chip. estado: vigentes (sin valor) | anulados | todos. soporte: sin | con.
   Datos: GET /api/movimientos (filas, conteos por pestaña, totales del filtro completo, tercero, solo_hoy_y_propios).
   El cajero sin «Movimientos de otros días» no tiene esta pantalla (F15, R2-11: comun.pagina lo lleva a la caja). Si
   la casilla se apaga con la pantalla abierta, la lista llega con solo_hoy_y_propios y la pantalla va a la caja como
   al recargar (_sinLaCasilla); con un cuadro abierto, cuando se cierre.
   Exportar: /api/movimientos/exportar?<filtros> (Excel) e /imprimir/movimientos?<filtros> (documento F12).
   Nuevo movimiento (MV4): gasto, ingreso (también a crédito) o traslado en cualquier fecha abierta, con el recibo
   (CJ21: guardarRecibos de modales.js) y token_envio (un reintento no duplica); la guía repetida (409: guiaRepetida)
   se confirma con confirmarGuiaRepetida y se envía con permitir_duplicado.
   Teclado: Ctrl+G nuevo movimiento · F3 buscar en la lista · ↑ ↓ Inicio Fin RePág AvPág en la tabla · Enter abre el
   movimiento · Ctrl+P imprime el listado. La pistola (con el cursor fuera de un campo) busca esa guía en todas las
   fechas.
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  const POR_PAGINA = 50;
  const TIPOS = ['ingreso', 'gasto', 'entrega', 'credito', 'transferencia', 'egreso'];
  const NOMBRE_TIPO = {
    ingreso: 'Ingresos', gasto: 'Gastos', entrega: 'Entregas', credito: 'Créditos', transferencia: 'Traslados',
    egreso: 'Gastos y entregas',
  };
  const RANGOS = [['hoy', 'Hoy'], ['ayer', 'Ayer'], ['semana', 'Últimos 7 días'], ['mes', 'Este mes'],
    ['anterior', 'Mes anterior'], ['anio', 'Este año'], ['todo', 'Todas las fechas']];
  const ORDENES = ['reciente', 'antiguo', 'mayor', 'menor'];
  const MESES = ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre',
    'noviembre', 'diciembre'];
  // A donde lleva el servidor a quien abre /movimientos sin «Movimientos de otros días» (comun.ir_sin_permiso)
  const SIN_LA_CASILLA = '/caja?sin-permiso=movimientos';

  /* [desde, hasta] de un rango rápido, contado desde `hoy` ('AAAA-MM-DD') */
  function rangoDe(clave, hoy) {
    const d = _fecha(hoy);
    if (!d) return ['', ''];
    switch (clave) {
      case 'hoy': return [hoy, hoy];
      case 'ayer': { const a = sumarDias(hoy, -1); return [a, a]; }
      case 'semana': return [sumarDias(hoy, -6), hoy];
      case 'mes': return [hoy.slice(0, 8) + '01', hoy];
      case 'anterior':
        return [_isoDe(new Date(d.getFullYear(), d.getMonth() - 1, 1, 12)), _isoDe(new Date(d.getFullYear(), d.getMonth(), 0, 12))];
      case 'anio': return [hoy.slice(0, 4) + '-01-01', hoy];
      default: return ['', ''];
    }
  }

  function finDeMes(iso) {
    const d = _fecha(iso);
    return d ? _isoDe(new Date(d.getFullYear(), d.getMonth() + 1, 0, 12)) : '';
  }

  /* Un formulario nuevo del diálogo «Nuevo movimiento» */
  function formularioNuevo(tipo, fecha, cuenta) {
    return {
      tipo, fecha, valor: null, cuenta_id: cuenta || '', cuenta_destino_id: '', categoria_id: '', es_credito: false,
      guia: '', tercero_nombre: '', comprobante: '', descripcion: '', recibo: null,
    };
  }

  Alpine.data('movimientos', () => ({
    hoy: '',
    // filtros (los de la dirección)
    desde: '', hasta: '', tipo: '', cuenta_id: '', categoria_id: '', tercero_id: 0, q: '', estado: '', soporte: '',
    valor_min: 0, orden: 'reciente', pagina: 1, importacion: 0,
    texto: '', valorMinimo: null, importacionArchivo: '',
    // datos
    datos: null, carga: estadoCarga(), errorFechas: '', cuentas: [], categorias: [],
    verPeriodo: false, verMas: false, nuevoId: null, _rango: '', _sinCasilla: false,
    _relojTexto: null, _relojValor: null, _relojNuevo: null, _programado: false, _saltarPagina: false,
    // diálogo «Nuevo movimiento»
    n: formularioNuevo('egreso', '', ''), nAbierto: false, nEnviando: false, nError: { campo: '', texto: '' },
    nToken: '', nBase: '', nSugerida: null, nTerceros: [], _relojTerceros: null, _relojCategoria: null,

    init() {
      let cat = {};
      try { cat = JSON.parse(document.getElementById('mv-catalogos').textContent || '{}'); } catch (e) { cat = {}; }
      this.cuentas = cat.cuentas || [];
      this.categorias = cat.categorias || [];
      this.hoy = this.$el.dataset.dia || hoyISO();
      this._leerUrl();
      this._nombrarImportacion();

      for (const k of ['desde', 'hasta', 'tipo', 'cuenta_id', 'categoria_id', 'tercero_id', 'q', 'estado', 'soporte',
        'valor_min', 'orden', 'importacion']) {
        this.$watch(k, () => { this.pagina = 1; this._programar(); });
      }
      this.$watch('importacion', () => this._nombrarImportacion());
      this.$watch('pagina', () => { if (this._saltarPagina) { this._saltarPagina = false; return; } this._programar(); });
      this.$watch('tipo', t => this._ajustarCategoria(t));
      this.$watch('categoria_id', c => this._ajustarTipo(c));
      this.$watch('texto', v => {
        clearTimeout(this._relojTexto);
        this._relojTexto = setTimeout(() => { this.q = String(v || '').trim().slice(0, 100); }, 350);
      });
      this.$watch('valorMinimo', v => {
        clearTimeout(this._relojValor);
        this._relojValor = setTimeout(() => { this.valor_min = Math.max(0, Number(v) || 0); }, 450);
      });

      cambioDeDia(hoy => this._nuevoDia(hoy));
      LectorCodigo.escuchar(codigo => this.buscarGuia(codigo));
      Atajos.registrar({ tecla: 'F3', descripcion: 'Buscar en la lista', accion: () => this.enfocarBusqueda() });
      Atajos.registrar({ tecla: 'Ctrl+P', descripcion: 'Imprimir el listado', accion: () => this.imprimir() });
      alRecuperarFoco(() => this.cargar({ quieto: true }), 120);
      this.cargar();
    },

    /* ---------------------------------------------------------------- dirección (G15) */
    _leerUrl() {
      const u = urlEstado.leer({
        desde: '', hasta: '', todas: false, tipo: '', cuenta_id: '', categoria_id: '', tercero_id: 0, q: '',
        estado: '', soporte: '', valor_min: 0, orden: 'reciente', pagina: 1, importacion: 0,
      });
      const desde = fechaRazonable(u.desde) ? u.desde : '';
      const hasta = fechaRazonable(u.hasta) ? u.hasta : '';
      this.q = String(u.q || '').trim().slice(0, 100);
      this.texto = this.q;
      this.tercero_id = Math.max(0, Math.round(u.tercero_id) || 0);
      this.importacion = Math.max(0, Math.round(u.importacion) || 0);
      if (u.todas) [this.desde, this.hasta] = ['', ''];
      else if (desde || hasta) [this.desde, this.hasta] = [desde, hasta];
      else if (this.q || this.tercero_id || this.importacion) [this.desde, this.hasta] = ['', ''];
      else [this.desde, this.hasta] = rangoDe('mes', this.hoy);
      this.tipo = TIPOS.includes(u.tipo) ? u.tipo : '';
      this.cuenta_id = /^\d+$/.test(u.cuenta_id) ? u.cuenta_id : '';
      this.categoria_id = /^\d+$/.test(u.categoria_id) ? u.categoria_id : '';
      this.estado = ['anulados', 'todos'].includes(u.estado) ? u.estado : '';
      this.soporte = ['sin', 'con'].includes(u.soporte) ? u.soporte : '';
      this.valor_min = Math.max(0, Math.round(u.valor_min) || 0);
      this.valorMinimo = this.valor_min || null;
      this.orden = ORDENES.includes(u.orden) ? u.orden : 'reciente';
      this.pagina = Math.max(1, Math.round(u.pagina) || 1);
    },
    _escribirUrl() {
      // El mes en curso sin texto ni cliente es lo de siempre: la dirección no lo repite (al volver otro mes, sigue
      // siendo «este mes»). Cualquier otro periodo queda escrito; sin fechas, todas=1.
      const [d, h] = rangoDe('mes', this.hoy);
      const comun = !this.q && !this.tercero_id && !this.importacion && this.desde === d && this.hasta === h;
      urlEstado.escribir({
        desde: comun ? '' : this.desde, hasta: comun ? '' : this.hasta, todas: !this.desde && !this.hasta,
        tipo: this.tipo, cuenta_id: this.cuenta_id, categoria_id: this.categoria_id, tercero_id: this.tercero_id,
        q: this.q, estado: this.estado, soporte: this.soporte, valor_min: this.valor_min, orden: this.orden,
        pagina: this.pagina, importacion: this.importacion,
      }, { tercero_id: 0, valor_min: 0, orden: 'reciente', pagina: 1, importacion: 0 });
    },
    _filtros() {
      return {
        desde: this.desde, hasta: this.hasta, tipo: this.tipo, cuenta_id: this.cuenta_id,
        categoria_id: this.categoria_id, tercero_id: this.tercero_id, q: this.q, estado: this.estado,
        soporte: this.soporte, valor_min: this.valor_min, importacion: this.importacion,
      };
    },
    /* El nombre del archivo para la ficha «Importados de «…»» (GET /api/importaciones/{id}, solo de la
       administración): mientras llega, o si no se puede, la ficha dice «Importados de un archivo» */
    async _nombrarImportacion() {
      const id = this.importacion;
      this.importacionArchivo = '';
      if (!id) return;
      try {
        const r = await api('/api/importaciones/' + id, { unico: 'mv-importacion', sesion: false });
        if (this.importacion === id) this.importacionArchivo = String((r && r.archivo) || '').slice(0, 120);
      } catch (e) { /* la ficha sigue «Importados de un archivo» */ }
    },
    _consulta(extra = {}) {
      const p = new URLSearchParams();
      for (const [k, v] of Object.entries({ ...this._filtros(), ...extra })) {
        if (v !== '' && v !== null && v !== undefined && v !== 0 && v !== false) p.set(k, v);
      }
      return p.toString();
    },

    /* ---------------------------------------------------------------- cargar */
    _programar() {
      if (this._programado) return;
      this._programado = true;
      setTimeout(() => { this._programado = false; this.cargar(); }, 0);
    },
    async cargar({ quieto = false } = {}) {
      if (this.desde && this.hasta && this.desde > this.hasta) {
        this.errorFechas = 'La fecha «Del» es posterior a la fecha «al». Cámbiela para ver los movimientos.';
        return;
      }
      this.errorFechas = '';
      this._escribirUrl();
      const url = '/api/movimientos?' + this._consulta({ orden: this.orden, pagina: this.pagina, por_pagina: POR_PAGINA });
      if (quieto && this.datos) {
        // Al volver a la ventana o después de guardar: sin giro ni falla en pantalla (lo dirá la próxima carga)
        try { this._poner(await api(url, { unico: 'movimientos', sesion: false })); } catch (e) { /* sigue lo que había */ }
        return;
      }
      const r = await this.carga.correr(() => api(url, { unico: 'movimientos' }), { vacio: x => !x.filas.length });
      if (r) this._poner(r);
    },
    _poner(r) {
      if (!r) return;
      if (r.solo_hoy_y_propios) { this._sinLaCasilla(); return; }
      this._sinCasilla = false;
      this.datos = r;
      if (r.pagina !== this.pagina) { this._saltarPagina = true; this.pagina = r.pagina; this._escribirUrl(); }
    },
    /* F15 (R2-11): la lista recortada (solo lo de hoy y lo suyo) es la red de seguridad del servidor, no una vista de
       esta pantalla. Llega si a este cajero le apagaron «Movimientos de otros días» con la pantalla abierta: se hace lo
       mismo que al recargar, ir a la caja, que dice por qué (replace: Atrás no vuelve aquí). Con un cuadro abierto
       espera a que se cierre, para no perder lo que se está escribiendo (alCerrarNuevo o la próxima carga). */
    _sinLaCasilla() {
      this._sinCasilla = true;
      if (Dialogos.abierto()) return;
      location.replace(SIN_LA_CASILLA);
    },
    reintentar() { return this.cargar(); },
    filas() { return (this.datos && this.datos.filas) || []; },
    primeraCarga() { return !this.datos; },

    /* ---------------------------------------------------------------- pestañas */
    conteo(clave) {
      const c = this.datos && this.datos.conteos;
      if (!c) return '';
      return numero(c[clave || 'todos'] || 0);
    },
    elegirTipo(t) { this.tipo = t; },
    pestanaElegida(clave) { return this.tipo === clave ? 'true' : 'false'; },
    /* La pestaña que recibe el foco con Tab (con el filtro viejo «Gastos y entregas», la de Todos) */
    focoPestana(clave) { return (this.tipo === 'egreso' ? '' : this.tipo) === clave ? 0 : -1; },
    pestanaActual() { return 'mv-pestana-' + ((this.tipo === 'egreso' ? '' : this.tipo) || 'todos'); },
    /* ¿La categoría c sirve para la pestaña t? */
    _encaja(c, t) {
      if (t === 'transferencia') return false;
      if (['ingreso', 'credito'].includes(t)) return c.tipo === 'ingreso';
      if (['gasto', 'entrega', 'egreso'].includes(t)) return c.tipo === 'egreso';
      return true;
    },
    _categoria(id) { return this.categorias.find(x => String(x.id) === String(id)); },
    /* La categoría elegida tiene que ser del tipo de la pestaña (si no, quedaría una lista vacía sin razón) */
    _ajustarCategoria(t) {
      const c = this.categoria_id && this._categoria(this.categoria_id);
      if (c && !this._encaja(c, t)) this.categoria_id = '';
    },
    /* …y al revés: una categoría de la otra clase pasa a la pestaña Todos */
    _ajustarTipo(id) {
      const c = id && this._categoria(id);
      if (c && this.tipo && !this._encaja(c, this.tipo)) this.tipo = '';
    },
    elegirCategoria(valor) { this.categoria_id = /^\d+$/.test(valor) ? valor : ''; },
    categoriaElegida(id) { return String(this.categoria_id) === String(id); },
    verGrupoCategorias(grupo) {
      if (this.tipo === 'transferencia') return false;
      if (grupo === 'ingreso') return !['gasto', 'entrega', 'egreso'].includes(this.tipo);
      return !['ingreso', 'credito'].includes(this.tipo);
    },
    teclaPestanas(e) {
      const lista = ['', 'ingreso', 'gasto', 'entrega', 'credito', 'transferencia'];
      let i = lista.indexOf(this.tipo);
      if (e.key === 'ArrowRight') i = (i + 1) % lista.length;
      else if (e.key === 'ArrowLeft') i = (i - 1 + lista.length) % lista.length;
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = lista.length - 1;
      else return;
      e.preventDefault();
      this.tipo = lista[i];
      this.$nextTick(() => { const b = document.getElementById('mv-pestana-' + (lista[i] || 'todos')); if (b) b.focus(); });
    },

    /* ---------------------------------------------------------------- periodo */
    rangoActual() { return this._claveRango(this.hoy); },
    /* El rango rápido que son las fechas de ahora, contado desde `hoy`. Dos pueden coincidir (el 7 del mes, «Este mes»
       y «Últimos 7 días»; el 1.º, «Hoy» y «Este mes»): primero el que se eligió, luego el mes (lo de siempre) y luego
       los demás en orden. */
    _claveRango(hoy) {
      if (!this.desde && !this.hasta) return 'todo';
      for (const clave of [this._rango, 'mes', ...RANGOS.map(r => r[0])]) {
        if (!clave || clave === 'todo') continue;
        const [d, h] = rangoDe(clave, hoy);
        if (d === this.desde && h === this.hasta) return clave;
      }
      return '';
    },
    rangos() { return RANGOS; },
    rangoElegido(clave) { return this.rangoActual() === clave ? 'true' : 'false'; },
    ponerRango(clave) {
      this._rango = clave;
      [this.desde, this.hasta] = rangoDe(clave, this.hoy);
      this.cerrarPeriodo(true);
    },
    textoPeriodo() {
      const r = this.rangoActual();
      if (r) return RANGOS.find(x => x[0] === r)[1];
      const d = this.desde, h = this.hasta;
      if (d && h) {
        if (d === h) return fechaCorta(d);
        const fd = _fecha(d);
        if (d.slice(8) === '01' && h === finDeMes(d)) return `${MESES[fd.getMonth()][0].toUpperCase()}${MESES[fd.getMonth()].slice(1)} de ${fd.getFullYear()}`;
        return `${fechaBreve(d)} a ${fechaBreve(h)}`;
      }
      return d ? `Desde el ${fechaCorta(d)}` : `Hasta el ${fechaCorta(h)}`;
    },
    /* «del 1 al 7 de diciembre», para frases como «No hay movimientos …» */
    frasePeriodo() {
      const d = this.desde, h = this.hasta;
      if (!d && !h) return 'en ninguna fecha';
      if (d && h && d === h) {
        if (d === this.hoy) return 'hoy';
        return d === sumarDias(this.hoy, -1) ? 'ayer' : 'el ' + fechaCorta(d);
      }
      if (d && h) return `entre el ${fechaCorta(d)} y el ${fechaCorta(h)}`;
      return d ? `desde el ${fechaCorta(d)}` : `hasta el ${fechaCorta(h)}`;
    },
    /* Los dos cuadros que se abren desde la barra de filtros (el periodo y «Más filtros»): el foco entra al abrir y
       vuelve al botón al cerrar con Escape o al elegir */
    alternarPeriodo() {
      this.verMas = false;
      this.verPeriodo = !this.verPeriodo;
      if (this.verPeriodo) this._enfocarEn('mv-periodo-panel');
    },
    cerrarPeriodo(volver) {
      if (!this.verPeriodo) return;
      this.verPeriodo = false;
      if (volver) this.$nextTick(() => { if (this.$refs.periodo) this.$refs.periodo.focus(); });
    },
    _enfocarEn(id) {
      // El cuadro aparece en el cuadro de pantalla siguiente (x-show): enfocarAlVerse espera a que se vea
      enfocarAlVerse(() => {
        const panel = document.getElementById(id);
        return panel && (panel.querySelector('[aria-pressed="true"], input:checked') || panel.querySelector('button, input, select'));
      });
    },
    /* Flechas, Inicio y Fin entre las opciones del cuadro del periodo */
    teclaRangos(e) {
      const opciones = [...e.currentTarget.querySelectorAll('.mv-rango')];
      let i = opciones.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') i = (i + 1) % opciones.length;
      else if (e.key === 'ArrowUp') i = (i - 1 + opciones.length) % opciones.length;
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = opciones.length - 1;
      else return;
      e.preventDefault();
      opciones[i].focus();
    },
    _nuevoDia(hoy) {
      const r = this._claveRango(this.hoy);
      this.hoy = hoy;
      if (r && r !== 'todo') [this.desde, this.hasta] = rangoDe(r, hoy);
    },

    /* ---------------------------------------------------------------- texto, pistola, chips */
    enfocarBusqueda() {
      const el = this.$refs.buscar;
      if (el) { el.focus(); el.select(); }
    },
    borrarTexto() {
      clearTimeout(this._relojTexto);
      this.texto = '';
      this.q = '';
      this.enfocarBusqueda();
    },
    alEscapeTexto(e) {
      if (!this.texto) return;
      e.preventDefault();
      e.stopPropagation();
      this.borrarTexto();
    },
    alEnterTexto() {
      clearTimeout(this._relojTexto);
      const t = String(this.texto || '').trim().slice(0, 100);
      if (t === this.q) this.cargar(); else this.q = t;
    },
    /* La pistola leyó una guía (con el cursor fuera de un campo): sus movimientos en todas las fechas */
    buscarGuia(codigo) {
      clearTimeout(this._relojTexto);
      Sonido.ok();
      this.texto = codigo;
      this.q = codigo;
      this.desde = '';
      this.hasta = '';
    },
    buscarEnTodo() { this.desde = ''; this.hasta = ''; },
    puedeBuscarEnTodo() { return !!this.q && !!(this.desde || this.hasta); },
    nombreTercero() {
      const t = this.datos && this.datos.tercero;
      if (t && Number(t.id) === Number(this.tercero_id)) return t.nombre;
      return 'N.º ' + this.tercero_id;
    },
    rotuloTercero() {
      const t = this.datos && this.datos.tercero;
      const tipo = t && Number(t.id) === Number(this.tercero_id) ? t.tipo : 'cliente';
      if (tipo === 'proveedor') return 'Proveedor';
      if (tipo === 'empleado') return 'Empleado';
      return tipo === 'cliente' ? 'Cliente' : 'Tercero';
    },
    esCliente() {
      const t = this.datos && this.datos.tercero;
      return !!t && t.tipo === 'cliente';
    },
    chips() {
      const lista = [];
      if (this.importacion) {
        lista.push({ clave: 'importacion', texto: this.importacionArchivo
          ? `Importados de «${this.importacionArchivo}»` : 'Importados de un archivo' });
      }
      if (this.tipo === 'egreso') lista.push({ clave: 'egreso', texto: 'Gastos y entregas' });
      if (this.soporte === 'sin') lista.push({ clave: 'soporte', texto: 'Sin soporte' });
      if (this.soporte === 'con') lista.push({ clave: 'soporte', texto: 'Con soporte' });
      if (this.valor_min) lista.push({ clave: 'valor', texto: 'Desde ' + pesos(this.valor_min) });
      return lista;
    },
    quitarChip(clave) {
      if (clave === 'egreso') this.tipo = '';
      else if (clave === 'soporte') this.soporte = '';
      else if (clave === 'valor') { this.valorMinimo = null; this.valor_min = 0; }
      else if (clave === 'tercero') this.tercero_id = 0;
      else if (clave === 'importacion') this.importacion = 0;
    },
    hayChips() { return !!this.tercero_id || this.chips().length > 0 || this.verBuscarEnTodo(); },
    hayFiltros() {
      const [d, h] = rangoDe('mes', this.hoy);
      return !!(this.tipo || this.cuenta_id || this.categoria_id || this.tercero_id || this.q || this.estado
        || this.soporte || this.valor_min || this.importacion || this.desde !== d || this.hasta !== h);
    },
    quitarFiltros() {
      clearTimeout(this._relojTexto);
      Object.assign(this, {
        tipo: '', cuenta_id: '', categoria_id: '', tercero_id: 0, q: '', texto: '', estado: '', soporte: '',
        valor_min: 0, valorMinimo: null, _rango: '', importacion: 0,
      });
      [this.desde, this.hasta] = rangoDe('mes', this.hoy);
    },
    cuantosMas() { return (this.soporte ? 1 : 0) + (this.valor_min ? 1 : 0); },
    alternarMas() {
      this.verPeriodo = false;
      this.verMas = !this.verMas;
      if (this.verMas) this._enfocarEn('mv-mas-panel');
    },
    cerrarMas(volver) {
      if (!this.verMas) return;
      this.verMas = false;
      if (volver) this.$nextTick(() => { if (this.$refs.mas) this.$refs.mas.focus(); });
    },

    /* ---------------------------------------------------------------- orden */
    ordenarPor(columna) {
      if (columna === 'fecha') this.orden = this.orden === 'reciente' ? 'antiguo' : 'reciente';
      else this.orden = this.orden === 'mayor' ? 'menor' : 'mayor';
    },
    ordenDe(columna) {
      if (columna === 'fecha') return this.orden === 'reciente' ? 'descending' : this.orden === 'antiguo' ? 'ascending' : 'none';
      return this.orden === 'mayor' ? 'descending' : this.orden === 'menor' ? 'ascending' : 'none';
    },
    iconoOrden(columna) { return this.ordenDe(columna) === 'ascending' ? 'arriba' : 'abajo'; },

    /* ---------------------------------------------------------------- renglones */
    _esEntrega(m) { return m.tipo === 'egreso' && (m.categoria_clave === 'propietaria' || m.origen === 'cierre'); },
    etiqueta(m) { return this._esEntrega(m) ? 'Entrega' : etiquetaTipo(m); },
    /* Venta e ingreso en verde, crédito por cobrar en ámbar, pago de crédito en turquesa, entrega en tinta y gasto y
       traslado en gris (claseTipo de app.js, más la entrega) */
    claseEtiqueta(m) { return this._esEntrega(m) ? 'estado mv-entrega' : claseTipo(m); },
    detalle(m) {
      if (m.tipo === 'transferencia') return m.descripcion || 'Traslado entre cuentas';
      if (m.descripcion) return m.descripcion;
      const envio = [m.destino, m.destinatario].filter(Boolean).join(' · ');
      if (envio) return envio;
      return m.guia ? '' : (m.categoria || '');
    },
    /* Lo que no cabe en el renglón, al pasar el cursor */
    tituloFila(m) {
      return [
        m.guia ? 'Guía ' + m.guia : '', this.detalle(m), m.tercero || '', m.comprobante ? 'Comprobante ' + m.comprobante : '',
        m.orden ? 'Orden ' + m.orden : '', m.importacion_id ? 'Importado de Excel' : '',
        m.anulado ? 'Anulado' + (m.motivo_anulacion ? ': ' + m.motivo_anulacion : '') : '',
      ].filter(Boolean).join(' · ');
    },
    cuentaDe(m) {
      if (m.tipo === 'transferencia') return [m.cuenta, m.cuenta_destino].filter(Boolean).join(' a ');
      if (m.es_credito) return m.cobrado_en ? 'Pagado el ' + fechaBreve(m.cobrado_en) : 'Por cobrar';
      return m.cuenta || '';
    },
    /* Lo que la columna no alcanza a mostrar, al pasar el cursor */
    tituloCuenta(m) {
      if (m.es_credito && m.cobrado_en) return 'Crédito pagado el ' + fechaCorta(m.cobrado_en);
      if (m.es_credito) return 'Venta a crédito: queda por cobrar';
      return this.cuentaDe(m);
    },
    numeroGuia(m) { return m.guia || ''; },
    valorDe(m) { return m.tipo === 'egreso' ? -m.valor : m.valor; },
    textoSoportes(m) { return m.n_adjuntos ? plural(m.n_adjuntos, 'soporte', 'soportes') : 'Agregar un soporte'; },
    /* El segundo clic de un doble clic (event.detail 2): en «Guardar cambios» o «Sí, anular» el primero cierra el
       cuadro y el segundo caía en la fila de abajo, que abría otro movimiento. Desde la tabla no abre nada. */
    segundoClic(e) { return !!e && e.detail > 1; },
    abrirFila(e, m) {
      if (this.segundoClic(e) || e.target.closest('a, button, input, select, label')) return;
      this.editar(m);
    },
    editar(m) { editarMovimiento(m); },
    soportes(m) {
      abrirSoportes({ movimiento_id: m.id, titulo: 'Soportes del movimiento N.º ' + m.id });
    },
    /* Teclado en la tabla: flechas, Inicio, Fin, RePág, AvPág; Enter abre el movimiento */
    teclaTabla(e) {
      const filas = [...this.$refs.cuerpo.querySelectorAll('tr[data-id]')];
      if (!filas.length) return;
      const actual = e.target.closest('tr[data-id]');
      let i = actual ? filas.indexOf(actual) : -1;
      if (e.key === 'Enter' && actual) {
        e.preventDefault();
        const m = this.filas().find(x => String(x.id) === actual.dataset.id);
        if (m) this.editar(m);
        return;
      }
      const salto = Math.max(1, Math.floor(this.$refs.tabla.clientHeight / 36) - 1);
      if (e.key === 'ArrowDown') i = Math.min(filas.length - 1, i + 1);
      else if (e.key === 'ArrowUp') i = Math.max(0, i - 1);
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = filas.length - 1;
      else if (e.key === 'PageDown') i = Math.min(filas.length - 1, Math.max(0, i) + salto);
      else if (e.key === 'PageUp') i = Math.max(0, i - salto);
      else return;
      if (e.target.matches('input, select, textarea')) return;
      e.preventDefault();
      filas[i].focus();
      filas[i].scrollIntoView({ block: 'nearest' });
    },

    /* ---------------------------------------------------------------- pie: totales y páginas */
    cifrasPie() {
      const t = (this.datos && this.datos.totales) || {};
      const c = (this.datos && this.datos.conteos) || {};
      const cifra = (clave, rotulo, valor) => ({ clave, rotulo, valor: valor || 0, n: c[clave] || 0 });
      if (this.tipo === 'egreso') return [cifra('gasto', 'Gastos', t.gastos), cifra('entrega', 'Entregas', t.entregas)];
      if (this.tipo) {
        const valor = { ingreso: t.ingresos, gasto: t.gastos, entrega: t.entregas, credito: t.creditos, transferencia: t.transferencias }[this.tipo];
        return [cifra(this.tipo, NOMBRE_TIPO[this.tipo], valor)];
      }
      const lista = [cifra('ingreso', 'Ingresos', t.ingresos), cifra('gasto', 'Gastos', t.gastos),
        cifra('entrega', 'Entregas', t.entregas), cifra('credito', 'Créditos', t.creditos)];
      if (t.transferencias) lista.push(cifra('transferencia', 'Traslados', t.transferencias));
      return lista;
    },
    notaCifra(x) { return plural(x.n, 'movimiento', 'movimientos'); },
    notaAnulados() {
      const t = this.datos && this.datos.totales;
      if (!t || !t.anulados || this.estado === '') return '';
      return plural(t.anulados, 'anulado', 'anulados') + (this.estado === 'anulados' ? ': no suman' : ' (tachados): no suman');
    },
    textoRango() {
      const d = this.datos;
      if (!d || !d.n) return '';
      const desde = (d.pagina - 1) * d.por_pagina + 1;
      const hasta = Math.min(d.pagina * d.por_pagina, d.n);
      return `${numero(desde)}–${numero(hasta)} de ${plural(d.n, 'movimiento', 'movimientos')}`;
    },
    paginas() {
      const total = (this.datos && this.datos.paginas) || 1;
      const actual = (this.datos && this.datos.pagina) || 1;
      const lista = [];
      let previa = 0;
      for (let p = 1; p <= total; p++) {
        if (p === 1 || p === total || (p >= actual - 1 && p <= actual + 1)) {
          if (previa && p - previa > 1) lista.push({ clave: 'h' + p, hueco: true });
          lista.push({ clave: 'p' + p, n: p });
          previa = p;
        }
      }
      return lista;
    },
    hayPaginas() { return !!this.datos && this.datos.paginas > 1; },
    irA(p) {
      const total = (this.datos && this.datos.paginas) || 1;
      const n = Math.min(Math.max(1, p), total);
      if (n !== this.pagina) {
        this.pagina = n;
        this.$nextTick(() => { if (this.$refs.tabla) this.$refs.tabla.scrollTop = 0; });
      }
    },

    /* ---------------------------------------------------------------- estados */
    /* ¿Lo único distinto de lo de siempre es el periodo? (entonces la lista vacía es «ese día no hubo nada») */
    soloPeriodo() {
      return this.hayFiltros() && !(this.tipo || this.cuenta_id || this.categoria_id || this.tercero_id || this.q
        || this.estado || this.soporte || this.valor_min || this.importacion);
    },
    tituloVacio() {
      if (this.q) return `Nada con «${this.q}» ${this.desde || this.hasta ? 'en estas fechas' : ''}`.trim();
      if (this.soloPeriodo()) return `No hay movimientos ${this.frasePeriodo()}`;
      if (this.hayFiltros()) return 'No hay movimientos con estos filtros';
      return 'Todavía no hay movimientos este mes';
    },
    textoVacio() {
      if (this.q && (this.desde || this.hasta)) return `Se buscó ${this.frasePeriodo()}. Puede buscar en todas las fechas.`;
      if (this.q) return 'Revise lo que escribió: se busca en la guía, la descripción, el cliente, el destino, el recibo y el valor.';
      if (this.soloPeriodo()) return 'Elija otro periodo arriba o registre un movimiento nuevo.';
      if (this.hayFiltros()) return 'Cambie o quite algún filtro para ver más.';
      return 'Lo que se registre en la caja, en Bancos y Nequi o aquí aparece en esta lista.';
    },
    /* «Buscar en todas las fechas» va en las fichas cuando hay lista; con la lista vacía, en el aviso de abajo */
    verBuscarEnTodo() { return this.puedeBuscarEnTodo() && this.filas().length > 0; },

    /* ---------------------------------------------------------------- exportar */
    exportar() { return descargar('/api/movimientos/exportar?' + this._consulta()); },
    imprimir() { return imprimir('/imprimir/movimientos?' + this._consulta()); },

    /* ---------------------------------------------------------------- guardado en otro diálogo */
    alGuardar(m) {
      if (m && m.id) this.nuevoId = m.id;
      this.cargar({ quieto: true });
    },
    alCambiarSoportes(d) {
      if (!d || !d.movimiento_id) return;
      const m = this.filas().find(x => Number(x.id) === Number(d.movimiento_id));
      if (m) m.n_adjuntos = d.total;
    },

    /* ================================================================ Nuevo movimiento (MV4) */
    cuentasActivas() { return this.cuentas.filter(c => c.activa); },
    categoriasDe(tipo) { return this.categorias.filter(c => c.activa && c.tipo === tipo); },
    _cuentaPorDefecto() {
      const ef = this.cuentas.find(c => c.activa && c.clave === 'efectivo');
      return ef ? String(ef.id) : '';
    },
    /* Sin tipo, el de la pestaña: en Ingresos un ingreso, en Créditos una venta a crédito, en Traslados un traslado,
       en Entregas una entrega (gasto con la categoría de la propietaria); si no, un gasto */
    abrirNuevo(tipo) {
      const t = tipo || { ingreso: 'ingreso', credito: 'ingreso', transferencia: 'transferencia' }[this.tipo] || 'egreso';
      this.n = formularioNuevo(t, this.hoy, this._cuentaPorDefecto());
      if (!tipo && this.tipo === 'credito') this.n.es_credito = true;
      if (!tipo && this.tipo === 'entrega') {
        const p = this.categorias.find(c => c.activa && c.clave === 'propietaria');
        if (p) this.n.categoria_id = String(p.id);
      }
      this.nError = { campo: '', texto: '' };
      this.nSugerida = null;
      this.nTerceros = [];
      this.nToken = tokenEnvio();
      this.nBase = this._firmaNuevo();
      this.nAbierto = true;
    },
    _firmaNuevo() {
      const n = this.n;
      return JSON.stringify([n.tipo, n.valor, n.cuenta_destino_id, n.categoria_id, n.es_credito, n.guia, n.tercero_nombre,
        n.comprobante, n.descripcion, !!n.recibo]);
    },
    nuevoCambios() { return this.nAbierto && !this.nEnviando && this._firmaNuevo() !== this.nBase; },
    focoNuevo() { return document.getElementById('mv-n-valor'); },
    alCerrarNuevo() {
      soltarRecibo(this.n.recibo);
      this.n.recibo = null;
      clearTimeout(this._relojTerceros);
      clearTimeout(this._relojCategoria);
      if (this._sinCasilla) this._sinLaCasilla();          // le apagaron la casilla mientras escribía
    },
    tituloNuevo() {
      return { egreso: 'Registrar un gasto', ingreso: 'Registrar un ingreso', transferencia: 'Registrar un traslado' }[this.n.tipo];
    },
    notaNuevo() {
      if (!this.n.fecha) return '';
      return this.n.fecha === this.hoy ? 'Hoy, ' + fechaLarga(this.n.fecha) : fechaTitulo(this.n.fecha);
    },
    botonNuevo() {
      return { egreso: 'Registrar el gasto', ingreso: this.n.es_credito ? 'Registrar el crédito' : 'Registrar el ingreso',
        transferencia: 'Registrar el traslado' }[this.n.tipo];
    },
    /* FRO-08: al cambiar el tipo se quita lo que ya no aplica */
    cambiarTipoNuevo(tipo) {
      const n = this.n;
      n.tipo = tipo;
      if (tipo !== 'ingreso') { n.es_credito = false; n.guia = ''; }
      if (tipo !== 'transferencia') n.cuenta_destino_id = '';
      if (tipo === 'transferencia') { n.categoria_id = ''; n.tercero_nombre = ''; }
      else if (n.categoria_id && !this.categoriasDe(tipo).some(c => String(c.id) === String(n.categoria_id))) n.categoria_id = '';
      this.nSugerida = null;
      this.nError = { campo: '', texto: '' };
      this._sugerirCategoria();
    },
    etiquetaCuentaNuevo() {
      if (this.n.tipo === 'transferencia') return 'Sale de';
      return this.n.tipo === 'egreso' ? 'Pagado con' : 'Recibido en';
    },
    etiquetaTerceroNuevo() { return this.n.tipo === 'egreso' ? 'Pagado a' : 'Cliente'; },
    ejemploTerceroNuevo() { return this.n.tipo === 'egreso' ? 'Proveedor o persona' : 'Nombre del cliente'; },
    terceroObligatorioNuevo() { return this.n.tipo === 'ingreso' && this.n.es_credito; },
    etiquetaDescripcionNuevo() { return this.n.tipo === 'egreso' ? 'En qué se gastó' : 'Descripción'; },
    ejemploDescripcionNuevo() {
      if (this.n.tipo === 'egreso') return 'Por ejemplo: papelería, almuerzo de los mensajeros';
      return this.n.tipo === 'transferencia' ? 'Por ejemplo: consignación del efectivo' : 'Por ejemplo: envío a Ipiales';
    },
    descripcionOpcionalNuevo() { return this.n.tipo !== 'egreso'; },
    opcionAutomatica() {
      const c = this.nSugerida && this.categorias.find(x => x.id === this.nSugerida);
      return c ? `La pone el programa: ${c.nombre}` : 'La pone el programa';
    },
    alEscribirDescripcion() { this._sugerirCategoria(); },
    _sugerirCategoria() {
      clearTimeout(this._relojCategoria);
      const n = this.n;
      const texto = String(n.descripcion || '').trim();
      if (n.tipo === 'transferencia' || texto.length < 3) { this.nSugerida = null; return; }
      this._relojCategoria = setTimeout(async () => {
        try {
          const q = new URLSearchParams({ texto, tipo: n.tipo, guia: n.guia || '' });
          const r = await api('/api/categorizar?' + q.toString(), { unico: 'mv-categorizar', sesion: false });
          this.nSugerida = (r && r.categoria_id) || null;
        } catch (e) { this.nSugerida = null; }
      }, 300);
    },
    buscarTercerosNuevo() {
      clearTimeout(this._relojTerceros);
      const q = String(this.n.tercero_nombre || '').trim();
      if (q.length < 2) { this.nTerceros = []; return; }
      this._relojTerceros = setTimeout(async () => {
        try {
          const r = await api('/api/terceros/buscar?q=' + encodeURIComponent(q), { unico: 'mv-terceros', sesion: false });
          this.nTerceros = (Array.isArray(r) ? r : []).slice(0, 12);
        } catch (e) { this.nTerceros = []; }
      }, 250);
    },
    alLeerGuia(e) { this.n.guia = e.detail.codigo; },
    /* CJ21: el recibo se elige antes de guardar; se ve su nombre o su miniatura y se sube al registrar */
    elegirRecibo(archivos) {
      const a = archivos && archivos[0];
      if (!a) return;
      const r = reciboDe(a);
      if (!r) return;
      soltarRecibo(this.n.recibo);
      this.n.recibo = r;
    },
    quitarRecibo() {
      soltarRecibo(this.n.recibo);
      this.n.recibo = null;
      enfocarAlVerse(() => this.$refs.reciboBoton);
    },
    /* El recibo también se puede pegar (Ctrl+V de una foto) o soltar sobre el cuadro */
    pegarRecibo(e) {
      const archivos = [...((e.clipboardData && e.clipboardData.files) || [])];
      if (!archivos.length) return;
      e.preventDefault();
      this.elegirRecibo(archivos);
    },
    alSoltarRecibo(e) {
      const archivos = [...((e.dataTransfer && e.dataTransfer.files) || [])];
      if (archivos.length) this.elegirRecibo(archivos);
    },
    vistaRecibo() { return this.n.recibo && this.n.recibo.esImagen ? this.n.recibo.url : null; },
    errorNuevo(campo) { return this.nError.campo === campo ? 'true' : null; },
    _errorNuevo(campo, texto) {
      this.nError = { campo, texto };
      const ids = { fecha: 'mv-n-fecha', valor: 'mv-n-valor', cuenta_id: 'mv-n-cuenta', cuenta_destino_id: 'mv-n-destino',
        descripcion: 'mv-n-descripcion', tercero: 'mv-n-tercero', guia: 'mv-n-guia', categoria_id: 'mv-n-categoria' };
      if (ids[campo]) enfocarAlVerse(ids[campo]);
    },
    _revisarNuevo() {
      const n = this.n;
      const fecha = revisarFecha(n.fecha);
      if (fecha) return ['fecha', fecha];
      if (!(aEntero(n.valor) > 0)) return ['valor', 'Escriba el valor.'];
      if (n.tipo === 'transferencia') {
        if (!n.cuenta_id) return ['cuenta_id', 'Elija la cuenta de donde sale el dinero.'];
        if (!n.cuenta_destino_id) return ['cuenta_destino_id', 'Elija la cuenta a la que entra el dinero.'];
        if (n.cuenta_id === n.cuenta_destino_id) return ['cuenta_destino_id', 'Elija una cuenta distinta de la que sale el dinero.'];
        return null;
      }
      if (!(n.tipo === 'ingreso' && n.es_credito) && !n.cuenta_id) {
        return ['cuenta_id', n.tipo === 'egreso' ? 'Elija con qué se pagó.' : 'Elija en qué cuenta se recibió.'];
      }
      if (n.tipo === 'egreso' && !String(n.descripcion || '').trim()) {
        return ['descripcion', 'Escriba en qué se gastó: por ejemplo, papelería o almuerzo de los mensajeros.'];
      }
      if (this.terceroObligatorioNuevo() && !String(n.tercero_nombre || '').trim()) {
        return ['tercero', 'Para una venta a crédito escriba el nombre del cliente.'];
      }
      return null;
    },
    _cuerpoNuevo(permitir) {
      const n = this.n;
      const credito = n.tipo === 'ingreso' && !!n.es_credito;
      const texto = v => (String(v || '').trim() || null);
      return {
        fecha: n.fecha, tipo: n.tipo, valor: aEntero(n.valor), es_credito: credito,
        cuenta_id: credito ? null : (Number(n.cuenta_id) || null),
        cuenta_destino_id: n.tipo === 'transferencia' ? (Number(n.cuenta_destino_id) || null) : null,
        categoria_id: n.tipo === 'transferencia' ? null : (Number(n.categoria_id) || null),
        guia: n.tipo === 'ingreso' ? texto(n.guia) : null, comprobante: texto(n.comprobante),
        tercero_nombre: n.tipo === 'transferencia' ? null : texto(n.tercero_nombre), descripcion: texto(n.descripcion),
        permitir_duplicado: !!permitir, token_envio: this.nToken,
      };
    },
    async registrar(seguir = false, permitir = false) {
      if (this.nEnviando) return;
      const problema = this._revisarNuevo();
      if (problema) { this._errorNuevo(...problema); return; }
      this.nError = { campo: '', texto: '' };
      this.nEnviando = true;
      let r;
      try {
        r = await api('/api/movimientos', { method: 'POST', body: this._cuerpoNuevo(permitir) });
      } catch (e) {
        this.nEnviando = false;
        const repetida = guiaRepetida(e);
        if (repetida) {
          if (await confirmarGuiaRepetida(repetida, 'Sí, registrarla otra vez')) return this.registrar(seguir, true);
          this._errorNuevo('guia', e.message);
          return;
        }
        if (e.viejo) return;
        if (e.sesion || e.sinConexion || e.status >= 500) { avisarError(e); return; }
        // 423: mes cerrado o caja cerrada; lo decide la fecha (la frase del mes no la nombra)
        this._errorNuevo(e.status === 423 ? 'fecha' : _campoDelMensaje(e.message), e.message);
        return;
      }
      // El recibo, ya con el movimiento creado (su token sale del del movimiento: un reintento no lo repite)
      const recibo = this.n.recibo;
      let sinRecibo = null;
      if (recibo) {
        try { await guardarRecibos(r.id, [recibo], this.nToken); } catch (e) { sinRecibo = e; }
      }
      this.nEnviando = false;
      const tipo = this.n.tipo, fecha = this.n.fecha, cuenta = this.n.cuenta_id, credito = this.n.es_credito;
      soltarRecibo(recibo);
      this.nToken = tokenEnvio();
      if (seguir) {
        // «Registrar y otro»: el mismo tipo, la misma fecha y la misma cuenta (y a crédito si lo era)
        this.n = formularioNuevo(tipo, fecha, cuenta);
        this.n.es_credito = credito;
        this.nBase = this._firmaNuevo();
        this.nSugerida = null;
        enfocarAlVerse('mv-n-valor');
      } else {
        this.n.recibo = null;
        this.nAbierto = false;
      }
      this.nuevoId = r.id;
      await this.cargar({ quieto: true });
      const visible = this.filas().some(x => x.id === r.id);
      const que = { egreso: r.categoria_clave === 'propietaria' ? 'Entrega registrada' : 'Gasto registrado',
        ingreso: r.es_credito ? 'Crédito registrado' : 'Ingreso registrado', transferencia: 'Traslado registrado' }[tipo];
      const partes = [pesos(r.valor), r.categoria || '', fechaCorta(r.fecha)].filter(Boolean);
      // Sin la casilla (_sinLaCasilla) la lista no se puso: no es por los filtros
      if (!visible && !this._sinCasilla) partes.push('no se ve en esta lista por los filtros');
      avisar(que, { detalle: partes.join(' · '), accion: { texto: 'Abrir', icono: 'lapiz', fn: () => editarMovimiento(r) } });
      if (sinRecibo) {
        avisar('El recibo no se guardó', {
          tipo: 'atencion', ms: 0,
          detalle: (sinRecibo.message || '') + ' El movimiento sí quedó registrado.',
          accion: { texto: 'Agregarlo', icono: 'clip', fn: () => abrirSoportes({ movimiento_id: r.id, titulo: 'Soportes del movimiento N.º ' + r.id }) },
        });
      }
    },
  }));
});
