/* =====================================================================================================================
   Clasificar gastos (F09). Plantilla: templates/clasificar.html. Se carga en el bloque «scripts», antes de Alpine:
   registra el componente clasificar en alpine:init.

   Dos modos, según la dirección:
     grupos (por defecto)  GET /api/gastos/grupos?desde&hasta&categoria → grupos de mayor a menor dinero. Al elegir uno
                           se proponen la categoría (la de una palabra clave que ya existe), «Pagado a» (si todos los
                           que tienen a alguien tienen al mismo) y «Recordar» con la palabra del grupo.
                           «Clasificar» (Ctrl+Enter): POST /api/gastos/clasificar y pasa al grupo siguiente; el aviso
                           trae «Deshacer» (POST /api/gastos/deshacer {lote}).
     ?regla=<id>           GET /api/reglas/{id}/coincidencias → los gastos anteriores con esa palabra clave que están en
                           otra categoría; «Aplicar también a esos»: POST /api/reglas/{id}/aplicar {ids}.
   Filtros en la dirección (urlEstado): desde, hasta, categoria (sin | todas | id) y todo=1 (todas las fechas). Sin
   fechas ni «todo», el mes en curso hasta hoy (el enlace del pendiente trae las fechas puestas).

   Teclado en la lista de grupos: ↑ ↓ cambian de grupo, Inicio y Fin, Enter va a la categoría. Ctrl+Enter clasifica.
   Escucha movimiento-guardado (un gasto abierto desde aquí con el editor) y sesion-renovada: vuelve a pedir la lista.
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  const primeroDelMes = iso => iso.slice(0, 8) + '01';
  const finDeMes = iso => sumarDias(sumarDias(primeroDelMes(iso), 32).slice(0, 8) + '01', -1);
  const ACUMULADO_PRINCIPAL = 80;

  Alpine.data('clasificar', () => ({
    modo: '',                       // grupos | regla
    categorias: [],                 // de gastos, activas (la plantilla las trae en #cl-categorias)
    desde: '', hasta: '', categoria: 'sin', todo: false,
    datos: null,                    // respuesta de /api/gastos/grupos
    carga: estadoCarga(),
    elegido: 0,
    marcados: {},                   // {movimiento_id: true|false}
    form: { categoria_id: '', tercero_nombre: '', tercero_tipo: 'proveedor', recordar: false, patron: '' },
    error: { campo: '', texto: '' },
    guardando: false,
    reglaId: 0,
    coinc: null,                    // respuesta de /api/reglas/{id}/coincidencias
    _reloj: null,

    init() {
      try {
        this.categorias = JSON.parse(document.getElementById('cl-categorias').textContent || '[]');
      } catch (e) { this.categorias = []; }
      const u = urlEstado.leer({ desde: '', hasta: '', categoria: 'sin', todo: false, regla: 0 });
      if (u.regla) {
        this.modo = 'regla';
        this.reglaId = u.regla;
        this.cargar();
        return;
      }
      this.modo = 'grupos';
      Object.assign(this, { desde: u.desde, hasta: u.hasta, categoria: u.categoria || 'sin', todo: u.todo });
      if (!this.desde && !this.hasta && !this.todo) {
        const hoy = hoyISO();
        this.desde = primeroDelMes(hoy);
        this.hasta = hoy;
      }
      Alpine.effect(() => {
        urlEstado.escribir({ desde: this.desde, hasta: this.hasta, categoria: this.categoria, todo: this.todo },
          { categoria: 'sin', todo: false });
      });
      this.$watch('desde', () => this._programar());
      this.$watch('hasta', () => this._programar());
      this.$watch('categoria', () => this._programar());
      this.cargar();
    },

    _programar() {
      clearTimeout(this._reloj);
      this._reloj = setTimeout(() => this.cargar(), 0);
    },

    recargar() { return this.cargar(); },

    async cargar() {
      if (this.modo === 'regla') return this._cargarRegla();
      if (this.desde && this.hasta && this.desde > this.hasta) {
        this.carga.error = 'La fecha inicial es posterior a la final. Revise las fechas.';
        return;
      }
      this.todo = !this.desde && !this.hasta;
      const p = new URLSearchParams();
      if (this.desde) p.set('desde', this.desde);
      if (this.hasta) p.set('hasta', this.hasta);
      p.set('categoria', this.categoria);
      const clave = this.grupo() ? this.grupo().clave : null;
      const r = await this.carga.correr(() => api('/api/gastos/grupos?' + p.toString(), { unico: 'cl-grupos' }));
      if (!r) return;
      this.datos = r;
      let i = clave === null ? 0 : r.grupos.findIndex(g => g.clave === clave);
      if (i < 0) i = Math.min(this.elegido, r.grupos.length - 1);
      this._poner(Math.max(0, i));
    },

    async _cargarRegla() {
      const r = await this.carga.correr(() => api(`/api/reglas/${this.reglaId}/coincidencias`, { unico: 'cl-regla' }));
      if (!r) return;
      this.coinc = r;
      this.marcados = Object.fromEntries(r.filas.map(f => [f.id, !f.revisada]));
    },

    // -------------------------------------------------------------------------------------------- fechas
    rango() {
      const hoy = hoyISO();
      if (!this.desde && !this.hasta) return 'todo';
      if (this.desde === primeroDelMes(hoy) && this.hasta === hoy) return 'mes';
      const anterior = primeroDelMes(sumarDias(primeroDelMes(hoy), -1));
      if (this.desde === anterior && this.hasta === finDeMes(anterior)) return 'anterior';
      if (this.desde === hoy.slice(0, 4) + '-01-01' && this.hasta === hoy) return 'anio';
      return '';
    },

    ponerRango(v) {
      const hoy = hoyISO();
      if (v === 'mes') { this.desde = primeroDelMes(hoy); this.hasta = hoy; }
      else if (v === 'anterior') {
        const anterior = primeroDelMes(sumarDias(primeroDelMes(hoy), -1));
        this.desde = anterior;
        this.hasta = finDeMes(anterior);
      } else if (v === 'anio') { this.desde = hoy.slice(0, 4) + '-01-01'; this.hasta = hoy; }
      else { this.desde = ''; this.hasta = ''; }
    },

    _periodo() {
      const r = this.rango();
      const hoy = hoyISO();
      if (r === 'todo') return 'en todas las fechas';
      if (r === 'mes') return 'este mes';
      if (r === 'anterior') return `en ${nombreMes(Number(this.desde.slice(5, 7)))}`;
      if (r === 'anio') return `en ${hoy.slice(0, 4)}`;
      if (this.desde && this.hasta) return `del ${fechaCorta(this.desde)} al ${fechaCorta(this.hasta)}`;
      if (this.desde) return `desde el ${fechaCorta(this.desde)}`;
      return `hasta el ${fechaCorta(this.hasta)}`;
    },

    // -------------------------------------------------------------------------------------------- resumen
    _que() {
      if (this.categoria === 'sin') return 'sin clasificar';
      if (this.categoria === 'todas') return '';
      const n = this.nombreCategoria(this.categoria);
      return n ? `en «${n}»` : '';
    },

    resumen() {
      const d = this.datos;
      if (!d || !d.n) return '';
      const que = this._que();
      return `${plural(d.n, 'gasto', 'gastos')}${que ? ' ' + que : ''} ${this._periodo()} por ${pesos(d.total)}, `
        + `en ${plural(d.n_grupos, 'grupo', 'grupos')} con la misma descripción.`;
    },

    /* «Los 3 primeros grupos son el 82 % del dinero»: por dónde empezar */
    pareto() {
      const d = this.datos;
      if (!d || d.n_grupos < 4) return '';
      const i = d.grupos.findIndex(g => g.acumulado >= ACUMULADO_PRINCIPAL);
      if (i < 0 || i + 1 >= d.n_grupos) return '';
      const n = i + 1;
      return `${n === 1 ? 'El primer grupo es' : `Los ${numero(n)} primeros grupos son`} el `
        + `${numero(Math.round(d.grupos[i].acumulado))} % del dinero: empiece por ${n === 1 ? 'él' : 'ellos'}.`;
    },

    textoCerrados(c) {
      const meses = (c.meses || []).join(', ');
      return `${plural(c.n, 'gasto', 'gastos')} por ${pesos(c.total)} de ${c.meses && c.meses.length === 1 ? 'un mes cerrado' : 'meses cerrados'}`
        + `${meses ? ' (' + meses + ')' : ''} no se ${c.n === 1 ? 'muestra' : 'muestran'}: un mes cerrado no se cambia.`;
    },

    tituloVacio() {
      if (this.categoria === 'sin') return `No hay gastos sin clasificar ${this._periodo()}`;
      return `No hay gastos ${this._que() ? this._que() + ' ' : ''}${this._periodo()}`;
    },
    textoVacio() {
      return this.categoria === 'sin'
        ? 'Cada gasto tiene su categoría. Los gastos nuevos que lleguen a «Otros gastos» aparecerán aquí.'
        : 'Pruebe con otras fechas.';
    },

    nombreCategoria(id) {
      const c = this.categorias.find(x => String(x.id) === String(id));
      return c ? c.nombre : '';
    },

    // -------------------------------------------------------------------------------------------- grupos
    grupo() { return this.datos && this.datos.grupos[this.elegido] ? this.datos.grupos[this.elegido] : null; },

    notaGrupo(g) {
      const fechas = g.desde === g.hasta ? fechaBreve(g.desde) : `${fechaBreve(g.desde)} – ${fechaBreve(g.hasta)}`;
      return `${plural(g.n, 'gasto', 'gastos')} · ${fechas}`;
    },

    subtituloGrupo() {
      const g = this.grupo();
      if (!g) return '';
      const fechas = g.desde === g.hasta ? `el ${fechaCorta(g.desde)}` : `del ${fechaCorta(g.desde)} al ${fechaCorta(g.hasta)}`;
      return `${plural(g.n, 'gasto', 'gastos')} ${fechas} · ${numero(g.porcentaje)} % del dinero`;
    },

    hoyEn() {
      const g = this.grupo();
      if (!g || !g.categorias.length) return '';
      const partes = g.categorias.map(c => `«${c.nombre}» (${numero(c.n)})`);
      const lista = partes.length > 1 ? partes.slice(0, -1).join(', ') + ' y ' + partes[partes.length - 1] : partes[0];
      return `Hoy ${g.n === 1 ? 'está' : 'están'} en ${lista}.`;
    },

    ayudaCategoria() {
      const g = this.grupo();
      if (g && g.sugerida && String(g.sugerida) === String(this.form.categoria_id)) {
        return 'Propuesta por una palabra clave que ya existe.';
      }
      return 'Se pone a los gastos marcados abajo.';
    },

    textoFila(f) {
      return [f.descripcion || 'Sin descripción', f.tercero, f.comprobante ? 'recibo ' + f.comprobante : '']
        .filter(Boolean).join(' · ');
    },

    elegir(i) { this._poner(i); this.$nextTick(() => this._enfocarGrupo()); },

    _poner(i) {
      this.elegido = i;
      const g = this.grupo();
      this.error = { campo: '', texto: '' };
      if (!g) { this.marcados = {}; return; }
      const actuales = g.categorias.filter(c => c.id);
      let categoria = g.sugerida ? String(g.sugerida) : '';
      if (!categoria && this.categoria !== 'sin' && actuales.length === 1) categoria = String(actuales[0].id);
      this.form = {
        categoria_id: categoria,
        tercero_nombre: g.terceros.length === 1 ? g.terceros[0].nombre : '',
        tercero_tipo: 'proveedor',
        recordar: !!g.patron && g.n >= 2,
        patron: g.patron || '',
      };
      this.marcados = Object.fromEntries(g.filas.map(f => [f.id, true]));
    },

    _enfocarGrupo() {
      const el = document.getElementById('cl-grupo-' + this.elegido);
      if (el) { el.focus(); el.scrollIntoView({ block: 'nearest' }); }
    },

    teclaLista(e) {
      const n = this.datos ? this.datos.grupos.length : 0;
      if (!n) return;
      let i = this.elegido;
      if (e.key === 'ArrowDown') i = Math.min(n - 1, i + 1);
      else if (e.key === 'ArrowUp') i = Math.max(0, i - 1);
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = n - 1;
      else if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        this.$nextTick(() => this.$refs.categoria && this.$refs.categoria.focus());
        return;
      } else return;
      e.preventDefault();
      if (i !== this.elegido) this.elegir(i);
    },

    posicion() {
      const n = this.datos ? this.datos.grupos.length : 0;
      return n ? `Grupo ${numero(this.elegido + 1)} de ${numero(n)}` : '';
    },

    saltar() {
      const n = this.datos ? this.datos.grupos.length : 0;
      if (n > 1) this.elegir((this.elegido + 1) % n);
    },

    // -------------------------------------------------------------------------------------- marcar filas
    _filas() {
      if (this.modo === 'regla') return this.coinc ? this.coinc.filas : [];
      const g = this.grupo();
      return g ? g.filas : [];
    },
    _ids() { return this._filas().filter(f => this.marcados[f.id]).map(f => f.id); },
    cuantosMarcados() { return this._ids().length; },
    todasMarcadas() { const f = this._filas(); return f.length > 0 && f.every(x => this.marcados[x.id]); },
    algunasMarcadas() { const n = this.cuantosMarcados(); return n > 0 && n < this._filas().length; },
    marcarTodas(v) { for (const f of this._filas()) this.marcados[f.id] = !!v; },
    totalMarcado() { return this._filas().filter(f => this.marcados[f.id]).reduce((a, f) => a + f.valor, 0); },

    resumenMarcados() {
      const total = this._filas().length;
      const n = this.cuantosMarcados();
      if (!total) return '';
      if (n === total) return `${n === 1 ? 'Marcado' : 'Marcados'} ${n === 1 ? 'el único' : 'los ' + numero(n)} · ${pesos(this.totalMarcado())}`;
      return `${numero(n)} de ${numero(total)} marcados · ${pesos(this.totalMarcado())}`;
    },

    textoAplicar() {
      const n = this.cuantosMarcados();
      return n ? `Clasificar ${plural(n, 'gasto', 'gastos')}` : 'Clasificar';
    },

    abrirMovimiento(f) { editarMovimiento({ id: f.id, fecha: f.fecha, valor: f.valor, descripcion: f.descripcion }); },

    // ----------------------------------------------------------------------------------------- clasificar
    async aplicar() {
      if (this.guardando) return;
      const g = this.grupo();
      if (!g) return;
      const ids = this._ids();
      if (!this.form.categoria_id) {
        this.error = { campo: 'categoria', texto: 'Elija la categoría para estos gastos.' };
        this.$refs.categoria && this.$refs.categoria.focus();
        return;
      }
      if (!ids.length) { this.error = { campo: '', texto: 'Marque al menos un gasto del grupo.' }; return; }
      const recordar = this.form.recordar && !!g.patron;
      const patron = this.form.patron.trim();
      if (recordar && patron.length < 3) {
        this.error = { campo: 'patron', texto: 'Escriba una palabra clave de al menos 3 letras, o quite «Recordar».' };
        return;
      }
      const nombre = this.form.tercero_nombre.trim();
      this.guardando = true;
      this.error = { campo: '', texto: '' };
      try {
        const r = await api('/api/gastos/clasificar', { method: 'POST', body: {
          ids, categoria_id: Number(this.form.categoria_id), tercero_nombre: nombre || null,
          tercero_tipo: nombre ? this.form.tercero_tipo : null, recordar, patron: recordar ? patron : null,
        } });
        const detalle = [r.tercero ? `Pagado a ${r.tercero}.` : '',
          r.regla_creada ? `Los próximos con «${patron}» irán solos a «${r.categoria}».` : ''].filter(Boolean).join(' ');
        avisar(`${plural(r.n, 'gasto pasó', 'gastos pasaron')} a «${r.categoria}»`, {
          detalle, accion: { texto: 'Deshacer', fn: () => this.deshacer(r.lote) },
        });
        const siguiente = this.categoria === 'sin' ? this.elegido : this.elegido + 1;
        await this._recargarEn(siguiente);
        this.$nextTick(() => {
          if (this.grupo() && this.$refs.categoria) this.$refs.categoria.focus();
        });
      } catch (e) {
        if (e.sesion || e.viejo) { avisarError(e); return; }
        const texto = e.message || Mensajes.inesperado;
        this.error = { campo: /palabra/i.test(texto) ? 'patron' : '', texto };
      } finally {
        this.guardando = false;
      }
    },

    async _recargarEn(i) {
      const p = new URLSearchParams();
      if (this.desde) p.set('desde', this.desde);
      if (this.hasta) p.set('hasta', this.hasta);
      p.set('categoria', this.categoria);
      const r = await this.carga.correr(() => api('/api/gastos/grupos?' + p.toString(), { unico: 'cl-grupos' }));
      if (!r) return;
      this.datos = r;
      this._poner(Math.max(0, Math.min(i, r.grupos.length - 1)));
    },

    async deshacer(lote) {
      try {
        const r = await api('/api/gastos/deshacer', { method: 'POST', body: { lote } });
        const partes = [`${plural(r.restaurados, 'gasto volvió', 'gastos volvieron')} a como estaba${r.restaurados === 1 ? '' : 'n'}.`];
        if (r.omitidos) {
          partes.push(r.omitidos === 1 ? 'Uno no se tocó porque alguien lo cambió después.'
            : `${numero(r.omitidos)} no se tocaron porque alguien los cambió después.`);
        }
        if (r.regla_borrada) partes.push('También se quitó la palabra clave.');
        avisar('Se deshizo la clasificación', { detalle: partes.join(' ') });
        await this.cargar();
      } catch (e) {
        avisarError(e);
      }
    },

    // ------------------------------------------------------------------------------------- ?regla=<id>
    tituloRegla() {
      if (!this.coinc) return 'Gastos que coinciden con la palabra clave';
      const que = this.coinc.regla.tipo === 'ingreso' ? 'Ingresos anteriores' : 'Gastos anteriores';
      return `${que} con «${this.coinc.regla.patron}»`;
    },
    explicaRegla() {
      const c = this.coinc;
      if (!c) return '';
      return `Están en otras categorías. Los marcados pasan a «${c.regla.categoria}». Los que eligió una persona `
        + 'quedan sin marcar: márquelos solo si también deben cambiar.'
        + (c.limitado ? ` Se muestran los ${numero(c.filas.length)} más recientes.` : '');
    },
    textoAplicarRegla() {
      const n = this.cuantosMarcados();
      return n ? `Aplicar también a ${n === 1 ? 'ese' : 'esos ' + numero(n)}` : 'Aplicar también a esos';
    },

    async aplicarRegla() {
      if (this.guardando || !this.coinc) return;
      const ids = this._ids();
      if (!ids.length) return;
      this.guardando = true;
      try {
        const r = await api(`/api/reglas/${this.reglaId}/aplicar`, { method: 'POST', body: { ids } });
        avisar(`${plural(r.n, 'movimiento pasó', 'movimientos pasaron')} a «${r.categoria}»`, {
          detalle: `Por ${pesos(r.total)}.`, accion: { texto: 'Deshacer', fn: () => this.deshacer(r.lote) },
        });
        await this.cargar();
      } catch (e) {
        avisarError(e);
      } finally {
        this.guardando = false;
      }
    },
  }));
});
