/* =====================================================================================================================
   Cartera (app/templates/cartera.html): lo que deben los clientes, por antigüedad, y el cobro (F04, CA1-CA9).

   Componente «cartera» (Alpine.data). La dirección guarda lo que se ve:
     /cartera?cliente=<id> (0 = créditos sin cliente) &vencidos=1 &q=<texto> &orden=nombre|guias|t0..t3|valor &dir=asc|desc
   Llegar con &guia=<número o código de impresión> (Buscar guía, «Registrar el pago»): lo mismo que pasar la pistola
   por esa guía, sin el sonido; si ya no está pendiente, lo dice y abre al cliente de la dirección. La dirección se
   limpia al abrir: un F5 no vuelve a marcarla.
   Datos: GET /api/cartera (la lista, con la casilla «cartera»), GET /api/cartera/cliente/<id>[?pagos=N] (lo que debe
   uno y sus pagos más recientes, con n_pagos), GET /api/terceros/<id>/ficha (lo que trae el reporte de Certipostal), GET /api/terceros/buscar (el cajero sin la
   casilla busca al cliente), GET /api/cartera/guia/<código> (la pistola).
   Cobrar: «Registrar pago» pide confirmación con la cantidad y el valor (con la nota opcional, que va detrás de las
   guías en la descripción del pago) y POST /api/cartera/cobrar con token_envio (SER-01: un reintento de lo mismo no
   cobra dos veces). Siempre guías completas; «Valor que entrega» marca las más antiguas que alcanza y dice lo que
   sobra. Después del pago, «Imprimir el recibo» (el mismo nombre del botón de cada pago en «Pagos recibidos»). El
   lápiz de cada guía abre el crédito (editarMovimiento) y cada fecha lleva a la caja de ese día (con la casilla
   «movimientos»).
   Estado de cuenta: /imprimir/estado-cuenta/<id>?desde&hasta&pagos=1 (imprimir o ver) y su Excel. Recordatorio:
   GET /api/cartera/cliente/<id>/recordatorio, se copia (el programa no envía nada).
   Teclado: F3 buscar · ↑ ↓ Inicio Fin en la lista, Enter abre · Ctrl+Enter pide confirmar el pago y Enter lo registra · la pistola (con el cursor
   donde esté, LectorCodigo en modo documento) abre al cliente de esa guía y la marca.
   ===================================================================================================================== */
'use strict';

/* Lo que debe una guía pendiente: su saldo (valor menos lo abonado); sin el dato, su valor */
function saldoDe(p) { return p.saldo == null ? p.valor : p.saldo; }

document.addEventListener('alpine:init', () => {
  const ORDENES = ['valor', 'nombre', 'guias', 't0', 't1', 't2', 't3'];
  const sinTildes = s => String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
  const digitos = s => String(s ?? '').replace(/\D/g, '');
  /* Guías que se pintan de una vez en el panel (los créditos sin cliente pueden ser cientos: pintarlos todos congela
     la pantalla y se pierden las lecturas de la pistola). Las demás, con «Mostrar más». */
  const GUIAS_DE_UNA_VEZ = 150;
  /* «Pagos recibidos» llega con los 100 más recientes y el total aparte (n_pagos): el título dice cuántos son y
     «Mostrar más» pide al servidor los que falten, de 200 en 200 (QA1-cifras-04: con 144 decía «Pagos recibidos 100»). */
  const PAGOS_DE_UNA_VEZ = 100;
  const MAS_PAGOS = 200;

  Alpine.data('cartera', () => {
    // La lista filtrada y ordenada se calcula una vez por cambio (la piden la tabla, el total y el conteo); fuera de
    // lo reactivo para no disparar otro pintado al guardarla.
    let cacheFilas = null;
    return {
      hoy: '', plazo: 30, cuentas: [], puedeVer: false, esAdmin: false,
      // la lista
      datos: null, carga: estadoCarga(), texto: '', q: '', soloVencidos: false, orden: 'valor', dir: 'desc',
      _relojTexto: null,
      // el cajero sin la casilla «cartera»
      busq: '', resultados: null, buscando: false, _relojBusq: null,
      // el cliente elegido
      elegido: null, det: null, ficha: null, cargaDet: estadoCarga(), limiteGuias: GUIAS_DE_UNA_VEZ,
      limitePagos: PAGOS_DE_UNA_VEZ, cargandoPagos: false,
      marcas: {}, valorEntrega: null, _relojEntrega: null, _poniendoEntrega: false, recienLeida: null,
      cuentaId: '', fecha: '', token: '', enviando: false, errorPago: '', cpAbierto: false, nota: '', _firmaPago: null,
      editando: '', valorEdicion: '', guardandoDato: false, errorDato: '', trayendo: false,
      // diálogos
      ecAbierto: false, ec: { alcance: 'todo', desde: '', hasta: '', pagos: false, error: '' },
      dpAbierto: false, dp: { hasta: '', vista: null, cargando: false, error: '', enviando: false }, _relojDp: null,

      init() {
        let d = {};
        try { d = JSON.parse(document.getElementById('ca-datos').textContent || '{}'); } catch (e) { d = {}; }
        this.cuentas = d.cuentas || [];
        this.plazo = Number(d.plazo) || 30;
        this.puedeVer = !!d.puede_ver;
        this.esAdmin = !!d.es_admin;
        this.hoy = this.$el.dataset.dia || hoyISO();
        this.fecha = this.hoy;
        this.token = tokenEnvio();
        const efectivo = this.cuentas.find(c => c.clave === 'efectivo') || this.cuentas[0];
        this.cuentaId = efectivo ? String(efectivo.id) : '';

        const u = urlEstado.leer({ cliente: -1, guia: '', vencidos: false, q: '', orden: 'valor', dir: '' });
        this.soloVencidos = !!u.vencidos;
        this.q = String(u.q || '').trim().slice(0, 100);
        this.texto = this.q;
        this.orden = ORDENES.includes(u.orden) ? u.orden : 'valor';
        this.dir = ['asc', 'desc'].includes(u.dir) ? u.dir : this._dirDe(this.orden);

        this.$watch('texto', v => {
          clearTimeout(this._relojTexto);
          this._relojTexto = setTimeout(() => { this.q = String(v || '').trim().slice(0, 100); }, 200);
        });
        for (const k of ['q', 'soloVencidos', 'orden', 'dir']) this.$watch(k, () => this._escribirUrl());
        this.$watch('busq', v => this._buscarClientes(v));
        this.$watch('valorEntrega', () => {
          if (this._poniendoEntrega) return;
          clearTimeout(this._relojEntrega);
          this._relojEntrega = setTimeout(() => this.aplicarEntrega(), 350);
        });
        this.$watch('dp.hasta', () => {
          clearTimeout(this._relojDp);
          this._relojDp = setTimeout(() => this._vistaDp(), 250);
        });

        cambioDeDia(hoy => {
          if (this.fecha === this.hoy) this.fecha = hoy;
          this.hoy = hoy;
          this.refrescar();
        });
        // Modo documento: la lectura llega aunque el cursor esté en un campo (la búsqueda, «Valor que entrega», el
        // teléfono, la fecha): el campo vuelve a lo que tenía y su Enter no corre (no guarda la guía como teléfono ni
        // marca todas las guías con un «valor» de doce cifras).
        LectorCodigo.escuchar(codigo => this.porGuia(codigo), { modo: 'documento' });
        Atajos.registrar({ tecla: 'F3', descripcion: 'Buscar un cliente', accion: () => this.enfocarBusqueda() });
        Atajos.registrar({ tecla: 'Ctrl+Enter', descripcion: 'Registrar el pago de las guías marcadas',
          accion: () => this.registrarPago(), enCampo: true });
        alRecuperarFoco(() => this.refrescar(), 120);

        if (this.puedeVer) this.cargar();
        const guia = String(u.guia || '').trim().slice(0, 60);
        if (guia) this._abrirConGuia(guia, u.cliente);
        else if (u.cliente >= 0) this.elegir(Math.round(u.cliente));
        else this._escribirUrl();
      },

      /* ---------------------------------------------------------------- dirección */
      /* «guia» es de una sola vez (_abrirConGuia): la primera escritura la quita */
      _escribirUrl() {
        urlEstado.escribir({
          cliente: this.elegido === null ? '' : this.elegido, guia: '', vencidos: this.soloVencidos, q: this.q,
          orden: this.orden, dir: this.dir === this._dirDe(this.orden) ? '' : this.dir,
        }, { orden: 'valor' });
      },
      /* Llegar con ?guia= (Buscar guía, «Registrar el pago»): abre al cliente que la debe con esa guía marcada, como la
         pistola pero sin sonido (nadie leyó nada aquí). Si ya no está pendiente (se pagó en otro equipo, se anuló), lo
         dice y abre al cliente de la dirección para ver lo demás que debe. */
      async _abrirConGuia(codigo, cliente) {
        const marcada = await this.porGuia(codigo, { sonido: false });
        if (!marcada && cliente >= 0 && this.elegido === null) await this.elegir(Math.round(cliente));
        this._escribirUrl();
      },

      /* ---------------------------------------------------------------- cargar */
      async cargar({ quieto = false } = {}) {
        if (!this.puedeVer) return;
        if (quieto && this.datos) {
          try { this.datos = await api('/api/cartera', { unico: 'cartera', sesion: false }); } catch (e) { /* sigue lo que había */ }
          return;
        }
        const r = await this.carga.correr(() => api('/api/cartera', { unico: 'cartera' }));
        if (r) this.datos = r;
      },
      refrescar() {
        this.cargar({ quieto: true });
        if (this.elegido !== null && !this.enviando && !this.editando) this.cargarDetalle({ quieto: true });
      },
      alGuardarMovimiento() { this.refrescar(); actualizarPendientes(); },

      /* ---------------------------------------------------------------- cifras de arriba */
      notaConCliente() {
        if (!this.datos) return '';
        return `${plural(this.datos.n_clientes, 'cliente', 'clientes')} · ${plural(this.datos.con_cliente.creditos, 'guía', 'guías')}`;
      },
      notaSinCliente() {
        const s = this.datos && this.datos.sin_cliente;
        return s ? plural(s.pendientes, 'guía', 'guías') : (this.datos ? 'Ninguna' : '');
      },
      notaVencido() { return `Más de ${this.plazo} días`; },
      notaTotal() { return this.datos ? plural(this.datos.n_creditos, 'guía', 'guías') : ''; },
      avisoDepurar() {
        return !!(this.esAdmin && this.datos && !this.datos.depurada && this.datos.sin_cliente);
      },
      haySinCliente() { return !!(this.datos && this.datos.sin_cliente); },

      /* ---------------------------------------------------------------- la lista */
      filas() {
        const datos = this.datos;
        if (!datos) return [];
        const clave = [this.q, this.soloVencidos, this.orden, this.dir].join('|');
        if (cacheFilas && cacheFilas.datos === datos && cacheFilas.clave === clave) return cacheFilas.filas;
        const q = sinTildes(this.q);
        const num = digitos(this.q);
        let l = datos.clientes;
        if (this.soloVencidos) l = l.filter(c => c.vencido > 0);
        if (q) {
          l = l.filter(c => sinTildes(c.nombre).includes(q)
            || (num.length >= 3 && (digitos(c.documento).includes(num) || digitos(c.telefono).includes(num))));
        }
        const k = this.orden;
        const s = this.dir === 'asc' ? 1 : -1;
        const valor = c => (k === 'nombre' ? sinTildes(c.nombre) : k === 'guias' ? c.pendientes
          : k[0] === 't' ? c.tramos[Number(k[1])] : c.valor);
        const r = [...l].sort((a, b) => {
          const x = valor(a), y = valor(b);
          if (x < y) return -s;
          if (x > y) return s;
          return sinTildes(a.nombre) < sinTildes(b.nombre) ? -1 : 1;
        });
        cacheFilas = { datos, clave, filas: r };
        return r;
      },
      _dirDe(orden) { return orden === 'nombre' ? 'asc' : 'desc'; },
      ordenarPor(k) {
        if (this.orden === k) this.dir = this.dir === 'asc' ? 'desc' : 'asc';
        else { this.orden = k; this.dir = this._dirDe(k); }
      },
      ordenDe(k) { return this.orden === k ? (this.dir === 'asc' ? 'ascending' : 'descending') : 'none'; },
      /* Un tramo está vencido si todo él pasa del plazo (con 30 días: 31 a 60, 61 a 90 y más de 90) */
      esTramoVencido(i) { return [0, 31, 61, 91][i] > this.plazo; },
      tituloFila(c) {
        const partes = [c.nombre, plural(c.pendientes, 'guía', 'guías') + ' desde el ' + fechaCorta(c.desde)];
        if (c.vencido) partes.push('vencido ' + pesos(c.vencido));
        return partes.join(' · ');
      },
      sumaLista(campo) { return this.filas().reduce((t, c) => t + (Number(c[campo]) || 0), 0); },
      sumaTramo(i) { return this.filas().reduce((t, c) => t + (Number(c.tramos[i]) || 0), 0); },
      tramoSin(i) { const s = this.datos && this.datos.sin_cliente; return s ? s.tramos[i] : 0; },
      textoTotalLista() { return `Total · ${plural(this.filas().length, 'cliente', 'clientes')}`; },
      textoConteo() {
        if (!this.datos) return '';
        const n = this.filas().length;
        const todos = this.datos.n_clientes;
        return n === todos ? plural(n, 'cliente', 'clientes') : `${numero(n)} de ${plural(todos, 'cliente', 'clientes')}`;
      },
      tituloSinFilas() {
        if (this.q) return `Nadie que deba se llama «${this.q}»`;
        if (this.soloVencidos) return 'Ningún cliente tiene guías vencidas';
        return 'Ningún cliente con nombre debe guías';
      },
      textoSinFilas() {
        if (this.q) return 'Revise cómo está escrito o búsquelo por el documento o el teléfono. Si el cliente no debe nada, no aparece en la cartera.';
        if (this.soloVencidos) return `Nadie debe guías de más de ${this.plazo} días.`;
        return 'Solo quedan los créditos sin cliente, abajo.';
      },
      quitarFiltros() { this.texto = ''; this.q = ''; this.soloVencidos = false; },
      borrarTexto(e) {
        if (this.texto) { e.preventDefault(); e.stopPropagation(); this.texto = ''; this.q = ''; }
      },
      enfocarBusqueda() {
        const b = this.$refs.buscar;
        if (b) { b.focus(); b.select(); }
      },
      primeroDeLaLista() {
        const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector('tr[data-id]');
        if (!fila) return;
        fila.focus();
        if (this.filas().length === 1) this.elegir(Number(fila.dataset.id));
      },
      primeroDeLaBusqueda() {
        const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector('tr[data-id]');
        if (!fila) return;
        fila.focus();
        if ((this.resultados || []).length === 1) this.elegir(Number(fila.dataset.id));
      },
      teclaTabla(e) {
        if (e.key === 'Escape' && this.elegido !== null && !e.defaultPrevented) {
          e.preventDefault();
          this.cerrarDetalle();
          return;
        }
        // Los clientes y, al final, el renglón de los créditos sin cliente (en el pie de la tabla)
        const filas = this.$refs.tabla ? [...this.$refs.tabla.querySelectorAll('tr[data-id]')].filter(f => f.offsetParent !== null) : [];
        if (!filas.length) return;
        let i = filas.indexOf(document.activeElement);
        if (e.key === 'ArrowDown') i = Math.min(filas.length - 1, i + 1);
        else if (e.key === 'ArrowUp') {
          if (i <= 0) { e.preventDefault(); if (this.$refs.buscar) this.$refs.buscar.focus(); return; }
          i -= 1;
        } else if (e.key === 'Home') i = 0;
        else if (e.key === 'End') i = filas.length - 1;
        else if ((e.key === 'Enter' || e.key === ' ') && i >= 0) {
          e.preventDefault();
          this.elegir(Number(filas[i].dataset.id));
          return;
        } else return;
        e.preventDefault();
        filas[i].focus();
        filas[i].scrollIntoView({ block: 'nearest' });
      },

      /* ---------------------------------------------------------------- el cajero: buscar al cliente */
      _buscarClientes(v) {
        clearTimeout(this._relojBusq);
        const q = String(v || '').trim();
        if (q.length < 2) { this.resultados = null; this.buscando = false; return; }
        this._relojBusq = setTimeout(async () => {
          this.buscando = true;
          try {
            const r = await api('/api/terceros/buscar?q=' + encodeURIComponent(q), { unico: 'ca-buscar' });
            this.resultados = Array.isArray(r) ? r : [];
          } catch (e) {
            if (!e.viejo) { this.resultados = []; avisarError(e); }
          } finally { this.buscando = false; }
        }, 250);
      },

      /* ---------------------------------------------------------------- el cliente elegido */
      async elegir(id) {
        id = Number(id);
        if (!Number.isFinite(id) || id < 0) return;
        if (this.elegido !== id) {
          this.elegido = id;
          this.det = null;
          this.ficha = null;
          this.limiteGuias = GUIAS_DE_UNA_VEZ;
          this.limitePagos = PAGOS_DE_UNA_VEZ;
          this.marcas = {};
          this._ponerEntrega(null);
          this.errorPago = '';
          this.nota = '';
          this.editando = '';
          this.errorDato = '';
          this.recienLeida = null;
          this.token = tokenEnvio();
          this._firmaPago = null;
        }
        this._escribirUrl();
        await this.cargarDetalle();
      },
      async cargarDetalle({ quieto = false } = {}) {
        const id = this.elegido;
        if (id === null) return;
        const url = this._urlDetalle(id);
        if (quieto && this.det) {
          try {
            const r = await api(url, { unico: 'ca-detalle', sesion: false });
            if (this.elegido === id) this._ponerDetalle(r);
          } catch (e) { /* sigue lo que había */ }
        } else {
          const r = await this.cargaDet.correr(() => api(url, { unico: 'ca-detalle' }));
          if (r && this.elegido === id) this._ponerDetalle(r);
        }
        if (id > 0 && this.elegido === id) this._cargarFicha(id);
      },
      /* Los pagos que ya se mostraron siguen a la vista al refrescar (después de cobrar, al volver a la ventana…) */
      _urlDetalle(id) {
        return '/api/cartera/cliente/' + id + (this.limitePagos > PAGOS_DE_UNA_VEZ ? '?pagos=' + this.limitePagos : '');
      },
      nPagos() { return this.det ? (this.det.n_pagos ?? this.det.pagos.length) : 0; },
      pagosSinMostrar() { return this.det ? Math.max(0, this.nPagos() - this.det.pagos.length) : 0; },
      textoMasPagos() {
        const r = this.pagosSinMostrar();
        return `Mostrar ${plural(Math.min(MAS_PAGOS, r), 'pago más', 'pagos más')} (faltan ${numero(r)})`;
      },
      async mostrarMasPagos() {
        const id = this.elegido;
        if (id === null || !this.det || this.cargandoPagos) return;
        this.limitePagos = this.det.pagos.length + MAS_PAGOS;
        this.cargandoPagos = true;
        try {
          const r = await api(this._urlDetalle(id), { unico: 'ca-detalle' });
          if (this.elegido === id) this._ponerDetalle(r);
        } catch (e) {
          if (!e.viejo) avisarError(e);
        } finally {
          this.cargandoPagos = false;
        }
      },
      _ponerDetalle(r) {
        this.det = r;
        const vigentes = new Set(r.pendientes.map(p => p.id));
        const marcas = {};
        for (const k of Object.keys(this.marcas)) if (vigentes.has(Number(k))) marcas[k] = true;
        this.marcas = marcas;
      },
      async _cargarFicha(id) {
        try {
          const f = await api('/api/terceros/' + id + '/ficha', { unico: 'ca-ficha', sesion: false });
          if (this.elegido === id) this.ficha = f;
        } catch (e) { /* la ficha solo trae lo del reporte: sin ella, la cartera sigue */ }
      },
      cerrarDetalle() {
        const id = this.elegido;
        this.elegido = null;
        this.det = null;
        this.ficha = null;
        this.marcas = {};
        this.editando = '';
        this._escribirUrl();
        this.$nextTick(() => {
          const fila = this.$refs.tabla && this.$refs.tabla.querySelector(`tr[data-id="${id}"]`);
          if (fila && fila.offsetParent !== null) fila.focus();
          else if (this.$refs.buscar) this.$refs.buscar.focus();
        });
      },
      /* Escape dentro del panel (fuera de un campo y sin diálogo) cierra el cliente */
      escDetalle(e) {
        if (e.defaultPrevented || Dialogos.abierto() || this.editando) return;
        const t = e.target;
        if (t && t.closest && t.closest('input, select, textarea, [role="menu"]')) return;
        e.preventDefault();
        this.cerrarDetalle();
      },
      tercero() { return this.det && this.det.tercero ? this.det.tercero : null; },
      hayMasOpciones() { return !!this.tercero() || (this.esAdmin && this.elegido === 0); },
      nombreElegido() {
        if (this.elegido === 0) return 'Créditos sin cliente';
        const t = this.tercero();
        if (t) return t.nombre;
        const c = this.datos && this.datos.clientes.find(x => x.tercero_id === this.elegido);
        if (c) return c.nombre;
        const b = (this.resultados || []).find(x => x.id === this.elegido);
        return b ? b.nombre : 'Cliente';
      },
      notaElegido() {
        if (!this.det) return '';
        const p = this.det.pendientes;
        if (!p.length) return this.elegido === 0 ? 'No quedan guías pendientes' : 'No debe nada';
        const cuanto = `${pesos(this.det.total_pendiente)} en ${plural(p.length, 'guía', 'guías')}`;
        return this.elegido === 0 ? cuanto : `Debe ${cuanto}`;
      },
      /* Debajo de la guía: la fecha (enlace a la caja de ese día, en la plantilla) y, detrás, el destino y el
         destinatario; si no los hay, la descripción (cuando no es solo el nombre del cliente: el Excel lo escribía
         ahí, a veces de otra forma, y eso sí sirve para reconocerla) */
      restoGuia(g) {
        const partes = [];
        if (g.destino) partes.push(g.destino);
        if (g.destinatario) partes.push(g.destinatario);
        else if (g.descripcion && !g.destino) {
          const t = this.tercero();
          if (!t || sinTildes(t.nombre) !== sinTildes(g.descripcion)) partes.push(g.descripcion);
        }
        return partes.map(p => ' · ' + p).join('');
      },
      /* Debajo de la fecha del pago: la guía que pagó (si fue una) o cuántas, y dónde se recibió */
      textoPago(p) {
        const guias = p.creditos === 1 && p.guia ? 'Guía ' + p.guia : plural(p.creditos, 'guía', 'guías');
        return [guias, p.cuenta || (p.origen === 'importacion' ? 'llegó del Excel' : '')].filter(Boolean).join(' · ');
      },
      textoSaldados() {
        const s = this.det && this.det.saldados;
        if (!s || !s.creditos) return '';
        return `${plural(s.creditos, 'guía se dio', 'guías se dieron')} por pagada${s.creditos === 1 ? '' : 's'} sin recibir dinero (${pesos(s.valor)}), al depurar la cartera.`;
      },

      /* ---------------------------------------------------------------- teléfono y documento en el sitio */
      editar(campo) {
        const t = this.tercero();
        if (!t) return;
        this.editando = campo;
        this.valorEdicion = t[campo] || '';
        this.errorDato = '';
      },
      cancelarDato() { this.editando = ''; this.errorDato = ''; },
      async guardarDato() {
        const t = this.tercero();
        const campo = this.editando;
        if (!t || !campo || this.guardandoDato) return;
        const valor = String(this.valorEdicion || '').trim();
        if (valor === (t[campo] || '')) { this.editando = ''; return; }
        this.guardandoDato = true;
        this.errorDato = '';
        try {
          const r = await api('/api/terceros/' + t.id, { method: 'PATCH', body: { [campo]: valor } });
          this.det.tercero = r;
          this._actualizarEnLista(r);
          this.editando = '';
          avisar(campo === 'telefono' ? 'Teléfono guardado' : 'Documento guardado');
          this._cargarFicha(t.id);
        } catch (e) {
          this.errorDato = e.message || Mensajes.inesperado;
        } finally { this.guardandoDato = false; }
      },
      _actualizarEnLista(t) {
        const c = this.datos && this.datos.clientes.find(x => x.tercero_id === t.id);
        if (c) { c.telefono = t.telefono; c.documento = t.documento; c.nombre = t.nombre; }
      },
      propuestaReporte() {
        const r = this.ficha && this.ficha.del_reporte;
        const t = this.tercero();
        if (!r || !t || this.editando) return '';
        const partes = [];
        if (r.telefono) partes.push(`el teléfono ${r.telefono}`);
        if (r.documento) partes.push(`el documento ${r.documento}`);
        return partes.join(' y ') + '.';
      },
      async traerDelReporte() {
        const t = this.tercero();
        const propuesta = this.ficha && this.ficha.del_reporte;
        if (!t || !propuesta || this.trayendo) return;
        this.trayendo = true;
        try {
          const r = await api(`/api/terceros/${t.id}/completar-desde-reporte`, { method: 'POST' });
          let tercero = r.tercero;
          const distintos = Object.keys(r.distintos || {});
          if (distintos.length) {
            // Lo que ya tenía no se pisa sin preguntar
            const que = distintos.map(k => (k === 'telefono' ? `teléfono ${r.distintos[k]}` : `documento ${r.distintos[k]}`)).join(' y ');
            const ok = await confirmar({
              titulo: `¿Cambiar por el ${que}?`,
              mensaje: `${t.nombre} ya tiene ${distintos.map(k => (k === 'telefono' ? `el teléfono ${t.telefono}` : `el documento ${t.documento}`)).join(' y ')}. El reporte de Certipostal trae otro.`,
              boton: 'Sí, usar el del reporte',
            });
            if (ok) tercero = await api('/api/terceros/' + t.id, { method: 'PATCH', body: r.distintos });
          }
          this.det.tercero = tercero;
          this._actualizarEnLista(tercero);
          const copiados = Object.keys(r.copiados || {});
          if (copiados.length) avisar(copiados.length === 2 ? 'Teléfono y documento traídos del reporte' : (copiados[0] === 'telefono' ? 'Teléfono traído del reporte' : 'Documento traído del reporte'));
          this._cargarFicha(t.id);
        } catch (e) { avisarError(e); } finally { this.trayendo = false; }
      },

      /* ---------------------------------------------------------------- marcar guías */
      guiasVisibles() {
        const p = this.det ? this.det.pendientes : [];
        return p.length > this.limiteGuias ? p.slice(0, this.limiteGuias) : p;
      },
      guiasSinMostrar() { return this.det ? Math.max(0, this.det.pendientes.length - this.limiteGuias) : 0; },
      textoMasGuias() {
        const r = this.guiasSinMostrar();
        return `Mostrar ${plural(Math.min(300, r), 'guía más', 'guías más')} (faltan ${numero(r)})`;
      },
      mostrarMasGuias() { this.limiteGuias += 300; },
      /* Que la guía (por su posición) quede pintada: la pistola o «Valor que entrega» pueden marcar una de más abajo */
      _mostrarHasta(i) { if (i >= this.limiteGuias) this.limiteGuias = i + 20; },
      marcado(id) { return !!this.marcas[id]; },
      idsMarcados() { return this.det ? this.det.pendientes.filter(p => this.marcas[p.id]).map(p => p.id) : []; },
      cuantasMarcadas() { return this.idsMarcados().length; },
      algunaMarcada() { return this.cuantasMarcadas() > 0; },
      todasMarcadas() { return !!this.det && this.det.pendientes.length > 0 && this.cuantasMarcadas() === this.det.pendientes.length; },
      /* Lo que deben las guías marcadas: su saldo (valor menos lo abonado) */
      totalMarcado() { return this.det ? this.det.pendientes.reduce((t, p) => t + (this.marcas[p.id] ? saldoDe(p) : 0), 0) : 0; },
      /* Un valor que entrega menor que lo marcado es un ABONO: se reparte de la guía más antigua a la más reciente */
      valorAbono() {
        const v = Number(this.valorEntrega) || 0;
        return v > 0 && v < this.totalMarcado() ? v : null;
      },
      alternar(id) {
        const m = { ...this.marcas };
        if (m[id]) delete m[id]; else m[id] = true;
        this.marcas = m;
        this.errorPago = '';
      },
      alternarTodas() {
        if (!this.det) return;
        const todas = this.todasMarcadas();
        const m = {};
        if (!todas) for (const p of this.det.pendientes) m[p.id] = true;
        this.marcas = m;
        this._ponerEntrega(null);
        this.errorPago = '';
      },
      _ponerEntrega(v) {
        this._poniendoEntrega = true;
        this.valorEntrega = v;
        this.$nextTick(() => { this._poniendoEntrega = false; });
      },
      /* «Valor que entrega»: marca las guías más antiguas hasta cubrirlo; si no cubre la última, es un abono */
      aplicarEntrega() {
        clearTimeout(this._relojEntrega);
        if (!this.det) return;
        const v = Number(this.valorEntrega) || 0;
        if (!v) return;
        const m = {};
        let suma = 0, n = 0;
        for (const p of this.det.pendientes) {
          if (suma >= v) break;
          suma += saldoDe(p);
          m[p.id] = true;
          n += 1;
        }
        this.marcas = m;
        if (n) this._mostrarHasta(n - 1);
        this.errorPago = '';
      },
      mensajeEntrega() {
        const v = Number(this.valorEntrega) || 0;
        if (!v || !this.det) return 'Marca las guías más antiguas que alcance a pagar.';
        const total = this.totalMarcado();
        const dif = v - total;
        const siguiente = this.det.pendientes.find(p => !this.marcas[p.id]);
        if (!total) return '';
        if (dif === 0) return `Alcanza justo para ${plural(this.cuantasMarcadas(), 'guía', 'guías')}.`;
        if (dif > 0) {
          return siguiente ? `Sobran ${pesos(dif)}: marque también la guía siguiente (${pesos(saldoDe(siguiente))}) o devuelva ese cambio.`
            : `Sobran ${pesos(dif)}: es más de lo que deben las guías marcadas. Devuelva ese cambio.`;
        }
        return `Abono · queda debiendo ${pesos(-dif)}`;
      },
      /* El mensaje dice algo que hay que hacer (devolver cambio): va en tinta, no en gris */
      avisoEntrega() {
        const v = Number(this.valorEntrega) || 0;
        return !!v && v > this.totalMarcado();
      },
      textoMarcadas() {
        const n = this.cuantasMarcadas();
        return n ? plural(n, 'guía marcada', 'guías marcadas') : 'Ninguna guía marcada';
      },

      /* ---------------------------------------------------------------- registrar el pago */
      nombreCuenta() { return (this.cuentas.find(c => String(c.id) === String(this.cuentaId)) || {}).nombre || ''; },
      tituloConfirmarPago() {
        const abono = this.valorAbono();
        if (abono) return `¿Registrar un abono de ${pesos(abono)}? Queda debiendo ${pesos(this.totalMarcado() - abono)}.`;
        return `¿Registrar el pago de ${plural(this.cuantasMarcadas(), 'guía', 'guías')} por ${pesos(this.totalMarcado())}?`;
      },
      /* Lo que falta para pagar (marcar guías, la cuenta, la fecha), o '' */
      _faltaParaPagar() {
        if (!this.idsMarcados().length) return 'Marque las guías que le pagan (o escriba el valor que entrega).';
        if (!this.cuentaId) return 'Elija dónde se recibió el dinero.';
        return revisarFecha(this.fecha, 'fecha del pago') || '';
      },
      /* «Anular» de cada pago: si no se puede, el servidor dice por qué (motivo_anular) y el botón sale apagado con esa
         frase (la misma del rechazo, como en el editor de movimientos) */
      textoAnular(p) {
        const cuando = 'el pago del ' + fechaCorta(p.fecha);
        return p.motivo_anular ? `No se puede anular ${cuando}. ${p.motivo_anular}` : 'Anular ' + cuando;
      },
      /* Anular un pago (completo o abono): sus guías vuelven a deber lo que ese pago les dio */
      async anularPago(p) {
        if (this.enviando || !p || p.motivo_anular) return;
        // El dinero sale de la cuenta donde entró: «la caja» si fue en efectivo; si no, su nombre (Nequi 1, el banco…)
        const deDonde = p.cuenta && p.cuenta_tipo && p.cuenta_tipo !== 'efectivo' ? p.cuenta : 'la caja';
        const si = await confirmar({
          titulo: `¿Anular el pago del ${fechaCorta(p.fecha)} por ${pesos(p.valor)}?`,
          mensaje: 'Las guías vuelven a deber lo que este pago les dio y el dinero sale de ' + deDonde + '.',
          boton: 'Sí, anular el pago', peligro: true, icono: 'anular',
        });
        if (!si) return;
        this.enviando = true;
        const id = this.elegido;
        try {
          await api(`/api/cartera/pago/${p.id}/anular`, { method: 'POST', body: {} });
          Sonido.ok();
          avisar(`Pago anulado: ${pesos(p.valor)}`, { detalle: this.nombreElegido() });
          actualizarPendientes();
          if (this.elegido === id) await this.cargarDetalle({ quieto: true });
          this.cargar({ quieto: true });
        } catch (e) {
          avisarError(e);
        } finally {
          this.enviando = false;
        }
      },
      /* «Registrar pago» (Ctrl+Enter): revisa y pide la confirmación con la cantidad y el valor (ahí va la nota) */
      registrarPago() {
        if (this.elegido === null || !this.det || this.enviando || Dialogos.abierto()) return;
        this.errorPago = this._faltaParaPagar();
        if (this.errorPago) return;
        this.cpAbierto = true;
      },
      async confirmarPago() {
        if (this.elegido === null || !this.det || this.enviando) return;
        // la fecha pudo cambiar al salir del campo (se entrega al abrir este cuadro): se revisa otra vez
        const falta = this._faltaParaPagar();
        if (falta) { this.cpAbierto = false; this.errorPago = falta; return; }
        const ids = this.idsMarcados();
        const debe = this.totalMarcado();
        const abono = this.valorAbono();
        const total = abono || debe;
        const cuenta = this.nombreCuenta();
        const id = this.elegido;
        // El mismo token solo para reintentar lo mismo (si se cayó la conexión, el servidor devuelve el pago que ya
        // registró); con otras guías, otra cuenta, otra fecha, otro valor u otra nota, es otro pago
        const firma = JSON.stringify([ids, this.fecha, this.cuentaId, this.nota.trim(), abono]);
        if (this._firmaPago && this._firmaPago !== firma) this.token = tokenEnvio();
        this._firmaPago = firma;
        this.enviando = true;
        try {
          const r = await api('/api/cartera/cobrar', {
            method: 'POST',
            body: { credito_ids: ids, fecha: this.fecha, cuenta_id: Number(this.cuentaId), token_envio: this.token,
                    descripcion: this.nota.trim() || null, valor: abono },
          });
          this.cpAbierto = false;
          this.token = tokenEnvio();
          this._firmaPago = null;
          this.marcas = {};
          this.nota = '';
          this._ponerEntrega(null);
          Sonido.ok();
          avisar(abono ? `Abono registrado: ${pesos(abono)} · queda debiendo ${pesos(debe - abono)}`
                       : `Pago registrado: ${plural(ids.length, 'guía', 'guías')} por ${pesos(total)}`, {
            detalle: `${this.nombreElegido()} · ${cuenta} · ${fechaCorta(r.fecha)}`, ms: 12000,
            accion: { texto: 'Imprimir el recibo', icono: 'imprimir', fn: () => imprimir('/imprimir/recibo/' + r.id) },
          });
          actualizarPendientes();
          if (this.elegido === id) await this.cargarDetalle({ quieto: true });
          this.cargar({ quieto: true });
          if (!this.puedeVer && this.busq) this._buscarClientes(this.busq);
        } catch (e) {
          // El error se ve en la barra, junto a la fecha y la cuenta que hay que corregir; la nota se conserva
          this.cpAbierto = false;
          if (e.status >= 400) { this.token = tokenEnvio(); this._firmaPago = null; }   // el servidor no registró nada
          if (e.sesion || e.viejo) avisarError(e);
          else if (e.status === 400 && /ya no está pendiente/.test(e.message || '')) {
            // otra pestaña u otro equipo la cobró: la lista se pone al día sola (y quita esa marca)
            this.errorPago = 'Alguna guía ya no estaba pendiente: ya se pagó desde otra pestaña u otro equipo. '
              + 'La lista se actualizó; revise lo marcado y registre otra vez.';
          } else this.errorPago = e.message || Mensajes.inesperado;
          if (e.status === 400) this.cargarDetalle({ quieto: true });       // algún crédito ya no estaba pendiente
        } finally { this.enviando = false; }
      },

      /* ---------------------------------------------------------------- la pistola */
      /* Abre al cliente que debe la guía y la deja marcada, a la vista y resaltada. true si quedó marcada. Con
         { sonido: false } (al llegar con ?guia=) no suena: el sonido es la respuesta a una lectura de la pistola. */
      async porGuia(codigo, { sonido = true } = {}) {
        if (Dialogos.abierto()) return false;
        let r;
        try { r = await api('/api/cartera/guia/' + encodeURIComponent(codigo), { unico: 'ca-pistola' }); } catch (e) {
          if (!e.viejo) { if (sonido) Sonido.error(); avisarError(e); }
          return false;
        }
        const g = Array.isArray(r) && r[0];
        if (!g) {
          if (sonido) Sonido.error();
          avisar(`La guía ${codigo} no está pendiente en la cartera`, { tipo: 'atencion', detalle: 'Ya se pagó, se anuló o no se vendió a crédito.' });
          return false;
        }
        const id = g.tercero_id === null ? 0 : g.tercero_id;
        if (this.elegido !== id || !this.det) await this.elegir(id);
        if (!this.det || this.elegido !== id) return false;
        this._mostrarHasta(this.det.pendientes.findIndex(p => p.id === g.id));
        if (!this.marcas[g.id]) this.alternar(g.id);
        this._ponerEntrega(null);
        this.recienLeida = g.id;
        if (sonido) Sonido.ok();
        this.$nextTick(() => {
          const fila = document.getElementById('ca-g-' + g.id);
          if (fila) fila.scrollIntoView({ block: 'nearest' });
        });
        setTimeout(() => { if (this.recienLeida === g.id) this.recienLeida = null; }, 2500);
        return true;
      },

      /* ---------------------------------------------------------------- cuadros */
      /* Cierre de «Estado de cuenta» y «Dar por pagados»: con un doble clic en el botón que los abre, el segundo clic
         cae en el fondo (o en un botón que cierra) y los cerraba en el acto, o dejaba el foco afuera. Un clic así en el
         primer medio segundo no cierra; después, sí; Esc, siempre (pedido CA-P7 al núcleo para todos los cuadros). */
      cierreSinDobleClic(cual) {
        return como => {
          const r = Dialogos.arriba();
          if (como !== 'escape' && r && performance.now() - r.abiertoEn < 500) return;
          this[cual] = false;
        };
      },

      /* ---------------------------------------------------------------- estado de cuenta */
      textoTodasPendientes() {
        return this.det ? `Todas las pendientes (${plural(this.det.pendientes.length, 'guía', 'guías')} por ${pesos(this.det.total_pendiente)})` : 'Todas las pendientes';
      },
      abrirEstado() {
        if (!this.tercero()) return;
        this.ec = { alcance: 'todo', desde: '', hasta: '', pagos: !this.det.pendientes.length, error: '' };
        this.ecAbierto = true;
      },
      _consultaEstado(paraDocumento) {
        const p = new URLSearchParams();
        this.ec.error = '';
        if (this.ec.alcance === 'periodo') {
          if (!this.ec.desde && !this.ec.hasta) { this.ec.error = 'Escriba al menos una de las dos fechas.'; return null; }
          if (this.ec.desde && this.ec.hasta && this.ec.desde > this.ec.hasta) {
            this.ec.error = 'La fecha «Del» es posterior a la fecha «Al». Cámbiela.';
            return null;
          }
          if (this.ec.desde) p.set('desde', this.ec.desde);
          if (this.ec.hasta) p.set('hasta', this.ec.hasta);
        }
        if (this.ec.pagos) p.set(paraDocumento ? 'pagos' : 'incluir_pagos', paraDocumento ? '1' : 'true');
        const q = p.toString();
        return q ? '?' + q : '';
      },
      estadoImprimir() {
        const q = this._consultaEstado(true);
        if (q === null) return;
        this.ecAbierto = false;
        imprimir(`/imprimir/estado-cuenta/${this.elegido}${q}`);
      },
      estadoVer() {
        const q = this._consultaEstado(true);
        if (q === null) return;
        this.ecAbierto = false;
        verDocumento(`/imprimir/estado-cuenta/${this.elegido}${q}`);
      },
      estadoExcel() {
        const q = this._consultaEstado(false);
        if (q === null) return;
        this.ecAbierto = false;
        descargar(`/api/cartera/cliente/${this.elegido}/estado-cuenta.xlsx${q}`);
      },
      descargarEstado() { descargar(`/api/cartera/cliente/${this.elegido}/estado-cuenta.xlsx`); },

      /* ---------------------------------------------------------------- recordatorio */
      async copiarRecordatorio() {
        const t = this.tercero();
        if (!t) return;
        try {
          const r = await api(`/api/cartera/cliente/${t.id}/recordatorio`);
          if (!r.texto) { avisar(`${t.nombre} no debe nada: no hay recordatorio que copiar.`, { tipo: 'info' }); return; }
          let copiado = false;
          try {
            if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(r.texto); copiado = true; }
          } catch (e) { copiado = false; }
          if (!copiado) copiado = this._copiarALaAntigua(r.texto);
          if (copiado) {
            avisar('Recordatorio copiado. Péguelo en el mensaje para el cliente.', {
              detalle: r.telefono ? `Teléfono de ${t.nombre}: ${r.telefono}` : `${t.nombre} no tiene teléfono guardado.`, ms: 9000,
            });
          } else {
            avisar('No se pudo copiar el recordatorio', { tipo: 'error', detalle: r.texto, ms: 0 });
          }
        } catch (e) { avisarError(e); }
      },
      _copiarALaAntigua(texto) {
        const area = document.createElement('textarea');
        area.value = texto;
        area.setAttribute('readonly', '');
        area.className = 'oculto-visual';
        document.body.appendChild(area);
        area.select();
        let ok = false;
        try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
        area.remove();
        return ok;
      },

      /* ---------------------------------------------------------------- dar por pagados (administración) */
      abrirDarPorPagados() {
        if (!this.det || !this.det.pendientes.length) return;
        const ultimo = this.det.pendientes[this.det.pendientes.length - 1].fecha;
        // Por defecto, hasta el fin del año anterior (o la última guía, si es más vieja)
        const finAnio = `${Number(this.hoy.slice(0, 4)) - 1}-12-31`;
        this.dp = { hasta: ultimo < finAnio ? ultimo : finAnio, vista: null, cargando: false, error: '', enviando: false };
        this.dpAbierto = true;
        this._vistaDp();
      },
      async _vistaDp() {
        if (!this.dpAbierto) return;
        const problema = revisarFecha(this.dp.hasta, 'fecha');
        if (problema) { this.dp.vista = null; this.dp.error = problema; return; }
        this.dp.error = '';
        this.dp.cargando = true;
        const consulta = new URLSearchParams({ hasta: this.dp.hasta });
        if (this.elegido > 0) { consulta.set('alcance', 'cliente'); consulta.set('tercero_id', this.elegido); }
        else consulta.set('alcance', 'sin_cliente');
        try {
          const v = await api('/api/cartera/saldar-historico/vista-previa?' + consulta, { unico: 'ca-dp' });
          this.dp.vista = v;
          if (v.mes_cerrado) this.dp.error = v.mes_cerrado;
          else if (!v.n) this.dp.error = 'No hay guías vendidas hasta esa fecha. Elija una fecha más reciente.';
        } catch (e) {
          if (!e.viejo) { this.dp.vista = null; this.dp.error = e.message; }
        } finally { this.dp.cargando = false; }
      },
      textoBotonDp() {
        const v = this.dp.vista;
        return v && v.n ? `Dar por pagadas ${plural(v.n, 'guía', 'guías')}` : 'Dar por pagadas';
      },
      async darPorPagados() {
        const v = this.dp.vista;
        if (!v || !v.n || v.mes_cerrado || this.dp.enviando) return;
        this.dp.enviando = true;
        try {
          const body = { hasta_fecha: this.dp.hasta, alcance: this.elegido > 0 ? 'cliente' : 'sin_cliente' };
          if (this.elegido > 0) body.tercero_id = this.elegido;
          const r = await api('/api/cartera/saldar-historico', { method: 'POST', body });
          this.dpAbierto = false;
          avisar(`${plural(r.saldados, 'guía quedó pagada', 'guías quedaron pagadas')} sin recibir dinero (${pesos(r.valor)})`, {
            ms: 15000, accion: r.lote ? { texto: 'Deshacer', fn: () => this._deshacerLote(r.lote) } : null,
          });
          actualizarPendientes();
          this.refrescar();
        } catch (e) { this.dp.error = e.message || Mensajes.inesperado; } finally { this.dp.enviando = false; }
      },
      async _deshacerLote(lote) {
        try {
          const r = await api('/api/cartera/saldar-historico/deshacer', { method: 'POST', body: { lote } });
          if (r.n) avisar(`Deshecho: ${plural(r.n, 'guía volvió', 'guías volvieron')} a quedar pendiente${r.n === 1 ? '' : 's'}`);
          else avisar('No había nada por deshacer: esas guías ya no estaban dadas por pagadas', { tipo: 'atencion' });
          actualizarPendientes();
          this.refrescar();
        } catch (e) { avisarError(e); }
      },
    };
  });
});
