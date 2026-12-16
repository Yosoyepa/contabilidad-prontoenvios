/* =====================================================================================================================
   Clientes (app/templates/clientes.html): la lista de clientes y el cliente elegido (CL1-CL7, SER-16).

   Componente «clientes» (Alpine.data). La dirección guarda lo que se ve:
     /clientes?id=<id> &q=<texto> &filtro=deben|sin_telefono &orden=deuda|movimientos|ultimo &pagina=N
   Datos: GET /api/clientes (páginas de 50 con sus conteos), GET /api/terceros/<id>/ficha (el cliente),
   GET /api/terceros/buscar (nombres parecidos al crear) y, en administración, GET /api/terceros/parecidos.
   Cambios: POST /api/terceros (crear), PUT /api/terceros/<id> (editar todo), PATCH /api/terceros/<id> (teléfono o
   documento en el sitio), POST /api/terceros/<id>/completar-desde-reporte; en administración,
   POST /api/terceros/unificar y DELETE /api/terceros/<id>.
   Los botones del encabezado avisan con los eventos clientes-nuevo y clientes-repetidos; el número de posibles
   repetidos va en $store.clientes.repetidos. «No son el mismo» se recuerda en este computador (localStorage
   'clientes.no-son-el-mismo'), lo mismo que en Depurar la cartera.
   Teclado: F3 buscar · ↑ ↓ Inicio Fin en la lista, Enter abre · Esc cierra el cliente · ← → entre las pestañas.
   La pistola (LectorCodigo en modo documento: con el cursor en cualquier campo de la página) busca la guía leída; si es
   de un solo cliente, lo abre. Escribir el número de la guía en la búsqueda hace lo mismo (por_guia de /api/clientes).
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  const FILTROS = ['todos', 'deben', 'sin_telefono'];
  const NOMBRES_FILTRO = { todos: 'Todos', deben: 'Deben', sin_telefono: 'Sin teléfono' };
  const ORDENES = ['nombre', 'deuda', 'movimientos', 'ultimo'];
  const TIPOS = { cliente: 'Cliente', proveedor: 'Proveedor', empleado: 'Empleado', otro: 'Otro' };
  const CAMPOS = ['nombre', 'tipo', 'documento', 'telefono', 'correo', 'direccion', 'notas'];
  const COPIADOS = { telefono: 'el teléfono', documento: 'el documento', notas: 'las notas', correo: 'el correo', direccion: 'la dirección' };
  const CORREO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
  const CLAVE_DISTINTOS = 'clientes.no-son-el-mismo';
  const juntar = lista => (lista.length < 2 ? lista.join('') : `${lista.slice(0, -1).join(', ')} y ${lista[lista.length - 1]}`);
  /* «12 días»; desde dos meses, en meses («25 meses»): 781 días no se leen de un vistazo */
  const tiempo = dias => (dias < 60 ? plural(dias, 'día', 'días') : plural(Math.floor(dias / 30.44), 'mes', 'meses'));
  /* ¿Lo buscado es un número de guía? (seguido, de 6 caracteres o más, con al menos 5 cifras) */
  const pareceGuia = q => {
    const g = String(q || '').replace(/\s+/g, '');
    return /^[0-9A-Za-z-]{6,60}$/.test(g) && (g.match(/\d/g) || []).length >= 5;
  };
  const claveGrupo = ids => [...ids].map(Number).sort((a, b) => a - b).join('-');
  const leerDistintos = () => {
    try {
      const v = JSON.parse(localStorage.getItem(CLAVE_DISTINTOS) || '[]');
      return Array.isArray(v) ? v.filter(x => typeof x === 'string') : [];
    } catch (e) { return []; }
  };
  const guardarDistintos = claves => {
    try { localStorage.setItem(CLAVE_DISTINTOS, JSON.stringify(claves.slice(-500))); } catch (e) { /* sin almacenamiento */ }
  };
  const edVacio = () => ({ id: null, nombre: '', tipo: 'cliente', documento: '', telefono: '', correo: '', direccion: '', notas: '',
    nombreAntes: '', error: '', errorCampo: '', enviando: false });

  // El botón «Posibles repetidos» del encabezado está fuera del componente: lee de aquí cuántos grupos hay.
  Alpine.store('clientes', { repetidos: 0 });

  Alpine.data('clientes', () => ({
    hoy: '', esAdmin: false, conSaldos: false, verMovimientos: false,
    // la lista
    datos: null, carga: estadoCarga(), texto: '', q: '', filtro: 'todos', orden: 'nombre', pagina: 1, _relojTexto: null,
    nuevoId: null, _guiaAbierta: '',
    // el cliente elegido
    elegido: null, ficha: null, cargaFicha: estadoCarga(),
    editando: '', valorEdicion: '', guardandoDato: false, errorDato: '', trayendo: false, borrando: false,
    // diálogos
    edAbierto: false, ed: edVacio(), _edInicial: '', parecidosNuevo: [], _relojParecidos: null,
    repAbierto: false, rep: { datos: null, carga: estadoCarga(), conservar: {}, ocultos: {}, enviando: null },
    uniAbierto: false, uni: { base: null, grupo: [], conservar: null, q: '', resultados: [], buscando: false, enviando: false },
    _relojUni: null,

    init() {
      let d = {};
      try { d = JSON.parse(document.getElementById('cl-datos').textContent || '{}'); } catch (e) { d = {}; }
      this.esAdmin = !!d.es_admin;
      this.conSaldos = !!d.con_saldos;
      this.verMovimientos = !!d.ver_movimientos;
      this.hoy = this.$el.dataset.dia || hoyISO();
      this.rep.ocultos = Object.fromEntries(leerDistintos().map(k => [k, true]));

      const u = urlEstado.leer({ id: 0, q: '', filtro: 'todos', orden: 'nombre', pagina: 1 });
      this.q = String(u.q || '').trim().slice(0, 100);
      this.texto = this.q;
      this.filtro = FILTROS.includes(u.filtro) && (u.filtro !== 'deben' || this.conSaldos) ? u.filtro : 'todos';
      this.orden = ORDENES.includes(u.orden) && (u.orden !== 'deuda' || this.conSaldos) ? u.orden : 'nombre';
      this.pagina = Math.max(1, Math.round(u.pagina) || 1);

      this.$watch('texto', v => {
        clearTimeout(this._relojTexto);
        this._relojTexto = setTimeout(() => {
          const q = String(v || '').trim().slice(0, 100);
          if (q === this.q) return;
          this.q = q;
          this.pagina = 1;
          this.cargar();
        }, 250);
      });
      this.$watch('ed.nombre', () => this._buscarParecidos());
      this.$watch('uni.q', v => this._buscarParaUnificar(v));

      cambioDeDia(hoy => { this.hoy = hoy; this.refrescar(); });
      Atajos.registrar({ tecla: 'F3', descripcion: 'Buscar un cliente', accion: () => this.enfocarBusqueda() });
      LectorCodigo.escuchar(codigo => this.buscarGuia(codigo), { modo: 'documento' });
      alRecuperarFoco(() => this.refrescar(), 120);

      this.cargar();
      if (this.esAdmin) this.cargarRepetidos({ quieto: true });   // para el número del botón del encabezado
      if (u.id > 0) {
        this._guiaAbierta = this.q;                                 // la dirección ya dice qué cliente ver
        this.elegir(Math.round(u.id));
      }
    },

    /* ---------------------------------------------------------------- dirección */
    _escribirUrl() {
      urlEstado.escribir({ id: this.elegido || '', q: this.q, filtro: this.filtro, orden: this.orden, pagina: this.pagina },
        { filtro: 'todos', orden: 'nombre', pagina: 1 });
    },

    /* ---------------------------------------------------------------- la lista */
    async cargar({ quieto = false } = {}) {
      const url = '/api/clientes?' + new URLSearchParams({ q: this.q, filtro: this.filtro, orden: this.orden, pagina: String(this.pagina) });
      this._escribirUrl();
      if (quieto && this.datos) {
        try { this._ponerDatos(await api(url, { unico: 'clientes', sesion: false })); } catch (e) { /* sigue lo que había */ }
        return;
      }
      const r = await this.carga.correr(() => api(url, { unico: 'clientes' }));
      if (r) this._ponerDatos(r);
    },
    _ponerDatos(r) {
      this.datos = r;
      // El programa ajusta lo que no sirve (una página que ya no existe, «Deben» sin la casilla «cartera»)
      this.pagina = r.pagina;
      this.filtro = r.filtro;
      this.orden = r.orden;
      this._escribirUrl();
      // Una guía que es de un solo cliente lo abre de una vez (una sola vez por búsqueda: si lo cierra, queda cerrado)
      const deGuia = r.por_guia || [];
      if (deGuia.length === 1 && r.q) {
        if (r.q !== this._guiaAbierta) {
          this._guiaAbierta = r.q;
          if (this.elegido !== deGuia[0]) this.elegir(deGuia[0]);
        }
      } else this._guiaAbierta = '';
    },
    porGuia(id) { return !!(this.datos && (this.datos.por_guia || []).includes(id)); },
    qEsGuia() { return pareceGuia(this.q); },
    /* La pistola leyó una guía: se busca en todos los clientes */
    async buscarGuia(codigo) {
      const c = String(codigo || '').trim().slice(0, 100);
      if (!c) return;
      clearTimeout(this._relojTexto);
      this.texto = c;
      this.q = c;
      this.filtro = 'todos';
      this.pagina = 1;
      this._guiaAbierta = '';
      this._alPrincipio();
      await this.cargar();
      const d = this.datos;
      if (d && d.q === c && (d.por_guia || []).length) Sonido.ok();
      else Sonido.error();
      // La búsqueda queda con la guía seleccionada: la próxima lectura (o lo que escriba) la reemplaza
      if (!Dialogos.abierto()) this.$nextTick(() => this.enfocarBusqueda());
    },
    /* Enter en la búsqueda: busca ya (sin esperar) y pasa a la lista; con un solo cliente, lo abre */
    async enterEnBusqueda() {
      const q = String(this.texto || '').trim().slice(0, 100);
      if (q !== this.q) {
        clearTimeout(this._relojTexto);
        this.q = q;
        this.pagina = 1;
        await this.cargar();
      }
      this.$nextTick(() => this.primeroDeLaLista());
    },
    refrescar() {
      this.cargar({ quieto: true });
      if (this.elegido && !this.editando && !this.guardandoDato) this.cargarFicha({ quieto: true });
      if (this.esAdmin && !this.rep.enviando) this.cargarRepetidos({ quieto: true });
    },
    filas() { return this.datos ? this.datos.filas : []; },
    conteo(f) {
      const c = this.datos && this.datos.conteos;
      return c && c[f] !== null && c[f] !== undefined ? numero(c[f]) : '';
    },
    elegirFiltro(f) {
      if (!FILTROS.includes(f) || (f === 'deben' && !this.conSaldos) || f === this.filtro) return;
      this.filtro = f;
      this.pagina = 1;
      this._alPrincipio();
      this.cargar();
    },
    teclaPestanas(e) {
      const lista = FILTROS.filter(f => f !== 'deben' || this.conSaldos);
      let i = lista.indexOf(this.filtro);
      if (e.key === 'ArrowRight') i = (i + 1) % lista.length;
      else if (e.key === 'ArrowLeft') i = (i - 1 + lista.length) % lista.length;
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = lista.length - 1;
      else return;
      e.preventDefault();
      this.elegirFiltro(lista[i]);
      this.$nextTick(() => { const b = document.getElementById('cl-pestana-' + lista[i]); if (b) b.focus(); });
    },
    /* El programa ordena: el nombre de la A a la Z; lo demás de mayor a menor (el último movimiento, el más reciente) */
    ordenarPor(k) {
      if (!ORDENES.includes(k) || k === this.orden) return;
      this.orden = k;
      this.pagina = 1;
      this._alPrincipio();
      this.cargar();
    },
    ordenDe(k) { return this.orden === k ? (k === 'nombre' ? 'ascending' : 'descending') : 'none'; },
    irA(n) {
      const total = this.datos ? this.datos.paginas : 1;
      const p = Math.max(1, Math.min(Math.round(n) || 1, total));
      if (p === this.pagina) return;
      this.pagina = p;
      this._alPrincipio();
      this.cargar();
    },
    _alPrincipio() { if (this.$refs.tabla) this.$refs.tabla.scrollTop = 0; },
    /* Las páginas que se muestran: la primera, la última y las vecinas de la actual (con «…» entre ellas) */
    listaPaginas() {
      const total = this.datos ? this.datos.paginas : 1;
      const p = this.pagina;
      const r = [];
      let previa = 0;
      for (let n = 1; n <= total; n++) {
        if (n === 1 || n === total || (n >= p - 1 && n <= p + 1)) {
          if (previa && n - previa > 1) r.push({ clave: 'h' + n, hueco: true });
          r.push({ clave: 'p' + n, n });
          previa = n;
        }
      }
      return r;
    },
    textoRango() {
      const d = this.datos;
      if (!d || !d.n) return '';
      if (d.paginas <= 1) return plural(d.n, 'cliente', 'clientes');
      const desde = (d.pagina - 1) * d.por_pagina + 1;
      const hasta = Math.min(d.pagina * d.por_pagina, d.n);
      return `${numero(desde)}–${numero(hasta)} de ${plural(d.n, 'cliente', 'clientes')}`;
    },
    nombreTipo(t) { return TIPOS[t] || 'Otro'; },
    tituloFila(c) {
      const partes = [c.nombre];
      if (c.movimientos) partes.push(plural(c.movimientos, 'movimiento', 'movimientos'));
      if (c.deuda) partes.push('debe ' + pesos(c.deuda));
      if (c.documentos) partes.push(plural(c.documentos, 'soporte', 'soportes'));
      if (this.porGuia(c.id)) partes.push('tiene la guía buscada');
      if (c.notas) partes.push(c.notas);
      return partes.join(' · ');
    },
    tituloVacio() {
      if (this.q && this.filtro === 'todos' && this.qEsGuia()) return `Ningún cliente tiene la guía ${this.q}`;
      if (this.q) return `Ningún cliente coincide con «${this.q}»`;
      if (this.filtro === 'deben') return 'Ningún cliente debe';
      if (this.filtro === 'sin_telefono') return 'Todos los clientes tienen teléfono';
      return 'Todavía no hay clientes';
    },
    textoVacio() {
      if (this.q && this.filtro !== 'todos') return `Se buscó solo en «${NOMBRES_FILTRO[this.filtro]}». Búsquelo en todos los clientes o revise cómo está escrito.`;
      if (this.q && this.qEsGuia()) return 'Puede ser una venta de contado, que no tiene cliente.';
      if (this.q) return 'Revise cómo está escrito o búsquelo por el documento, el teléfono o una de sus guías. Si es nuevo, créelo.';
      if (this.filtro === 'deben') return 'Nadie tiene guías por cobrar.';
      if (this.filtro === 'sin_telefono') return 'No falta ningún teléfono.';
      return 'Los clientes se crean solos cuando se vende a crédito con su nombre. También puede crearlos aquí.';
    },
    borrarTexto(e) {
      if (this.texto) { e.preventDefault(); e.stopPropagation(); this.borrarBusqueda(); }
    },
    borrarBusqueda() {
      clearTimeout(this._relojTexto);
      this.texto = '';
      if (this.q) { this.q = ''; this.pagina = 1; this.cargar(); }
      const b = document.getElementById('cl-buscar');
      if (b) b.focus();
    },
    enfocarBusqueda() {
      const b = document.getElementById('cl-buscar');
      if (b) { b.focus(); b.select(); }
    },
    primeroDeLaLista() {
      const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector('tr[data-id]');
      if (!fila) return;
      fila.focus();
      if (this.filas().length === 1) this.elegir(Number(fila.dataset.id));
    },
    teclaTabla(e) {
      if (e.key === 'Escape' && this.elegido !== null && !e.defaultPrevented) {
        e.preventDefault();
        this.cerrarDetalle();
        return;
      }
      const filas = this.$refs.cuerpo ? [...this.$refs.cuerpo.querySelectorAll('tr[data-id]')] : [];
      if (!filas.length) return;
      let i = filas.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') i = Math.min(filas.length - 1, i + 1);
      else if (e.key === 'ArrowUp') {
        if (i <= 0) { e.preventDefault(); this.enfocarBusqueda(); return; }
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
    _fila(id) { return this.datos ? this.datos.filas.find(x => x.id === id) : null; },
    _actualizarEnLista(t, extra = {}) {
      const c = t && this._fila(t.id);
      if (!c) return;
      for (const k of CAMPOS) if (k in t) c[k] = t[k];
      Object.assign(c, extra);
    },

    /* ---------------------------------------------------------------- el cliente elegido (CL6) */
    async elegir(id) {
      id = Number(id);
      if (!Number.isFinite(id) || id <= 0) return;
      if (this.elegido !== id) {
        this.elegido = id;
        this.ficha = null;
        this.editando = '';
        this.errorDato = '';
      }
      this._escribirUrl();
      // Si está en esta página de la lista, que se vea (al llegar por la dirección o por la pistola)
      this.$nextTick(() => {
        const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector(`tr[data-id="${id}"]`);
        if (fila && fila.offsetParent !== null) fila.scrollIntoView({ block: 'nearest' });
      });
      await this.cargarFicha();
    },
    async cargarFicha({ quieto = false } = {}) {
      const id = this.elegido;
      if (!id) return;
      const pedir = () => api(`/api/terceros/${id}/ficha`, { unico: 'cl-ficha', sesion: !quieto })
        .catch(e => { if (e.status === 404) return { noExiste: true }; throw e; });
      if (quieto && this.ficha) {
        try {
          const r = await pedir();
          if (this.elegido === id) this._ponerFicha(r);
        } catch (e) { /* sigue lo que había */ }
        return;
      }
      const r = await this.cargaFicha.correr(pedir);
      if (r && this.elegido === id) this._ponerFicha(r);
    },
    _ponerFicha(r) {
      this.ficha = r;
      if (r && r.tercero) this._actualizarEnLista(r.tercero, { documentos: r.documentos });
    },
    tercero() { return this.ficha && this.ficha.tercero ? this.ficha.tercero : null; },
    nombreElegido() {
      const t = this.tercero();
      if (t) return t.nombre;
      const c = this._fila(this.elegido);
      return c ? c.nombre : 'Cliente';
    },
    notaElegido() {
      const f = this.ficha;
      if (!f || !f.tercero) return '';
      const partes = [this.nombreTipo(f.tercero.tipo)];
      partes.push(f.movimientos ? plural(f.movimientos, 'movimiento', 'movimientos') : 'sin movimientos');
      return partes.join(' · ');
    },
    cerrarDetalle() {
      const id = this.elegido;
      this.elegido = null;
      this.ficha = null;
      this.editando = '';
      this.errorDato = '';
      this._escribirUrl();
      this.$nextTick(() => {
        const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector(`tr[data-id="${id}"]`);
        if (fila && fila.offsetParent !== null) fila.focus();
        else this.enfocarBusqueda();
      });
    },
    /* Escape dentro del panel (fuera de un campo, de un menú y sin diálogo) cierra el cliente */
    escDetalle(e) {
      if (e.defaultPrevented || Dialogos.abierto() || this.editando) return;
      const t = e.target;
      if (t && t.closest && t.closest('input, select, textarea, [role="menu"]')) return;
      e.preventDefault();
      this.cerrarDetalle();
    },
    textoParecidos() {
      const p = this.ficha ? this.ficha.parecidos : [];
      if (!p.length) return '';
      const nombres = juntar(p.map(x => `«${x.nombre}»`));
      const quien = this.esAdmin ? '' : ' La administradora puede unificarlos.';
      return `Se parece a ${nombres}: puede ser el mismo cliente escrito de otra forma.${quien}`;
    },
    textoDeuda() {
      const d = this.ficha && this.ficha.deuda;
      if (!d || !d.valor) return '';
      const partes = [plural(d.creditos, 'guía por cobrar', 'guías por cobrar')];
      if (d.desde) {
        const dias = Number(d.dias_mas_antiguo) || 0;
        partes.push(`la más antigua, del ${fechaCorta(d.desde)}${dias ? ` (hace ${tiempo(dias)})` : ''}`);
      }
      return partes.join(' · ');
    },
    detalleMov(m) {
      const partes = [];
      if (m.guia) partes.push(m.guia);
      else if (m.descripcion) partes.push(m.descripcion);
      else if (m.categoria) partes.push(m.categoria);
      if (m.es_credito && !m.cobrado_en && !m.anulado) partes.push('por cobrar');
      else if (m.cuenta && !m.es_credito) partes.push(m.cuenta);
      return partes.join(' · ');
    },
    textoUltimo() {
      const f = this.ficha;
      if (!f || !f.movimientos) return '';
      return f.ultimo ? `El último, del ${fechaCorta(f.ultimo)}.` : '';
    },
    textoNoBorrable() {
      const f = this.ficha;
      if (!f) return '';
      if (f.movimientos) return 'tiene movimientos';
      if (f.documentos) return 'tiene soportes';
      if (f.anulados) return 'tiene movimientos anulados';
      return f.soportes_quitados ? 'tiene soportes quitados' : '';
    },
    verSoportes() {
      const t = this.tercero();
      if (t) abrirSoportes({ tercero_id: t.id, titulo: 'Soportes de ' + t.nombre });
    },
    alCambiarSoportes(d) {
      const id = d && Number(d.tercero_id);
      if (!id) return;
      const c = this._fila(id);
      if (c && Number.isFinite(Number(d.total))) c.documentos = Number(d.total);
      if (id === this.elegido) this.cargarFicha({ quieto: true });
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
        if (this.ficha && this.ficha.tercero && this.ficha.tercero.id === r.id) this.ficha.tercero = r;
        this._actualizarEnLista(r);
        this.editando = '';
        avisar(campo === 'telefono' ? (valor ? 'Teléfono guardado' : 'Teléfono borrado') : (valor ? 'Documento guardado' : 'Documento borrado'));
        this.cargarFicha({ quieto: true });
        if (campo === 'telefono') this.cargar({ quieto: true });   // la cuenta de «Sin teléfono»
      } catch (e) {
        this.errorDato = e.message || Mensajes.inesperado;
      } finally { this.guardandoDato = false; }
    },
    propuestaReporte() {
      const r = this.ficha && this.ficha.del_reporte;
      const t = this.tercero();
      if (!r || !t || this.editando) return '';
      const partes = [];
      if (r.telefono) partes.push(`el teléfono ${r.telefono}`);
      if (r.documento) partes.push(`el documento ${r.documento}`);
      return partes.length ? partes.join(' y ') + '.' : '';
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
        if (this.ficha && this.ficha.tercero && this.ficha.tercero.id === tercero.id) this.ficha.tercero = tercero;
        this._actualizarEnLista(tercero);
        const copiados = Object.keys(r.copiados || {});
        if (copiados.length) avisar(copiados.length === 2 ? 'Teléfono y documento traídos del reporte' : (copiados[0] === 'telefono' ? 'Teléfono traído del reporte' : 'Documento traído del reporte'));
        this.cargarFicha({ quieto: true });
        this.cargar({ quieto: true });
      } catch (e) { avisarError(e); } finally { this.trayendo = false; }
    },

    /* ---------------------------------------------------------------- borrar (CL3, administración) */
    async borrar() {
      const t = this.tercero();
      if (!t || this.borrando || !(this.ficha && this.ficha.borrable)) return;
      const ok = await confirmar({
        titulo: `¿Borrar a «${t.nombre}»?`,
        mensaje: 'No tiene movimientos ni soportes: sale de la lista de clientes.',
        detalle: 'No se puede deshacer. Si vuelve a venderle, el cliente se crea otra vez.',
        boton: 'Borrar cliente', peligro: true,
      });
      if (!ok) return;
      this.borrando = true;
      try {
        const r = await api('/api/terceros/' + t.id, { method: 'DELETE' });
        avisar(`Se borró «${r.borrado}»`);
        this.elegido = null;
        this.ficha = null;
        this._escribirUrl();
        await this.cargar({ quieto: true });
        if (this.esAdmin) this.cargarRepetidos({ quieto: true });
        this.enfocarBusqueda();
      } catch (e) {
        avisarError(e);
        this.cargarFicha({ quieto: true });
      } finally { this.borrando = false; }
    },

    /* ---------------------------------------------------------------- nuevo cliente y editar datos */
    abrirNuevo(nombre = '') {
      this.ed = { ...edVacio(), nombre: String(nombre || '').slice(0, 120) };
      this.parecidosNuevo = [];
      this._edInicial = this._firmaEd();
      this.edAbierto = true;
    },
    abrirEditar() {
      const t = this.tercero();
      if (!t) return;
      this.ed = { ...edVacio(), id: t.id, nombre: t.nombre || '', tipo: t.tipo || 'cliente', documento: t.documento || '',
        telefono: t.telefono || '', correo: t.correo || '', direccion: t.direccion || '', notas: t.notas || '', nombreAntes: t.nombre };
      this.parecidosNuevo = [];
      this._edInicial = this._firmaEd();
      this.edAbierto = true;
    },
    _firmaEd() { return JSON.stringify(CAMPOS.map(k => String(this.ed[k] ?? '').trim())); },
    edCambios() { return this.edAbierto && !this.ed.enviando && this._firmaEd() !== this._edInicial; },
    /* Al crear: los clientes que ya existen con un nombre parecido (para no crear otro repetido) */
    _buscarParecidos() {
      clearTimeout(this._relojParecidos);
      if (this.ed.errorCampo === 'nombre') { this.ed.error = ''; this.ed.errorCampo = ''; }
      const q = String(this.ed.nombre || '').trim();
      if (this.ed.id || !this.edAbierto || q.length < 3) { this.parecidosNuevo = []; return; }
      this._relojParecidos = setTimeout(async () => {
        try {
          const r = await api('/api/terceros/buscar?q=' + encodeURIComponent(q), { unico: 'cl-parecidos', sesion: false });
          if (String(this.ed.nombre || '').trim() === q && !this.ed.id) this.parecidosNuevo = (Array.isArray(r) ? r : []).slice(0, 3);
        } catch (e) { /* es solo una ayuda */ }
      }, 300);
    },
    async abrirExistente(id) {
      this._edInicial = this._firmaEd();   // no pregunta si descarta: la persona eligió el que ya existe
      this.edAbierto = false;
      await this.elegir(id);
    },
    async guardarEdicion() {
      if (this.ed.enviando) return;
      const body = {};
      for (const k of CAMPOS) body[k] = String(this.ed[k] ?? '').trim();
      this.ed.error = '';
      this.ed.errorCampo = '';
      if (!body.nombre) { this._errorEd('Escriba el nombre.', 'nombre'); return; }
      if (body.correo && !CORREO.test(body.correo)) { this._errorEd('Escriba un correo válido, por ejemplo nombre@dominio.com.', 'correo'); return; }
      const nuevo = !this.ed.id;
      this.ed.enviando = true;
      try {
        const r = await api(nuevo ? '/api/terceros' : '/api/terceros/' + this.ed.id, { method: nuevo ? 'POST' : 'PUT', body });
        this._edInicial = this._firmaEd();
        this.edAbierto = false;
        avisar(nuevo ? `Cliente «${r.nombre}» creado` : 'Datos guardados');
        if (nuevo) {
          this.nuevoId = r.id;
          setTimeout(() => { if (this.nuevoId === r.id) this.nuevoId = null; }, 2500);
          await this.cargar({ quieto: true });
          await this.elegir(r.id);
          this.$nextTick(() => {
            const fila = this.$refs.cuerpo && this.$refs.cuerpo.querySelector(`tr[data-id="${r.id}"]`);
            if (fila) fila.scrollIntoView({ block: 'nearest' });
          });
        } else {
          this._actualizarEnLista(r);
          if (this.ficha && this.ficha.tercero && this.ficha.tercero.id === r.id) this.ficha.tercero = r;
          this.cargar({ quieto: true });
          this.cargarFicha({ quieto: true });
        }
        if (this.esAdmin) this.cargarRepetidos({ quieto: true });
      } catch (e) {
        if (e.status === 400 || e.status === 422) this._errorEd(e.message, /nombre/i.test(e.message) ? 'nombre' : /correo/i.test(e.message) ? 'correo' : '');
        else avisarError(e);
      } finally { this.ed.enviando = false; }
    },
    _errorEd(mensaje, campo) {
      this.ed.error = mensaje;
      this.ed.errorCampo = campo;
      const id = campo === 'nombre' ? 'cl-ed-nombre' : campo === 'correo' ? 'cl-ed-correo' : '';
      if (id) this.$nextTick(() => { const el = document.getElementById(id); if (el) el.focus(); });
    },

    /* Cierre de los cuadros: con un doble clic en el botón que los abre («Nuevo cliente», «Posibles repetidos»,
       «Revisar»), el segundo clic cae en el fondo o en la equis del cuadro (la de «Posibles repetidos» queda justo
       encima del botón) y lo cerraba en el acto, o dejaba el foco afuera. Un clic así en el primer medio segundo no
       cierra; después, sí; Esc, siempre (pedido CA-P7 al núcleo para todos los cuadros). */
    cierreSinDobleClic(cual) {
      return como => {
        const r = Dialogos.arriba();
        if (como !== 'escape' && r && performance.now() - r.abiertoEn < 500) return;
        this[cual] = false;
      };
    },

    /* ---------------------------------------------------------------- posibles repetidos (CL2, administración) */
    async abrirRepetidos() {
      if (!this.esAdmin) return;
      this.repAbierto = true;
      await this.cargarRepetidos({ quieto: !!this.rep.datos });
    },
    async cargarRepetidos({ quieto = false } = {}) {
      if (!this.esAdmin) return;
      const pedir = () => api('/api/terceros/parecidos', { unico: 'cl-repetidos', sesion: !quieto });
      let r;
      if (quieto) {
        try { r = await pedir(); } catch (e) { return; }
      } else r = await this.rep.carga.correr(pedir);
      if (!r) return;
      for (const g of r) g.clave = claveGrupo(g.clientes.map(c => c.id));
      this.rep.datos = r;
      this._contarRepetidos();
    },
    _contarRepetidos() { Alpine.store('clientes').repetidos = this.gruposVisibles().length; },
    gruposVisibles() {
      const d = this.rep.datos;
      return d ? d.filter(g => !this.rep.ocultos[g.clave]) : [];
    },
    nOcultos() { return this.rep.datos ? this.rep.datos.filter(g => this.rep.ocultos[g.clave]).length : 0; },
    notaRepetidos() {
      if (!this.rep.datos) return '';
      const k = this.gruposVisibles().length;
      return k ? plural(k, 'grupo por revisar', 'grupos por revisar') : 'Nada por revisar';
    },
    conservarDe(gr) { return this.rep.conservar[gr.clave] ?? gr.conservar_id; },
    nombreConservar(gr) {
      const c = gr.clientes.find(x => x.id === this.conservarDe(gr));
      return c ? c.nombre : '';
    },
    noSonElMismo(gr) {
      const i = this._indiceGrupo(gr);
      this.rep.ocultos = { ...this.rep.ocultos, [gr.clave]: true };
      guardarDistintos(Object.keys(this.rep.ocultos));
      this._contarRepetidos();
      this.$nextTick(() => this._enfocarGrupo(i));
    },
    _indiceGrupo(gr) { return this.gruposVisibles().findIndex(g => g.clave === gr.clave); },
    /* Después de unificar o apartar un grupo, el foco pasa al grupo que quedó en su lugar (no se pierde el sitio) */
    _enfocarGrupo(i) {
      const grupos = [...document.querySelectorAll('.cl-rep .cl-grupo')];
      if (!grupos.length) return;
      const g = grupos[Math.max(0, Math.min(i, grupos.length - 1))];
      const b = g.querySelector('.cl-grupo-pie .btn:not([disabled])');
      if (!b) return;
      b.focus({ preventScroll: true });
      g.scrollIntoView({ block: 'nearest' });
    },
    mostrarOcultos() {
      this.rep.ocultos = {};
      guardarDistintos([]);
      this._contarRepetidos();
    },
    async unificarGrupo(gr) {
      if (this.rep.enviando) return;
      const i = this._indiceGrupo(gr);
      this.rep.enviando = gr.clave;
      let hecho = false;
      try {
        hecho = await this._unificar(gr.clientes, this.conservarDe(gr));
        if (hecho) delete this.rep.conservar[gr.clave];
      } finally { this.rep.enviando = null; }
      if (hecho) this.$nextTick(() => this._enfocarGrupo(i));
    },

    /* ---------------------------------------------------------------- unificar con otro nombre (CL7, SER-16) */
    async abrirUnificar(conParecidos) {
      const f = this.ficha;
      const t = this.tercero();
      if (!this.esAdmin || !t) return;
      const base = { id: t.id, nombre: t.nombre, movimientos: f.movimientos, deuda: f.deuda ? f.deuda.valor : 0 };
      const grupo = [base];
      if (conParecidos) for (const p of f.parecidos || []) grupo.push({ id: p.id, nombre: p.nombre, movimientos: p.movimientos, deuda: p.deuda || 0 });
      this.uni = { base: t.id, grupo, conservar: null, q: '', resultados: [], buscando: false, enviando: false };
      this._proponerConservar();
      this.uniAbierto = true;
    },
    /* Se propone conservar el de más movimientos (y, si empatan, el que más debe) */
    _proponerConservar() {
      const g = this.uni.grupo;
      if (!g.length) { this.uni.conservar = null; return; }
      const mejor = [...g].sort((a, b) => (b.movimientos - a.movimientos) || ((b.deuda || 0) - (a.deuda || 0)))[0];
      this.uni.conservar = mejor.id;
    },
    _buscarParaUnificar(v) {
      clearTimeout(this._relojUni);
      const q = String(v || '').trim();
      if (q.length < 2 || !this.uniAbierto) { this.uni.resultados = []; this.uni.buscando = false; return; }
      this.uni.buscando = true;
      this._relojUni = setTimeout(async () => {
        try {
          const r = await api('/api/clientes?' + new URLSearchParams({ q, por_pagina: '10' }), { unico: 'cl-unificar', sesion: false });
          if (String(this.uni.q || '').trim() !== q) return;
          const ya = new Set(this.uni.grupo.map(c => c.id));
          this.uni.resultados = r.filas.filter(c => !ya.has(c.id)).slice(0, 6);
        } catch (e) {
          if (!e.viejo) this.uni.resultados = [];
        } finally { if (String(this.uni.q || '').trim() === q) this.uni.buscando = false; }
      }, 250);
    },
    notaBusquedaUnificar() {
      const q = String(this.uni.q || '').trim();
      if (q.length < 2) return 'Los nombres que encuentre se agregan arriba.';
      if (this.uni.buscando) return 'Buscando…';
      return `Ningún otro cliente coincide con «${q}».`;
    },
    agregarAUnificar(c) {
      if (this.uni.grupo.some(x => x.id === c.id)) return;
      this.uni.grupo = [...this.uni.grupo, { id: c.id, nombre: c.nombre, movimientos: c.movimientos || 0, deuda: c.deuda || 0 }];
      this.uni.q = '';
      this.uni.resultados = [];
      this._proponerConservar();
      this.$nextTick(() => { const b = document.getElementById('cl-uni-q'); if (b) b.focus(); });
    },
    agregarPrimero() { if (this.uni.resultados.length) this.agregarAUnificar(this.uni.resultados[0]); },
    quitarDeUnificar(id) {
      if (id === this.uni.base) return;
      this.uni.grupo = this.uni.grupo.filter(c => c.id !== id);
      this._proponerConservar();
    },
    textoBotonUnificar() {
      if (this.uni.grupo.length < 2) return 'Unificar';
      const c = this.uni.grupo.find(x => x.id === this.uni.conservar);
      return c ? `Unificar en «${c.nombre}»` : 'Unificar';
    },
    async unificarManual() {
      if (this.uni.enviando || this.uni.grupo.length < 2) return;
      this.uni.enviando = true;
      try {
        const hecho = await this._unificar(this.uni.grupo, this.uni.conservar);
        if (hecho) this.uniAbierto = false;
      } finally { this.uni.enviando = false; }
    },
    /* Confirma diciendo cómo queda (CL7), unifica y avisa qué pasó (SER-16: no se pierde teléfono, documento, notas ni
       soportes). true si se unificó. */
    async _unificar(clientes, conservarId) {
      const queda = clientes.find(c => c.id === conservarId);
      const otros = clientes.filter(c => c.id !== conservarId);
      if (!queda || !otros.length) return false;
      const movimientos = clientes.reduce((t, c) => t + (Number(c.movimientos) || 0), 0);
      const deuda = clientes.reduce((t, c) => t + (Number(c.deuda) || 0), 0);
      const nombres = juntar(otros.map(c => `«${c.nombre}»`));
      const ok = await confirmar({
        titulo: `¿Unificar en «${queda.nombre}»?`,
        mensaje: `Quedará «${queda.nombre}» con ${plural(movimientos, 'movimiento', 'movimientos')}`
          + (this.conSaldos && deuda ? ` y ${pesos(deuda)} por cobrar` : '')
          + `; ${otros.length === 1 ? 'se elimina' : 'se eliminan'} ${nombres}.`,
        detalle: 'Sus soportes pasan a ese nombre y se copian el teléfono, el documento y las notas que le falten; '
          + 'un teléfono o documento distinto queda anotado en las notas. No se puede deshacer.',
        boton: 'Unificar', peligro: true,
      });
      if (!ok) return false;
      try {
        const r = await api('/api/terceros/unificar', { method: 'POST', body: { conservar_id: queda.id, eliminar_ids: otros.map(c => c.id) } });
        const copiados = Object.keys(r.copiados || {}).map(k => COPIADOS[k] || k);
        const partes = [`${plural(r.movimientos_actualizados, 'movimiento pasó', 'movimientos pasaron')} a este cliente`];
        if (r.documentos) partes.push(`${plural(r.documentos, 'soporte', 'soportes')} también`);
        if (copiados.length) partes.push(`se ${copiados.length === 1 && !copiados[0].startsWith('las') ? 'copió' : 'copiaron'} ${juntar(copiados)}`);
        avisar(`Unificados en «${r.tercero.nombre}»`, { detalle: partes.join('; ') + '.', ms: 9000 });
        const ids = otros.map(c => c.id);
        if (this.elegido && ids.includes(this.elegido)) await this.elegir(queda.id);
        else if (this.elegido === queda.id) this.cargarFicha({ quieto: true });
        await Promise.all([this.cargar({ quieto: true }), this.cargarRepetidos({ quieto: true })]);
        return true;
      } catch (e) {
        avisarError(e);
        // 409: otra pestaña ya los unificó o se borraron; la lista también se pone al día
        if (e.status === 409) this.cargar({ quieto: true });
        this.cargarRepetidos({ quieto: true });
        return false;
      }
    },
  }));
});
