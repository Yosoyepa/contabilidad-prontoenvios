/* Configuración · Historial de cambios (F13, CF8): lo que cada persona hizo en el programa, contado en frases, lo más
   reciente primero. Filtros por persona, fechas, tema y «Solo cambios delicados» (quedan en la dirección: G15), «Ver
   más» de 100 en 100 y «Exportar a Excel» con los mismos filtros. Plantilla: config/_historial.html.
   Datos: GET /api/historial y /api/historial/excel (app/web/historial.py, solo la administradora). */
'use strict';

document.addEventListener('alpine:init', () => {
  const FILTROS = { persona: '', desde: '', hasta: '', tema: '', delicados: false };


  Alpine.data('historialConfig', () => ({
    carga: estadoCarga(),
    items: [], pagina: 1, hayMas: false, personas: [], temas: [],
    persona: '', desde: '', hasta: '', tema: '', delicados: false,
    masCargando: false, errorMas: '',
    _espera: null, _quitarFoco: null,

    init() {
      urlEstado.sincronizar(this, FILTROS);
      for (const k of Object.keys(FILTROS)) this.$watch(k, () => this.programar());
      this.cargar();
      // Al volver a la ventana, lo nuevo aparece arriba (si no está viendo páginas de más abajo)
      this._quitarFoco = alRecuperarFoco(() => (this.pagina === 1 && !this.carga.error ? this.cargar() : null), 60);
    },
    destroy() {
      clearTimeout(this._espera);
      if (this._quitarFoco) this._quitarFoco();
    },

    // ---- filtros
    errorFechas() {
      return this.desde && this.hasta && this.desde > this.hasta
        ? 'La fecha «desde» es posterior a la fecha «hasta».' : '';
    },
    textoErrorFechas() {
      if (!this.errorFechas()) return '';
      return 'La fecha «desde» (' + fechaBreve(this.desde) + ') es posterior a la fecha «hasta» (' + fechaBreve(this.hasta)
        + '). Corrija una de las dos.';
    },
    hayFiltros() {
      return this.persona !== '' || !!this.desde || !!this.hasta || this.tema !== '' || this.delicados;
    },
    quitarFiltros() {
      Object.assign(this, { ...FILTROS });
    },
    /** Varios filtros cambian juntos (Quitar filtros): una sola carga. */
    programar() {
      clearTimeout(this._espera);
      this._espera = setTimeout(() => this.cargar(), 60);
    },
    parametros(pagina) {
      const p = new URLSearchParams();
      if (this.persona !== '' && this.persona !== null) p.set('usuario_id', this.persona);
      if (this.desde) p.set('desde', this.desde);
      if (this.hasta) p.set('hasta', this.hasta);
      if (this.tema) p.set('tema', this.tema);
      if (this.delicados) p.set('delicados', 'true');
      if (pagina > 1) p.set('pagina', String(pagina));
      return p.toString();
    },
    url(pagina) {
      const q = this.parametros(pagina);
      return '/api/historial' + (q ? '?' + q : '');
    },

    // ---- carga
    async cargar() {
      clearTimeout(this._espera);
      if (this.errorFechas()) {
        // Con las fechas al revés no se pide la lista; sí las personas y los temas de los filtros, si faltan
        if (!this.personas.length) {
          api('/api/historial', { unico: 'historial-listas' })
            .then(r => { this.personas = r.personas || []; this.temas = r.temas || []; })
            .catch(() => {});
        }
        return;
      }
      this.errorMas = '';
      const r = await this.carga.correr(() => api(this.url(1), { unico: 'historial' }), { vacio: x => !x.items.length });
      if (!r) return;
      this.items = r.items;
      this.pagina = r.pagina;
      this.hayMas = r.hay_mas;
      this.personas = r.personas || [];
      this.temas = r.temas || [];
    },
    async verMas() {
      if (this.masCargando || !this.hayMas) return;
      this.masCargando = true;
      this.errorMas = '';
      try {
        const r = await api(this.url(this.pagina + 1), { unico: 'historial' });
        // Si mientras tanto alguien hizo algo, la página corre un renglón: no se repite
        const vistos = new Set(this.items.map(i => i.id));
        this.items = this.items.concat(r.items.filter(i => !vistos.has(i.id)));
        this.pagina = r.pagina;
        this.hayMas = r.hay_mas;
      } catch (e) {
        if (!e.viejo) this.errorMas = e.message || Mensajes.inesperado;
        if (e.sesion) avisarError(e);
      } finally {
        this.masCargando = false;
      }
    },
    exportar() {
      if (this.errorFechas()) return;
      const q = this.parametros(1);
      descargar('/api/historial/excel' + (q ? '?' + q : ''), 'historial-de-cambios-' + hoyISO() + '.xlsx');
    },

    // ---- lo que se ve
    nuevoDia(n) {
      return n === 0 || !this.items[n - 1] || this.items[n - 1].fecha !== this.items[n].fecha;
    },
    textoDia(fecha) {
      const hoy = hoyISO();
      if (fecha === hoy) return 'Hoy';
      if (fecha === sumarDias(hoy, -1)) return 'Ayer';
      return fechaBreve(fecha);
    },
    nombrePersona(p) {
      return p.nombre + (p.activo ? '' : ' (inactivo)');
    },
    textoCuantos() {
      const n = this.items.length;
      if (this.hayMas) return 'Se ven los ' + numero(n) + ' cambios más recientes' + (this.hayFiltros() ? ' con esos filtros.' : '.');
      if (n === 1) return 'Es el único cambio' + (this.hayFiltros() ? ' con esos filtros.' : '.');
      return 'Son todos: ' + plural(n, 'cambio', 'cambios') + (this.hayFiltros() ? ' con esos filtros.' : '.');
    },
    vacioTitulo() {
      if (!this.hayFiltros()) return 'Todavía no hay cambios';
      return this.delicados && !this.persona && !this.desde && !this.hasta && !this.tema
        ? 'No hay cambios delicados' : 'No hay cambios con esos filtros';
    },
    vacioTexto() {
      if (!this.hayFiltros()) return 'Aquí va quedando lo que cada persona hace en el programa.';
      if (this.desde || this.hasta) return 'Pruebe con otras fechas o quite los filtros.';
      return 'Pruebe con otros filtros o quítelos para ver todo.';
    },
  }));
});
