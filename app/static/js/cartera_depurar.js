/* =====================================================================================================================
   Depurar la cartera importada (app/templates/cartera_depurar.html), F01. Solo la administración entra.

   Componente «depurar» (Alpine.data). La dirección guarda el paso: /cartera/depurar?paso=1..5 (5 = Lo hecho).
   Datos:
     GET  /api/cartera/depurar[?lotes=N]          cifras, lo que falta en cada paso y lo hecho (los cambios más
                                                  recientes; n_lotes y lotes_vigentes cuentan todos)
     GET  /api/cartera/depurar/pagos-probables    paso 1: {marcados, revisar}; los «para unir» llegan marcados
     POST /api/cartera/depurar/enlazar            {pares: [{credito_id, pago_id}]}
     GET  /api/cartera/saldar-historico/vista-previa?hasta&alcance   paso 2 (alcance todos | con_cliente | sin_cliente)
     POST /api/cartera/saldar-historico           {hasta_fecha, alcance}
     GET  /api/cartera/sin-cliente                paso 3, por mes; POST /api/cartera/asignar-cliente
                                                  {credito_ids, tercero_id | tercero_nombre (lo crea)}
     GET  /api/terceros/parecidos                 paso 4; POST /api/terceros/unificar {conservar_id, eliminar_ids}
     POST /api/cartera/depurar/deshacer           {lote}: deshace dar por pagados, unir pagos o asignar cliente
     POST /api/cartera/depurar/terminar           guarda cartera_depurada y devuelve el mensaje final
   Lo que cambia algo se puede deshacer en el aviso (15 s) y siempre desde «Lo hecho»; unificar se confirma antes.
   La pistola (con el cursor donde esté, LectorCodigo en modo documento) marca la guía en el paso 1 o en el 3.
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  const PASOS = [
    { n: 1, titulo: 'Pagos que ya aparecen' },
    { n: 2, titulo: 'Dar por pagados los antiguos' },
    { n: 3, titulo: 'Créditos sin cliente' },
    { n: 4, titulo: 'Clientes escritos de varias formas' },
  ];
  const ALCANCES = { todos: 'con y sin cliente', con_cliente: 'solo con cliente', sin_cliente: 'solo sin cliente' };
  const COPIADOS = { telefono: 'el teléfono', documento: 'el documento', notas: 'las notas', correo: 'el correo',
    direccion: 'la dirección' };
  const AVISO_MS = 15000;
  /* «Lo hecho» llega con los 30 cambios más recientes y el total aparte (n_lotes, lotes_vigentes); «Mostrar más» pide
     los que falten, de 100 en 100 («Ponerles su remitente» hace un cambio por cliente: pueden ser cientos). */
  const LOTES_DE_UNA_VEZ = 30;
  const MAS_LOTES = 100;
  const sinTildes = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
    .replace(/\s+/g, ' ').trim();
  const juntar = lista => (lista.length < 2 ? lista.join('') : `${lista.slice(0, -1).join(', ')} y ${lista[lista.length - 1]}`);
  // «No son el mismo» se recuerda en este computador, lo mismo que en Clientes (clientes.js usa la misma clave)
  const CLAVE_DISTINTOS = 'clientes.no-son-el-mismo';
  const leerDistintos = () => {
    try {
      const v = JSON.parse(localStorage.getItem(CLAVE_DISTINTOS) || '[]');
      return Array.isArray(v) ? v.filter(x => typeof x === 'string') : [];
    } catch (e) { return []; }
  };
  const guardarDistintos = claves => {
    try { localStorage.setItem(CLAVE_DISTINTOS, JSON.stringify(claves.slice(-500))); } catch (e) { /* sin almacenamiento */ }
  };

  // El botón «Terminar la depuración» está en el encabezado, fuera del componente: lee de aquí si ya se puede.
  Alpine.store('depurar', { listo: false, ocupado: false });

  Alpine.data('depurar', () => {
    // Guías sin cliente por id (fuera de lo reactivo: solo se consulta)
    let guiaPorId = new Map();
    let nVista = 0;
    const avisosPorLote = new Map();
    return {
      hoy: '', paso: 1, res: null, carga: estadoCarga(), terminando: false, final: null, deshaciendo: null,
      leida: null, _relojLeida: null, maxFilasDp: 60, limiteLotes: LOTES_DE_UNA_VEZ, cargandoLotes: false,
      pp: { datos: null, carga: estadoCarga(), vista: 'unir', marcas: {}, quitadas: {}, enviando: false },
      dp: { hasta: '', alcance: 'todos', vista: null, cargando: false, error: '', enviando: false }, _relojDp: null,
      sc: { datos: null, carga: estadoCarga(), marcas: {}, abiertos: {}, nombre: '', terceros: [], enviando: false, error: '' },
      rep: { datos: null, carga: estadoCarga(), conservar: {}, ocultos: {}, enviando: null },

      init() {
        this.hoy = this.$el.dataset.dia || hoyISO();
        this.rep.ocultos = Object.fromEntries(leerDistintos().map(k => [k, true]));
        const u = urlEstado.leer({ paso: 1 });
        this.paso = [1, 2, 3, 4, 5].includes(u.paso) ? u.paso : 1;
        urlEstado.escribir({ paso: this.paso }, { paso: 1 });
        this.$watch('dp.hasta', () => this._pedirVistaDp());
        this.$watch('dp.alcance', () => this._pedirVistaDp());
        this.$watch('sc.nombre', () => { this.sc.error = ''; });
        // Modo documento: con el cursor en «Nombre del cliente» o en la fecha, la lectura marca la guía y el campo
        // vuelve a lo que tenía (su Enter no corre: no crea un cliente con el número de la guía).
        LectorCodigo.escuchar(codigo => this.porGuia(codigo), { modo: 'documento' });
        alRecuperarFoco(() => this.refrescar(), 120);
        cambioDeDia(hoy => { this.hoy = hoy; this.refrescar(); });
        this.cargarResumen();
        this.cargarPagos();
        this.cargarSinCliente();
        this.cargarRepetidos();
        this.cargarTerceros();
      },

      /* ---------------------------------------------------------------- pasos */
      pasos() {
        return PASOS.map(p => ({ ...p, nota: this._notaPaso(p.n), hecho: this._pasoHecho(p.n) }));
      },
      _notaPaso(n) {
        const r = this.res;
        if (!r) return '';
        if (n === 1) {
          const a = r.pagos_probables;
          if (!a.n && !a.n_revisar) return 'No queda ninguno';
          return [a.n ? `${numero(a.n)} para unir` : '', a.n_revisar ? `${numero(a.n_revisar)} para revisar` : '']
            .filter(Boolean).join(' · ');
        }
        if (n === 2) return r.antiguos.n ? `${plural(r.antiguos.n, 'guía', 'guías')} de hace más de un año` : 'Ninguno de hace más de un año';
        if (n === 3) return r.sin_cliente.n ? `${plural(r.sin_cliente.n, 'guía', 'guías')} · ${pesos(r.sin_cliente.valor)}` : 'Todos tienen cliente';
        if (n === 4) {
          if (!this.rep.datos) return this.rep.carga.error ? 'No se pudieron revisar' : 'Revisando…';
          const k = this.gruposVisibles().length;
          return k ? plural(k, 'grupo parecido', 'grupos parecidos') : 'Ninguno parecido';
        }
        return '';
      },
      _pasoHecho(n) {
        const r = this.res;
        if (!r) return false;
        if (n === 1) return !r.pagos_probables.n;
        if (n === 2) return !r.antiguos.n;
        if (n === 3) return !r.sin_cliente.n;
        if (n === 4) return !!this.rep.datos && !this.gruposVisibles().length;
        return false;
      },
      lotesVigentes() {
        return this.res ? (this.res.lotes_vigentes ?? this.res.lotes.filter(l => !l.deshecho_en).length) : 0;
      },
      lotesSinMostrar() { return this.res ? Math.max(0, (this.res.n_lotes ?? 0) - this.res.lotes.length) : 0; },
      textoMasLotes() {
        const r = this.lotesSinMostrar();
        return `Mostrar ${plural(Math.min(MAS_LOTES, r), 'cambio más', 'cambios más')} (faltan ${numero(r)})`;
      },
      async mostrarMasLotes() {
        if (!this.res || this.cargandoLotes) return;
        this.limiteLotes = this.res.lotes.length + MAS_LOTES;
        this.cargandoLotes = true;
        try {
          this.res = await api(this._urlResumen(), { unico: 'dep-resumen' });
        } catch (e) {
          if (!e.viejo) avisarError(e);
        } finally {
          this.cargandoLotes = false;
        }
      },
      _urlResumen() {
        return '/api/cartera/depurar' + (this.limiteLotes > LOTES_DE_UNA_VEZ ? '?lotes=' + this.limiteLotes : '');
      },
      irAlPaso(n) {
        this.paso = n;
        urlEstado.escribir({ paso: n <= 5 ? n : '' }, { paso: 1 });
        if (n === 2 && !this.dp.vista && !this.dp.cargando) this._vistaDp();
      },
      textoDepurada() {
        const d = this.res && this.res.depurada;
        return d ? `Se terminó el ${marcaTiempo(d)}. Puede seguir revisando.` : '';
      },

      /* ---------------------------------------------------------------- cargar */
      async _traer(url, unico, carga, quieto) {
        if (quieto) {
          try { return await api(url, { unico, sesion: false }); } catch (e) { return undefined; }
        }
        return carga.correr(() => api(url, { unico }));
      },
      async cargarResumen({ quieto = false } = {}) {
        const r = await this._traer(this._urlResumen(), 'dep-resumen', this.carga, quieto && !!this.res);
        if (!r) return;
        const primero = !this.res;
        this.res = r;
        Alpine.store('depurar').listo = true;
        if (primero && !this.dp.hasta) this.dp.hasta = this._fechaDe('anio');
      },
      async cargarPagos({ quieto = false } = {}) {
        const r = await this._traer('/api/cartera/depurar/pagos-probables', 'dep-pagos', this.pp.carga, quieto && !!this.pp.datos);
        if (!r) return;
        // Los «para unir» llegan marcados (menos los que la persona desmarcó); los «para revisar» conservan su marca.
        const previas = this.pp.marcas;
        const marcas = {};
        for (const p of r.marcados) if (!p.mes_cerrado && !this.pp.quitadas[p.credito_id]) marcas[p.credito_id] = p.pago_id;
        for (const p of r.revisar) if (!p.mes_cerrado && previas[p.credito_id] === p.pago_id) marcas[p.credito_id] = p.pago_id;
        this.pp.datos = r;
        this.pp.marcas = marcas;
        if (!r.marcados.length && r.revisar.length && this.pp.vista === 'unir' && !quieto) this.pp.vista = 'revisar';
      },
      async cargarSinCliente({ quieto = false } = {}) {
        const r = await this._traer('/api/cartera/sin-cliente', 'dep-sc', this.sc.carga, quieto && !!this.sc.datos);
        if (!r) return;
        const porId = new Map();
        for (const m of r.meses) for (const g of m.guias) porId.set(g.id, { m, g });
        const marcas = {};
        for (const k of Object.keys(this.sc.marcas)) if (porId.has(Number(k))) marcas[k] = true;
        const primero = !this.sc.datos;
        guiaPorId = porId;
        this.sc.datos = r;
        this.sc.marcas = marcas;
        if (primero && r.meses.length) this.sc.abiertos = { [r.meses[0].mes]: true };
      },
      async cargarRepetidos({ quieto = false } = {}) {
        const r = await this._traer('/api/terceros/parecidos', 'dep-rep', this.rep.carga, quieto && !!this.rep.datos);
        if (!r) return;
        for (const g of r) g.clave = g.clientes.map(c => c.id).sort((a, b) => a - b).join('-');
        this.rep.datos = r;
      },
      async cargarTerceros() {
        try {
          const r = await api('/api/terceros', { unico: 'dep-terceros', sesion: false });
          this.sc.terceros = r.map(t => ({ id: t.id, nombre: t.nombre, norm: sinTildes(t.nombre), saldo: t.saldo_pendiente || 0 }));
        } catch (e) { /* sin la lista se puede escribir el nombre igual */ }
      },
      async _recargarTodo() {
        await Promise.all([
          this.cargarResumen({ quieto: true }), this.cargarPagos({ quieto: true }),
          this.cargarSinCliente({ quieto: true }),
        ]);
        if (this.paso === 2) this._vistaDp(); else this.dp.vista = null;
        actualizarPendientes();
      },
      refrescar() {
        if (this.pp.enviando || this.dp.enviando || this.sc.enviando || this.rep.enviando || this.deshaciendo) return;
        this._recargarTodo();
        this.cargarRepetidos({ quieto: true });
      },

      /* ---------------------------------------------------------------- 1. pagos que ya aparecen */
      filasPagos() {
        const d = this.pp.datos;
        return d ? (this.pp.vista === 'unir' ? d.marcados : d.revisar) : [];
      },
      alternarPago(par) {
        if (par.mes_cerrado) { avisar(par.mes_cerrado, { tipo: 'atencion' }); return; }
        if (this.pp.marcas[par.credito_id]) {
          delete this.pp.marcas[par.credito_id];
          this.pp.quitadas[par.credito_id] = true;
        } else {
          this.pp.marcas[par.credito_id] = par.pago_id;
          delete this.pp.quitadas[par.credito_id];
        }
      },
      todosPagosMarcados() {
        const f = this.filasPagos().filter(p => !p.mes_cerrado);
        return f.length > 0 && f.every(p => this.pp.marcas[p.credito_id]);
      },
      algunPagoMarcado() { return this.filasPagos().some(p => this.pp.marcas[p.credito_id]); },
      marcarTodosPagos() {
        const f = this.filasPagos().filter(p => !p.mes_cerrado);
        const poner = !f.every(p => this.pp.marcas[p.credito_id]);
        for (const p of f) {
          if (poner) { this.pp.marcas[p.credito_id] = p.pago_id; delete this.pp.quitadas[p.credito_id]; }
          else { delete this.pp.marcas[p.credito_id]; this.pp.quitadas[p.credito_id] = true; }
        }
      },
      _paresMarcados() {
        const d = this.pp.datos;
        if (!d) return [];
        return [...d.marcados, ...d.revisar].filter(p => this.pp.marcas[p.credito_id] === p.pago_id);
      },
      nPagosMarcados() { return this._paresMarcados().length; },
      valorPagosMarcados() { return this._paresMarcados().reduce((s, p) => s + (p.credito_valor || 0), 0); },
      textoPagosMarcados() {
        const n = this.nPagosMarcados();
        return n ? plural(n, 'crédito marcado', 'créditos marcados') : 'Ningún crédito marcado';
      },
      textoBotonUnir() {
        const n = this.nPagosMarcados();
        return n ? `Unir ${plural(n, 'pago', 'pagos')}` : 'Unir los pagos';
      },
      /* Los que no se pueden unir por un mes cerrado (el del pago o uno posterior, cuya cartera al cierre cambiaría) */
      textoCerrados() {
        const c = this.pp.datos && this.pp.datos.cerrados;
        return c ? `${plural(c.n, 'guía no se puede unir.', 'guías no se pueden unir.')}` : '';
      },
      diasDespues(par) {
        const d = Number(par.dias) || 0;
        return d === 0 ? 'el mismo día' : d === 1 ? 'al día siguiente' : `${numero(d)} días después`;
      },
      textoPago(par) { return [par.cuenta, par.categoria].filter(Boolean).join(' · ') || 'Venta'; },
      async unirPagos() {
        const pares = this._paresMarcados().map(p => ({ credito_id: p.credito_id, pago_id: p.pago_id }));
        if (!pares.length || this.pp.enviando) return;
        this.pp.enviando = true;
        try {
          const r = await api('/api/cartera/depurar/enlazar', { method: 'POST', body: { pares } });
          const omitidos = r.omitidos || [];
          const detalle = omitidos.length
            ? `${plural(omitidos.length, 'no se unió', 'no se unieron')}: ${omitidos[0].motivo}`
            : 'Cada venta unida quedó como pago de crédito.';
          if (r.unidos) {
            this._avisoConDeshacer(`${plural(r.unidos, 'crédito quedó pagado', 'créditos quedaron pagados')} con su venta (${pesos(r.valor)})`,
              detalle, [r.lote]);
          } else {
            avisar('No se unió ningún pago', { tipo: 'atencion', detalle });
          }
          this.pp.quitadas = {};
          await this._recargarTodo();
        } catch (e) { avisarError(e); } finally { this.pp.enviando = false; }
      },

      /* ---------------------------------------------------------------- 2. dar por pagados los antiguos */
      _fechaDe(cual) {
        const r = this.res;
        if (cual === 'anio') return r && r.antiguos.antes_de ? sumarDias(r.antiguos.antes_de, -1) : sumarDias(this.hoy, -366);
        if (cual === 'seis') {
          // El mismo día de hace seis meses (o el último de ese mes) y, como «hace un año», el día anterior.
          const [a, m, d] = this.hoy.split('-').map(Number);
          const f = new Date(a, m - 7, 1, 12);
          f.setDate(Math.min(d, new Date(f.getFullYear(), f.getMonth() + 1, 0, 12).getDate()));
          const dos = x => String(x).padStart(2, '0');
          return sumarDias(`${f.getFullYear()}-${dos(f.getMonth() + 1)}-${dos(f.getDate())}`, -1);
        }
        return `${Number(this.hoy.slice(0, 4)) - 1}-12-31`;
      },
      ponerHasta(cual) { this.dp.hasta = this._fechaDe(cual); },
      hastaEs(cual) { return !!this.dp.hasta && this.dp.hasta === this._fechaDe(cual); },
      _pedirVistaDp() {
        clearTimeout(this._relojDp);
        if (this.paso !== 2) { this.dp.vista = null; return; }
        this._relojDp = setTimeout(() => this._vistaDp(), 250);
      },
      async _vistaDp() {
        const n = ++nVista;
        const problema = revisarFecha(this.dp.hasta, 'fecha');
        if (problema) { this.dp.vista = null; this.dp.error = problema; return; }
        this.dp.error = '';
        this.dp.cargando = true;
        try {
          const q = new URLSearchParams({ hasta: this.dp.hasta, alcance: this.dp.alcance });
          const v = await api('/api/cartera/saldar-historico/vista-previa?' + q, { unico: 'dep-dp' });
          if (n !== nVista) return;
          this.dp.vista = v;
          this.dp.error = v.mes_cerrado || '';
        } catch (e) {
          if (!e.viejo && n === nVista) { this.dp.vista = null; this.dp.error = e.message || Mensajes.inesperado; }
        } finally {
          if (n === nVista) this.dp.cargando = false;
        }
      },
      clientesDp() {
        const v = this.dp.vista;
        if (!v) return [];
        const filas = v.por_cliente.slice(0, this.maxFilasDp).map(c => ({
          clave: 'c' + c.tercero_id, nombre: c.nombre, n: c.n, valor: c.valor, queda_valor: c.queda_valor,
          desde: c.desde, sin: false,
        }));
        if (v.sin_cliente) {
          filas.unshift({ clave: 'sin', nombre: 'Créditos sin cliente', n: v.sin_cliente.n, valor: v.sin_cliente.valor,
            queda_valor: v.sin_cliente.queda_valor, desde: v.sin_cliente.desde || null, sin: true });
        }
        return filas;
      },
      textoPieDp() {
        const v = this.dp.vista;
        if (!v) return this.dp.cargando ? 'Contando…' : 'Elija la fecha';
        if (!v.n) return 'Ninguna guía hasta esa fecha';
        return `${plural(v.n, 'guía', 'guías')} hasta el ${fechaCorta(v.hasta)}`;
      },
      textoBotonDp() {
        const v = this.dp.vista;
        return v && v.n ? `Dar por pagadas ${plural(v.n, 'guía', 'guías')}` : 'Dar por pagadas';
      },
      async darPorPagados() {
        const v = this.dp.vista;
        if (!v || !v.n || v.mes_cerrado || this.dp.enviando || this.dp.cargando) return;
        this.dp.enviando = true;
        try {
          const r = await api('/api/cartera/saldar-historico', { method: 'POST', body: { hasta_fecha: v.hasta, alcance: v.alcance } });
          if (r.saldados) {
            this._avisoConDeshacer(`${plural(r.saldados, 'guía quedó pagada', 'guías quedaron pagadas')} sin registrar dinero (${pesos(r.valor)})`,
              `${r.saldados === 1 ? 'Vendida' : 'Vendidas'} hasta el ${fechaCorta(r.hasta)}, ${ALCANCES[r.alcance] || ''}.`, [r.lote]);
          } else {
            avisar('No quedó ninguna guía pagada', { tipo: 'atencion', detalle: 'Ya no había créditos pendientes hasta esa fecha.' });
          }
          await this._recargarTodo();
        } catch (e) { this.dp.error = e.message || Mensajes.inesperado; } finally { this.dp.enviando = false; }
      },

      /* ---------------------------------------------------------------- 3. créditos sin cliente */
      mesMarcado(m) { return m.guias.length > 0 && m.guias.every(g => this.sc.marcas[g.id]); },
      mesAlgo(m) { return m.guias.some(g => this.sc.marcas[g.id]); },
      marcadasDelMes(m) { return m.guias.reduce((s, g) => s + (this.sc.marcas[g.id] ? 1 : 0), 0); },
      alternarMes(m) { this.sc.abiertos[m.mes] = !this.sc.abiertos[m.mes]; },
      marcarMes(m) {
        if (m.mes_cerrado) { avisar(m.mes_cerrado, { tipo: 'atencion' }); return; }
        const poner = !this.mesMarcado(m);
        for (const g of m.guias) {
          if (poner) this.sc.marcas[g.id] = true; else delete this.sc.marcas[g.id];
        }
        this.sc.error = '';
      },
      alternarGuia(m, g) {
        if (m.mes_cerrado) { avisar(m.mes_cerrado, { tipo: 'atencion' }); return; }
        if (this.sc.marcas[g.id]) delete this.sc.marcas[g.id]; else this.sc.marcas[g.id] = true;
        this.sc.error = '';
      },
      _guiasMarcadas() {
        const r = [];
        for (const k of Object.keys(this.sc.marcas)) { const x = guiaPorId.get(Number(k)); if (x) r.push(x.g); }
        return r;
      },
      nGuiasMarcadas() { return this._guiasMarcadas().length; },
      valorGuiasMarcadas() { return this._guiasMarcadas().reduce((s, g) => s + (g.valor || 0), 0); },
      textoGuiasMarcadas() {
        const n = this.nGuiasMarcadas();
        return n ? plural(n, 'guía marcada', 'guías marcadas') : 'Marque las guías o el mes entero';
      },
      destinoGuia(g) {
        return [g.destino, g.destinatario, g.propuesto ? `remitente: ${g.propuesto.nombre}` : '', g.descripcion]
          .filter(Boolean).join(' · ');
      },
      _terceroPorNombre(nombre) {
        const n = sinTildes(nombre);
        return n ? this.sc.terceros.find(t => t.norm === n) || null : null;
      },
      notaCliente() {
        const nombre = this.sc.nombre.trim();
        if (!nombre) return 'Escriba el nombre del cliente o elíjalo de la lista.';
        const t = this._terceroPorNombre(nombre);
        if (t) return t.saldo ? `«${t.nombre}» ya es cliente: hoy debe ${pesos(t.saldo)}.` : `«${t.nombre}» ya es cliente.`;
        return `No hay un cliente con ese nombre: se crea «${nombre}».`;
      },
      textoBotonAsignar() {
        const n = this.nGuiasMarcadas();
        return n ? `Asignar ${plural(n, 'guía', 'guías')}` : 'Asignar';
      },
      textoPropuestos() {
        const d = this.sc.datos;
        return d ? `El reporte de Certipostal trae el remitente de ${plural(d.propuestos, 'guía', 'guías')}: se les puede poner ese cliente de una vez.` : '';
      },
      async asignar() {
        if (this.sc.enviando) return;
        const ids = this._guiasMarcadas().map(g => g.id);
        if (!ids.length) { this.sc.error = 'Marque las guías a las que les va a poner el cliente.'; return; }
        const nombre = this.sc.nombre.trim();
        if (!nombre) {
          this.sc.error = 'Escriba el nombre del cliente.';
          const campo = document.getElementById('dep-cliente');
          if (campo) campo.focus();
          return;
        }
        const t = this._terceroPorNombre(nombre);
        const body = t ? { credito_ids: ids, tercero_id: t.id } : { credito_ids: ids, tercero_nombre: nombre };
        this.sc.enviando = true;
        try {
          const r = await api('/api/cartera/asignar-cliente', { method: 'POST', body });
          const omitidos = r.omitidos || [];
          if (r.n) {
            this._avisoConDeshacer(`${plural(r.n, 'guía quedó', 'guías quedaron')} a nombre de ${r.tercero.nombre} (${pesos(r.valor)})`,
              omitidos.length ? `${plural(omitidos.length, 'no se asignó', 'no se asignaron')}: ${omitidos[0].motivo}` : '', [r.lote]);
          } else {
            avisar('No se asignó ninguna guía', { tipo: 'atencion', detalle: omitidos.length ? omitidos[0].motivo : '' });
          }
          this.sc.marcas = {};
          this.sc.nombre = '';
          await Promise.all([this._recargarTodo(), t ? null : this.cargarTerceros()]);
        } catch (e) { this.sc.error = e.message || Mensajes.inesperado; } finally { this.sc.enviando = false; }
      },
      async usarPropuestos() {
        const d = this.sc.datos;
        if (!d || this.sc.enviando) return;
        const grupos = new Map();
        for (const m of d.meses) {
          if (m.mes_cerrado) continue;
          for (const g of m.guias) {
            if (!g.propuesto) continue;
            const k = g.propuesto.id ? 'i' + g.propuesto.id : 'n' + sinTildes(g.propuesto.nombre);
            if (!grupos.has(k)) grupos.set(k, { p: g.propuesto, ids: [] });
            grupos.get(k).ids.push(g.id);
          }
        }
        if (!grupos.size) return;
        const total = [...grupos.values()].reduce((s, x) => s + x.ids.length, 0);
        const nuevos = [...grupos.values()].filter(x => !x.p.id).length;
        const ok = await confirmar({
          titulo: `¿Ponerles su remitente a ${plural(total, 'guía', 'guías')}?`,
          mensaje: `Cada guía queda a nombre del remitente que trae el reporte de Certipostal (${plural(grupos.size, 'cliente', 'clientes')}).`,
          detalle: (nuevos ? `${plural(nuevos, 'cliente no existe y se crea', 'clientes no existen y se crean')}. ` : '') + 'Se puede deshacer desde «Lo hecho».',
          boton: 'Ponerles su remitente',
        });
        if (!ok) return;
        this.sc.enviando = true;
        const lotes = [];
        let n = 0, valor = 0;
        try {
          for (const { p, ids } of grupos.values()) {
            const r = await api('/api/cartera/asignar-cliente', {
              method: 'POST', body: p.id ? { credito_ids: ids, tercero_id: p.id } : { credito_ids: ids, tercero_nombre: p.nombre },
            });
            if (r.lote) lotes.push(r.lote);
            n += r.n;
            valor += r.valor;
          }
        } catch (e) { avisarError(e); } finally {
          this.sc.enviando = false;
          if (n) this._avisoConDeshacer(`${plural(n, 'guía quedó', 'guías quedaron')} a nombre de su remitente (${pesos(valor)})`, '', lotes);
          this.sc.marcas = {};
          await Promise.all([this._recargarTodo(), this.cargarTerceros()]);
        }
      },

      /* ---------------------------------------------------------------- 4. clientes escritos de varias formas */
      gruposVisibles() {
        const d = this.rep.datos;
        return d ? d.filter(g => !this.rep.ocultos[g.clave]) : [];
      },
      nOcultos() { return this.rep.datos ? this.rep.datos.filter(g => this.rep.ocultos[g.clave]).length : 0; },
      conservarDe(gr) { return this.rep.conservar[gr.clave] ?? gr.conservar_id; },
      nombreConservar(gr) {
        const c = gr.clientes.find(x => x.id === this.conservarDe(gr));
        return c ? c.nombre : '';
      },
      noSonElMismo(gr) {
        this.rep.ocultos = { ...this.rep.ocultos, [gr.clave]: true };
        guardarDistintos(Object.keys(this.rep.ocultos));
      },
      mostrarOcultos() {
        this.rep.ocultos = {};
        guardarDistintos([]);
      },
      textoPieRepetidos() {
        if (!this.rep.datos) return '';
        const k = this.gruposVisibles().length;
        return k ? plural(k, 'grupo de nombres parecidos', 'grupos de nombres parecidos') : 'Ningún grupo por revisar';
      },
      async unificar(gr) {
        if (this.rep.enviando) return;
        const id = this.conservarDe(gr);
        const queda = gr.clientes.find(c => c.id === id);
        const otros = gr.clientes.filter(c => c.id !== id);
        if (!queda || !otros.length) return;
        const nombres = juntar(otros.map(c => `«${c.nombre}»`));
        const movimientos = gr.clientes.reduce((t, c) => t + (Number(c.movimientos) || 0), 0);
        const deuda = gr.clientes.reduce((t, c) => t + (Number(c.deuda) || 0), 0);
        // Dice cómo queda (CL7), lo mismo que en Clientes
        const ok = await confirmar({
          titulo: `¿Unificar en «${queda.nombre}»?`,
          mensaje: `Quedará «${queda.nombre}» con ${plural(movimientos, 'movimiento', 'movimientos')}`
            + (deuda ? ` y ${pesos(deuda)} por cobrar` : '') + `; ${otros.length === 1 ? 'se elimina' : 'se eliminan'} ${nombres}.`,
          detalle: 'Sus soportes pasan a ese nombre y se copian el teléfono, el documento y las notas que le falten; '
            + 'un teléfono o documento distinto queda anotado en las notas. No se puede deshacer.',
          boton: 'Unificar', peligro: true,
        });
        if (!ok) return;
        this.rep.enviando = gr.clave;
        try {
          const r = await api('/api/terceros/unificar', { method: 'POST', body: { conservar_id: id, eliminar_ids: otros.map(c => c.id) } });
          const copiados = Object.keys(r.copiados || {}).map(k => COPIADOS[k] || k);
          const partes = [`${plural(r.movimientos_actualizados, 'movimiento pasó', 'movimientos pasaron')} a este cliente`];
          if (copiados.length) partes.push(`se ${copiados.length === 1 && !copiados[0].startsWith('las') ? 'copió' : 'copiaron'} ${juntar(copiados)}`);
          avisar(`Unificados en «${r.tercero.nombre}»`, { detalle: partes.join('; ') + '.', ms: 9000 });
          delete this.rep.conservar[gr.clave];
          await Promise.all([this.cargarRepetidos({ quieto: true }), this.cargarResumen({ quieto: true }),
            this.cargarPagos({ quieto: true }), this.cargarTerceros()]);
        } catch (e) {
          avisarError(e);
          if (e.status === 409) this.cargarRepetidos({ quieto: true });   // otra pestaña ya los unificó
        } finally { this.rep.enviando = null; }
      },

      /* ---------------------------------------------------------------- lo hecho y deshacer */
      textoLote(l) {
        const r = l.resumen || {};
        const n = Number(r.n) || 0;
        if (l.tipo === 'saldar') {
          const quien = r.alcance === 'cliente' ? `de ${r.tercero_nombre || 'un cliente'}` : (ALCANCES[r.alcance] || '');
          const hasta = `hasta el ${fechaCorta(r.hasta)}${quien ? ', ' + quien : ''}`;
          return n === 1 ? `Dio por pagada 1 guía vendida ${hasta}` : `Dio por pagadas ${plural(n, 'guía', 'guías')} vendidas ${hasta}`;
        }
        if (l.tipo === 'enlazar') {
          return n === 1 ? 'Unió 1 crédito con la venta que lo pagó' : `Unió ${plural(n, 'crédito', 'créditos')} con las ventas que los pagaron`;
        }
        if (l.tipo === 'asignar') return `${plural(n, 'guía sin cliente quedó', 'guías sin cliente quedaron')} a nombre de ${r.tercero_nombre || 'un cliente que ya no existe'}`;
        return 'Cambio en la cartera';
      },
      _textoDeshecho(r) {
        const n = Number(r.n) || 0;
        const s = n === 1 ? '' : 's';
        // Nada que deshacer (otro cambio llegó antes: un pago anulado, la guía con otro cliente): lo dice tal cual
        if (!n) {
          if (r.tipo === 'saldar') return 'No había nada por deshacer: esas guías ya no estaban dadas por pagadas';
          if (r.tipo === 'enlazar') return 'No había nada por deshacer: esos créditos ya no estaban unidos con su venta';
          if (r.tipo === 'asignar') return 'No había nada por deshacer: esas guías ya tienen otro cliente';
          return 'No había nada por deshacer';
        }
        if (r.tipo === 'saldar') return `Deshecho: ${plural(n, 'guía volvió', 'guías volvieron')} a quedar pendiente${s}`;
        if (r.tipo === 'enlazar') {
          return `Deshecho: ${plural(n, 'crédito volvió', 'créditos volvieron')} a quedar pendiente${s}; `
            + (n === 1 ? 'su venta quedó como estaba' : 'sus ventas quedaron como estaban');
        }
        if (r.tipo === 'asignar') return `Deshecho: ${plural(n, 'guía volvió', 'guías volvieron')} a quedar sin cliente`;
        return 'Deshecho';
      },
      /* Aviso de lo que se acaba de hacer, con su «Deshacer». Si el cambio se deshace por otro lado («Lo hecho»), el
         aviso se cierra: su botón ya no tendría qué deshacer. */
      _avisoConDeshacer(texto, detalle, lotes) {
        const vigentes = (lotes || []).filter(Boolean);
        const aviso = avisar(texto, {
          detalle, ms: AVISO_MS,
          accion: vigentes.length ? { texto: 'Deshacer', fn: () => (vigentes.length === 1 ? this.deshacerLote(vigentes[0]) : this._deshacerVarios(vigentes)) } : null,
        });
        for (const l of vigentes) avisosPorLote.set(l, aviso);
      },
      _cerrarAvisoDe(lote) {
        const a = avisosPorLote.get(lote);
        if (a) { a.cerrar(); avisosPorLote.delete(lote); }
      },
      async deshacerLote(lote) {
        if (this.deshaciendo) return;
        this.deshaciendo = lote;
        try {
          const r = await api('/api/cartera/depurar/deshacer', { method: 'POST', body: { lote } });
          this._cerrarAvisoDe(lote);
          avisar(this._textoDeshecho(r), { tipo: Number(r.n) ? 'ok' : 'atencion' });
          await this._recargarTodo();
        } catch (e) { avisarError(e); } finally { this.deshaciendo = null; }
      },
      async _deshacerVarios(lotes) {
        if (this.deshaciendo) return;
        this.deshaciendo = lotes[0];
        let n = 0;
        try {
          for (const lote of lotes) {
            const r = await api('/api/cartera/depurar/deshacer', { method: 'POST', body: { lote } });
            this._cerrarAvisoDe(lote);
            n += Number(r.n) || 0;
          }
          avisar(this._textoDeshecho({ tipo: 'asignar', n }), { tipo: n ? 'ok' : 'atencion' });
        } catch (e) { avisarError(e); } finally {
          this.deshaciendo = null;
          await this._recargarTodo();
        }
      },

      /* ---------------------------------------------------------------- terminar */
      async terminar() {
        if (this.terminando || !this.res) return;
        this.terminando = true;
        Alpine.store('depurar').ocupado = true;
        try {
          const r = await api('/api/cartera/depurar/terminar', { method: 'POST' });
          this.final = r;
          this.paso = 6;
          urlEstado.escribir({ paso: '' }, { paso: 1 });
          actualizarPendientes();
          this.cargarResumen({ quieto: true });
        } catch (e) { avisarError(e); } finally {
          this.terminando = false;
          Alpine.store('depurar').ocupado = false;
        }
      },

      /* ---------------------------------------------------------------- la pistola */
      porGuia(codigo) {
        const c = String(codigo || '').trim();
        const d = this.pp.datos;
        const par = d ? [...d.marcados, ...d.revisar].find(p => p.guia === c) : null;
        const sc = [...guiaPorId.values()].find(x => x.g.guia === c) || null;
        if (par && (this.paso === 1 || !sc)) {
          if (this.paso !== 1) this.irAlPaso(1);
          this.pp.vista = d.marcados.includes(par) ? 'unir' : 'revisar';
          if (par.mes_cerrado) avisar(par.mes_cerrado, { tipo: 'atencion' });
          else { this.pp.marcas[par.credito_id] = par.pago_id; delete this.pp.quitadas[par.credito_id]; }
          this._mostrarFila('par-' + par.credito_id);
          return;
        }
        if (sc) {
          if (this.paso !== 3) this.irAlPaso(3);
          this.sc.abiertos[sc.m.mes] = true;
          if (sc.m.mes_cerrado) avisar(sc.m.mes_cerrado, { tipo: 'atencion' });
          else this.sc.marcas[sc.g.id] = true;
          this._mostrarFila('sc-' + sc.g.id);
          return;
        }
        avisar(`La guía ${c} no está entre lo que falta depurar`, {
          tipo: 'atencion', detalle: 'No tiene una venta para unir ni es un crédito sin cliente.',
        });
      },
      _mostrarFila(id) {
        clearTimeout(this._relojLeida);
        this.leida = id;
        this.$nextTick(() => {
          const tr = document.getElementById(id);
          if (tr) tr.scrollIntoView({ block: 'nearest' });
        });
        this._relojLeida = setTimeout(() => { this.leida = null; }, 2500);
      },
    };
  });
});
