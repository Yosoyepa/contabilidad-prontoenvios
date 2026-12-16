/* Bancos y Nequi (templates/cuentas.html; guía: docs/INTERFAZ.md).

   A la izquierda, las cuentas con su saldo (GET /api/cuentas/saldos); a la derecha, el extracto de la elegida
   (GET /api/cuentas/{id}/extracto?desde&hasta): saldo al empezar, cada movimiento con su saldo y saldo al final. El
   servidor manda solo las últimas filas de un extracto largo; el Excel (GET /api/cuentas/{id}/extracto.xlsx) las trae
   todas. La dirección lleva la cuenta y las fechas: /cuentas?cuenta=<id>&desde=AAAA-MM-DD&hasta=AAAA-MM-DD.

   Diálogos (de la pila de app.js: Escape, Enter y el foco los maneja el núcleo):
     Registrar movimiento  Ctrl+G o el botón del encabezado: Entrada, Salida, GMF o comisión (el 4 por mil se propone
                           de «Valor de la operación») y Traslado. Manda token_envio: un doble Enter no duplica (FRO-05).
     Saldos iniciales     ?saldos=partida, solo administración (F06): ¿con cuánto empezó el día cada cuenta?
     Verificar saldo       ?verificar=<id>, solo administración (F11): el saldo de Nequi o del banco frente al del
                           programa, lo que se movió desde la última verificación y «Tomar este saldo como nuevo punto de partida».

   Teclado: flechas arriba y abajo en la lista para cambiar de cuenta; en el extracto, flechas para ir de un movimiento
   a otro y Enter para editarlo. Las fechas del filtro solo consultan cuando están completas (x-fecha) y una respuesta
   vieja no pisa una nueva (estadoCarga y pedidos únicos: FRO-07). */
(() => {
  const TIPOS = { efectivo: 'Efectivo', digital: 'Billetera digital', banco: 'Cuenta de banco' };
  const NBSP = ' ';
  const FILAS_VERIFICAR = 60;          // movimientos que muestra «Verificar saldo» (los más recientes)
  const CLASES = {
    entrada: { tipo: 'ingreso', boton: 'Registrar entrada', aviso: 'Entrada registrada' },
    salida: { tipo: 'egreso', boton: 'Registrar salida', aviso: 'Salida registrada' },
    gmf: { tipo: 'egreso', boton: 'Registrar GMF o comisión', aviso: 'Descuento del banco registrado' },
    traslado: { tipo: 'transferencia', boton: 'Registrar traslado', aviso: 'Traslado registrado' },
  };
  const DESCRIPCION_GMF = { gmf: 'GMF 4x1000', comision: 'Comisión bancaria' };

  const ISO = /^\d{4}-\d{2}-\d{2}$/;
  const primeroDelMes = iso => iso.slice(0, 8) + '01';
  const mayuscula = t => (t ? t.charAt(0).toUpperCase() + t.slice(1) : '');
  /* « · » pegado a lo anterior con un espacio no separable: un renglón nunca empieza con «·» */
  const separar = t => String(t || '').split(' · ').join(NBSP + '· ');

  /** «30 de noviembre» (con el año si no es el de este año; con anio = true, siempre). */
  function diaMes(iso, anio = null) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso || ''));
    if (!m) return '';
    const texto = `${Number(m[3])} de ${nombreMes(Number(m[2]))}`;
    const conAnio = anio === null ? m[1] !== hoyISO().slice(0, 4) : anio;
    return conAnio ? `${texto} de ${m[1]}` : texto;
  }

  /** «Del 1 al 7 de diciembre», «Del 30 de noviembre al 7 de diciembre», «Del 1 de julio al 7 de diciembre de 2025»,
      «El 7 de diciembre» (el año solo si no es el de este año, una vez al final). Si las fechas son de años distintos,
      las dos lo llevan: «Del 1 de octubre de 2024 al 7 de diciembre de 2026» (QA1-administradora-13: sin el año del
      final se leía como 2024). */
  function rangoTexto(desde, hasta) {
    if (!desde || !hasta) return '';
    if (desde === hasta) return `El ${diaMes(desde)}`;
    if (desde.slice(0, 7) === hasta.slice(0, 7)) return `Del ${Number(desde.slice(8, 10))} al ${diaMes(hasta)}`;
    const otroAnio = desde.slice(0, 4) !== hasta.slice(0, 4);
    return `Del ${diaMes(desde, otroAnio)} al ${diaMes(hasta, otroAnio || null)}`;
  }

  /** «Nequi tenía $ 1.500 menos que el programa» */
  function textoDiferencia(fuente, diferencia, pasado) {
    if (diferencia === null || diferencia === undefined) return '';
    if (diferencia === 0) return 'Coincide con el programa';
    const verbo = pasado ? 'tenía' : 'tiene';
    return `${mayuscula(fuente)} ${verbo} ${pesos(Math.abs(diferencia))} ${diferencia < 0 ? 'menos' : 'más'} que el programa`;
  }

  document.addEventListener('alpine:init', () => {
    Alpine.data('cuentas', () => ({
      admin: false,
      hoy: hoyISO(),
      // Lista de cuentas
      lista: estadoCarga(), saldos: [], ajustando: false,
      // Lo que va en la dirección
      cuenta: 0, desde: '', hasta: '',
      // Extracto de la cuenta elegida
      carga: estadoCarga(), ex: null, nuevoId: 0, errorFechas: '', primeraDe: {},
      _clave: '', _programado: false, _bajar: true, _pedido: null,
      vista: [], _tanda: 0,
      catalogo: null,
      // Diálogos
      reg: { abierto: false, clase: 'entrada', gmf: 'gmf', sentido: 'sale', error: '', enviando: false },
      par: { abierto: false, fecha: '', filas: [], cargando: false, error: '', enviando: false },
      ver: { abierto: false, cuenta: null, fecha: '', saldo: null, obs: '', punto: false, lista: [], desde: null,
             ex: null, programa: undefined, cargando: false, errorCarga: '', error: '', enviando: false },

      init() {
        this.admin = this.$el.dataset.admin === 'si';
        urlEstado.sincronizar(this, { cuenta: 0, desde: primeroDelMes(this.hoy), hasta: this.hoy });
        const p = new URLSearchParams(location.search);
        const pedido = { partida: p.get('saldos') === 'partida', verificar: Number(p.get('verificar')) || 0 };
        if (p.has('saldos') || p.has('verificar')) urlEstado.escribir({ saldos: null, verificar: null });
        if (pedido.verificar && this.admin) this.cuenta = pedido.verificar;
        this._pedido = pedido;
        for (const k of ['cuenta', 'desde', 'hasta']) this.$watch(k, () => { this._bajar = true; this.programar(); });
        this.$watch('reg.operacion', v => this.calcularGmf(v));
        this.$watch('par.fecha', () => { if (this.par.abierto) this.cargarPartida(); });
        this.$watch('ver.fecha', () => { if (this.ver.abierto) this.cargarVerificacion(); });
        this.cargarSaldos().then(ok => { if (ok) this.primeraCarga(); });
        alRecuperarFoco(() => this.refrescar(), 60);
        cambioDeDia(hoy => this.nuevoDia(hoy));
      },

      /* Con la lista ya cargada (al abrir o con «Reintentar» si la primera vez falló): el extracto y lo que pidió la
         dirección (?saldos=partida, ?verificar=<id>) */
      primeraCarga() {
        this.programar();
        const pedido = this._pedido;
        this._pedido = null;
        if (!this.admin || !pedido) return;
        if (pedido.partida) this.abrirPartida();
        else if (pedido.verificar && this.saldos.some(c => c.id === pedido.verificar)) this.abrirVerificar(pedido.verificar);
      },
      async reintentarLista() { if (await this.cargarSaldos()) this.primeraCarga(); },

      /* ------------------------------------------------------------------------------------------ cuentas */
      async cargarSaldos() {
        const r = await this.lista.correr(() => api('/api/cuentas/saldos', { unico: 'cuentas-saldos' }),
                                          { vacio: r => !r.length });
        if (!r) return false;
        this.saldos = r;
        if (!r.some(c => c.id === this.cuenta)) {
          const primera = r.find(c => !c.es_caja && !c.inactiva) || r[0];
          this.cuenta = primera ? primera.id : 0;
        }
        return true;
      },

      async refrescar() {
        await this.cargarSaldos();
        await this.cargarExtracto({ forzar: true, quieto: true });
        if (this.ver.abierto) this.cargarVerificacion();
      },

      elegida() { return this.saldos.find(c => c.id === this.cuenta) || null; },
      nombre() { const c = this.elegida(); return c ? c.nombre : ''; },
      esEfectivo() { const c = this.elegida(); return !!c && c.tipo === 'efectivo'; },
      puedeVerificar() { const c = this.elegida(); return this.admin && !!c && !c.es_caja; },

      elegir(c) {
        if (!c || c.id === this.cuenta) return;
        const todo = this.rangoActual() === 'todo';
        this.nuevoId = 0;
        this.cuenta = c.id;
        if (todo) this.desde = this.inicioTodo(c.id);
      },

      moverCuenta(paso) {
        if (!this.saldos.length) return;
        const i = this.saldos.findIndex(c => c.id === this.cuenta);
        const ultimo = this.saldos.length - 1;
        const j = paso === 'primera' ? 0 : paso === 'ultima' ? ultimo : Math.max(0, Math.min(ultimo, i + paso));
        const c = this.saldos[j];
        this.elegir(c);
        this.$nextTick(() => { const b = document.getElementById('cu-cuenta-' + c.id); if (b) b.focus(); });
      },

      /* Lo que se lee bajo cada cuenta de la lista */
      lineaCuadre(c) {
        const s = c.segun_ultimo_cuadre;
        return s ? `Según el último cuadre (${fechaBreve(s.fecha)}): ${pesos(s.valor)}` : 'Todavía no hay cuadres de la caja';
      },
      estadoCuadre(c) {
        const s = c.segun_ultimo_cuadre;
        if (!s || s.diferencia === null || s.diferencia === undefined) return null;
        if (s.coincide) return { tipo: 'bien', texto: 'Coincide con el programa' };
        return { tipo: 'alerta', texto: `Diferencia de ${pesos(Math.abs(s.diferencia))} con el programa` };
      },
      lineaVerificacion(c) {
        const v = c.ultima_verificacion;
        if (!v) return null;
        let r = 'coincide';
        if (v.punto_partida) r = 'se tomó como nuevo saldo inicial';
        else if (!v.coincide) r = `${c.fuente} tenía ${pesos(Math.abs(v.diferencia))} ${v.diferencia < 0 ? 'menos' : 'más'}`;
        const tipo = v.punto_partida ? '' : v.coincide ? 'bien' : 'alerta';
        return { tipo, texto: `Verificado el ${diaMes(v.fecha)}: ${r}` };
      },
      /* El total suma solo las cuentas cuyo saldo se conoce; si ninguna lo tiene, no hay total («—») */
      totalCuentas() {
        const conocidas = this.saldos.filter(c => !c.sin_partida && c.saldo !== null);
        return conocidas.length ? conocidas.reduce((s, c) => s + c.saldo, 0) : null;
      },
      notaTotal() {
        const sin = this.saldos.filter(c => c.sin_partida).map(c => c.nombre);
        if (!sin.length) return '';
        if (sin.length === this.saldos.length) return 'Ninguna cuenta tiene saldo inicial todavía.';
        const nombres = sin.length === 1 ? sin[0] : sin.slice(0, -1).join(', ') + ' y ' + sin[sin.length - 1];
        return `Sin contar ${nombres}: ${sin.length === 1 ? 'no tiene' : 'no tienen'} saldo inicial.`;
      },

      async ajustarAlCuadre() {
        const c = this.elegida();
        const s = c && c.segun_ultimo_cuadre;
        if (!s || this.ajustando) return;
        const desde = sumarDias(s.fecha, 1);
        const ok = await confirmar({
          titulo: `¿Ajustar el saldo de ${c.nombre} al cuadre del ${diaMes(s.fecha)}?`,
          mensaje: `El saldo inicial pasa a ser ${pesos(s.valor)}, lo que quedó en ese cuadre, desde el ${diaMes(desde)}. No se crea ningún movimiento.`,
          detalle: s.saldo_programa === null ? '' : `Para ese día el programa calcula ${pesos(s.saldo_programa)}.`,
          boton: 'Ajustar el saldo',
        });
        if (!ok) return;
        this.ajustando = true;
        try {
          await api(`/api/cuentas/${c.id}/ajustar-al-cuadre`, { method: 'POST', body: { fecha: s.fecha } });
          avisar('Saldo ajustado al último cuadre', { detalle: `${c.nombre}: ${pesos(s.valor)} desde el ${diaMes(desde)}.` });
          window.dispatchEvent(new Event('pendientes-cambiados'));
        } catch (e) {
          avisarError(e);
        } finally {
          this.ajustando = false;
          this.refrescar();
        }
      },

      /* ---------------------------------------------------------------------------------- fechas (FRO-07) */
      rangoActual() {
        const h = this.hoy, d = this.desde, a = this.hasta;
        if (a === h && d === primeroDelMes(h)) return 'mes';
        const finAnterior = sumarDias(primeroDelMes(h), -1);
        if (d === primeroDelMes(finAnterior) && a === finAnterior) return 'anterior';
        if (a === h && d === h.slice(0, 4) + '-01-01') return 'anio';
        if (a === h && this.cuenta in this.primeraDe && d === this.inicioTodo()) return 'todo';
        return '';
      },
      /* Desde dónde va «Todo»: el saldo inicial de la cuenta o, sin él, su primer movimiento; nunca después de hoy. Un
         saldo inicial que empieza mañana (la caja ajustada al cuadre de hoy) armaba «Del 08/12 al 07/12» con un error
         (QA1-administradora-04). '' si todavía no se conoce: la pone el extracto. */
      inicioTodo(id = this.cuenta) {
        if (!(id in this.primeraDe)) return '';
        const p = this.primeraDe[id] || this.hoy;
        return p > this.hoy ? this.hoy : p;
      },
      ponerRango(r) {
        const h = this.hoy;
        this.nuevoId = 0;
        if (r === 'mes') { this.desde = primeroDelMes(h); this.hasta = h; }
        else if (r === 'anterior') { const fin = sumarDias(primeroDelMes(h), -1); this.desde = primeroDelMes(fin); this.hasta = fin; }
        else if (r === 'anio') { this.desde = h.slice(0, 4) + '-01-01'; this.hasta = h; }
        else if (r === 'todo') { this.desde = this.inicioTodo(); this.hasta = h; }
      },
      nuevoDia(hoy) {
        const rango = this.rangoActual();
        this.hoy = hoy;
        if (rango) this.ponerRango(rango);
        this.refrescar();
      },

      /* ------------------------------------------------------------------------------------------ extracto */
      programar() {
        if (this._programado) return;
        this._programado = true;
        queueMicrotask(() => { this._programado = false; this.cargarExtracto(); });
      },

      async cargarExtracto({ forzar = false, quieto = false } = {}) {
        const id = this.cuenta;
        if (!id) return;
        this.errorFechas = '';
        if (this.desde && this.hasta && this.desde > this.hasta) {
          this.errorFechas = `La fecha inicial (${fechaCorta(this.desde)}) debe ser anterior a la final (${fechaCorta(this.hasta)}). Revise las fechas.`;
          this._clave = '';
          return;
        }
        const clave = `${id}|${this.desde}|${this.hasta}`;
        if (!forzar && clave === this._clave) return;          // eso mismo ya está en pantalla o en camino
        this._clave = clave;
        const q = new URLSearchParams();
        if (this.desde) q.set('desde', this.desde);
        if (this.hasta) q.set('hasta', this.hasta);
        const bajar = this._bajar && !quieto;
        this._bajar = false;
        const r = await this.carga.correr(() => api(`/api/cuentas/${id}/extracto?${q}`, { unico: 'cuentas-extracto' }),
                                          { vacio: r => !r.filas.length && !r.omitidas });
        if (!r) { if (this.carga.error) this._clave = ''; return; }
        this.primeraDe[r.cuenta.id] = r.primera_fecha;
        /* Como en un libro: un filete entre un día y otro, y la fecha repetida del mismo día en gris */
        r.filas.forEach((m, i) => {
          const antes = i ? r.filas[i - 1].fecha : null;
          m.otroDia = antes !== null && antes !== m.fecha;
          m.mismoDia = antes === m.fecha;
        });
        this.ex = r;
        if (!this.desde || !this.hasta) {                       // «Todo» sin conocer la primera fecha: la del programa
          this._clave = `${id}|${r.desde}|${r.hasta}`;
          this.desde = r.desde;
          this.hasta = r.hasta;
        }
        this.pintar(r.filas, { quieto, bajar });
      },

      /* REN-02: pintar 1.500 renglones de una vez congela la pantalla más de un segundo. Primero van los últimos (los
         que se ven, junto al saldo al final) y los de arriba por tandas, sin mover lo que se está viendo. Al refrescar
         (después de registrar, al volver a la ventana) lo ya pintado se conserva y los renglones que no cambiaron se
         reutilizan: solo se pinta lo nuevo. */
      pintar(filas, { quieto = false, bajar = false } = {}) {
        const PRIMERA = 200, TANDA = 150;
        const tanda = ++this._tanda;
        const antes = new Map(Alpine.raw(this.vista).map(m => [m.id, Alpine.raw(m)]));
        const iguales = (a, b) => {
          const k = Object.keys(b);
          return k.length === Object.keys(a).length && k.every(c => a[c] === b[c]);
        };
        const nuevas = filas.map(m => { const v = antes.get(m.id); return v && iguales(v, m) ? v : m; });
        let n = quieto ? Math.max(PRIMERA, this.vista.length) : PRIMERA;
        const zona = this.$refs.tabla;
        const paso = primera => {
          if (tanda !== this._tanda) return;
          const desde = Math.max(0, nuevas.length - n);
          const alFondo = zona && !primera ? zona.scrollHeight - zona.scrollTop : null;
          this.vista = nuevas.slice(desde);
          this.$nextTick(() => {
            if (tanda !== this._tanda) return;
            if (primera) this.ubicar(bajar);
            else if (zona) zona.scrollTop = zona.scrollHeight - alFondo;   // lo que se ve no se mueve
            if (desde > 0) { n += TANDA; setTimeout(() => paso(false), 0); }
          });
        };
        paso(true);
      },

      reintentar() { this.cargarExtracto({ forzar: true }); },

      /* Lo más reciente está abajo, junto al saldo al final: al cambiar de cuenta o de fechas, el extracto baja hasta
         ahí. Después de registrar, se ve el renglón nuevo. */
      ubicar(bajar) {
        const zona = this.$refs.tabla;
        if (!zona) return;
        const nueva = this.nuevoId && zona.querySelector(`tr[data-id="${this.nuevoId}"]`);
        if (nueva) nueva.scrollIntoView({ block: 'nearest' });
        else if (bajar) zona.scrollTop = zona.scrollHeight;
      },

      filas() { return this.ex ? this.ex.filas : []; },
      conSaldo() { return !!this.ex && !this.ex.sin_partida; },
      /* «Entrega de efectivo al cierre de caja» ya dice qué es: sin «Entrega» delante (como _texto de excel_cuentas.py) */
      etiquetaFila(m) {
        const e = String(m.etiqueta || ''), d = String(m.detalle || '').toLowerCase();
        return e && (d === e.toLowerCase() || d.startsWith(e.toLowerCase() + ' ')) ? '' : e;
      },
      textoFila(m) {
        const partes = [this.etiquetaFila(m), m.detalle];
        if (m.categoria && m.categoria !== m.detalle) partes.push(m.categoria);
        return separar(partes.filter(Boolean).join(' · '));
      },
      /* Con el extracto angosto (1366) la columna Categoría no va: la de un gasto sigue en el detalle */
      catDetalle(m) {
        return m.etiqueta === 'Gasto' && m.categoria && m.categoria !== m.detalle ? NBSP + '· ' + m.categoria : '';
      },
      notaCuenta() {
        const c = this.elegida();
        if (!c) return '';
        const partes = [c.es_caja ? 'Efectivo de la caja' : TIPOS[c.tipo] || ''];
        if (c.inactiva) partes.unshift('Desactivada');
        partes.push(c.sin_partida ? 'sin saldo inicial' : `saldo inicial del ${diaMes(c.fecha_saldo_inicial)}`);
        return partes.filter(Boolean).join(NBSP + '· ');
      },
      notaFilas() {
        if (!this.ex) return '';
        return plural(this.ex.total_filas, 'movimiento', 'movimientos');
      },
      rotuloInicio() {
        if (!this.ex) return '';
        return this.ex.partida && this.ex.inicio === this.ex.partida ? 'Saldo inicial' : 'Saldo al empezar';
      },
      textoOmitidas() {
        const o = this.ex && this.ex.omitidas;
        return o ? plural(o.n, 'movimiento anterior', 'movimientos anteriores') : '';
      },
      tituloOmitidas() {
        const o = this.ex && this.ex.omitidas;
        return o ? `Resumen de ${plural(o.n, 'movimiento anterior que no se ve', 'movimientos anteriores que no se ven')}: lo que entró, lo que salió y el saldo después de ${o.n === 1 ? 'él' : 'ellos'}.` : '';
      },
      /* El extracto sin renglones. Lo anterior al saldo inicial no se muestra ni suma: si en estas fechas hubo
         movimientos así, no se dice que no entró ni salió dinero (QA1-administradora-03); el aviso de arriba los cuenta
         y lleva a Movimientos. */
      tituloVacio() {
        const e = this.ex;
        if (!e || e.sin_partida || !e.n_antes_de_partida) return 'Sin movimientos en estas fechas';
        return e.saldo_final === null || e.partida > e.hasta ? 'Fechas anteriores al saldo inicial'
          : 'Sin movimientos desde el saldo inicial';
      },
      textoVacio() {
        const e = this.ex;
        if (!e) return '';
        const rango = rangoTexto(e.desde, e.hasta);
        if (e.sin_partida) return `${rango} no entró ni salió dinero de ${e.cuenta.nombre}.`;
        const antes = e.n_antes_de_partida > 0;
        if (e.saldo_final === null) {
          return antes ? `${rango} es anterior al saldo inicial del ${diaMes(e.partida, true)}: lo de estas fechas no cuenta y el saldo no se conoce.`
            : `${rango} es anterior al saldo inicial: el saldo no se conoce.`;
        }
        if (!antes) return `${rango} no entró ni salió dinero. El saldo fue de ${pesos(e.saldo_final)}.`;
        if (e.partida > e.hasta) {
          return `${rango} es anterior al saldo inicial, que empieza el ${diaMes(e.partida, true)} con ${pesos(e.saldo_final)}: lo de estas fechas no cuenta para el saldo.`;
        }
        return `Desde el ${diaMes(e.partida)} no entró ni salió dinero. El saldo fue de ${pesos(e.saldo_final)}.`;
      },
      avisoAntes() {
        const e = this.ex;
        if (!e || !e.antes_de_partida) return '';
        return `Los movimientos anteriores al ${diaMes(e.partida, true)} no cuentan para el saldo`;
      },
      /* Movimientos con los de esta cuenta anteriores al saldo inicial, en las fechas del extracto ('' si no hay) */
      enlaceAntes() {
        const e = this.ex;
        if (!e || !e.antes_de_partida || !e.n_antes_de_partida || !e.partida) return '';
        const fin = sumarDias(e.partida, -1);
        const q = new URLSearchParams({ cuenta_id: String(e.cuenta.id), desde: e.desde, hasta: fin < e.hasta ? fin : e.hasta });
        return '/movimientos?' + q;
      },
      notaAntes() {
        const n = this.ex ? this.ex.n_antes_de_partida : 0;
        if (!n) return 'El saldo empieza con el saldo inicial de ese día.';
        return `${plural(n, 'movimiento', 'movimientos')} de estas fechas ${n === 1 ? 'queda' : 'quedan'} por fuera. El saldo empieza con el saldo inicial de ese día.`;
      },
      avisoRecortado() {
        const e = this.ex;
        if (!e || !e.omitidas) return '';
        return `Se ven las últimas ${numero(e.filas.length)} filas de ${numero(e.total_filas)}.`;
      },
      /* SER-05: solo con saldo inicial (sin él, el saldo de la caja no se conoce y el aviso de la partida ya
         dice lo que quedó en el último cuadre) */
      avisoCuadre() {
        const c = this.elegida();
        const s = c && c.segun_ultimo_cuadre;
        if (!s || c.sin_partida || s.coincide || s.diferencia === null) return '';
        return `Según el último cuadre (${diaMes(s.fecha)}) quedaron ${pesos(s.valor)} en la caja`;
      },
      notaSinPartida() {
        const c = this.elegida();
        const s = c && c.es_caja && c.segun_ultimo_cuadre;
        let texto = 'El saldo no se conoce: aquí va solo lo que entró y salió.';
        if (s) texto += ` En el último cuadre (${diaMes(s.fecha)}) quedaron ${pesos(s.valor)} en la caja.`;
        if (!this.admin) texto += ' La administradora lo pone en «Saldos iniciales».';
        return texto;
      },
      notaCuadre() {
        const c = this.elegida();
        const s = c && c.segun_ultimo_cuadre;
        if (!s || s.diferencia === null) return '';
        return `Para ese día el programa calcula ${pesos(s.saldo_programa)}: una diferencia de ${pesos(Math.abs(s.diferencia))}.`;
      },

      exportar() {
        if (!this.cuenta) return;
        const q = new URLSearchParams();
        if (this.ex) { q.set('desde', this.ex.desde); q.set('hasta', this.ex.hasta); }
        descargar(`/api/cuentas/${this.cuenta}/extracto.xlsx?${q}`);
      },

      soportes(m) { abrirSoportes({ movimiento_id: m.id, titulo: 'Soportes del movimiento N.º ' + m.id }); },

      async editar(m) {
        try {
          // Un doble clic en el lápiz abre el editor una sola vez: el primer pedido se cancela (avisarError ignora .viejo)
          editarMovimiento(await api(`/api/cuentas/${this.cuenta}/movimientos/${m.id}`, { unico: 'cuentas-editar' }));
        } catch (e) {
          avisarError(e);
        }
      },

      /* Flechas entre los movimientos (cada renglón recibe el foco), Inicio y Fin; Enter abre el editor */
      moverEnTabla(e) {
        const zona = this.$refs.tabla;
        const filas = [...zona.querySelectorAll('tbody tr[data-id]')];
        if (!filas.length) return;
        const actual = e.target.closest ? e.target.closest('tr[data-id]') : null;
        const i = filas.indexOf(actual);
        if (e.key === 'Enter' && actual && e.target === actual) {
          e.preventDefault();
          const m = this.filas().find(f => String(f.id) === actual.dataset.id);
          if (m) this.editar(m);
          return;
        }
        let j = null;
        if (e.key === 'ArrowDown') j = i < 0 ? this.visible(filas, 'primera') : Math.min(i + 1, filas.length - 1);
        else if (e.key === 'ArrowUp') j = i < 0 ? this.visible(filas, 'ultima') : Math.max(i - 1, 0);
        else if (e.key === 'Home' && i >= 0) j = 0;
        else if (e.key === 'End' && i >= 0) j = filas.length - 1;
        if (j === null) return;
        e.preventDefault();
        filas[j].focus({ preventScroll: true });
        filas[j].scrollIntoView({ block: 'nearest' });
      },
      visible(filas, cual) {
        const zona = this.$refs.tabla;
        const arriba = zona.scrollTop + 32, abajo = zona.scrollTop + zona.clientHeight - 40;   // sin encabezado ni pie
        const vistas = filas.map((f, k) => [f, k]).filter(([f]) => f.offsetTop >= arriba && f.offsetTop + f.offsetHeight <= abajo);
        if (!vistas.length) return cual === 'primera' ? 0 : filas.length - 1;
        return cual === 'primera' ? vistas[0][1] : vistas[vistas.length - 1][1];
      },

      /* ------------------------------------------------------------------------------ registrar movimiento */
      async cargarCatalogo() {
        if (!this.catalogo) this.catalogo = await api('/api/catalogos');
        return this.catalogo;
      },
      categorias(tipo) {
        return this.catalogo ? this.catalogo.categorias.filter(k => k.tipo === tipo) : [];
      },
      otrasCuentas() {
        return this.catalogo ? this.catalogo.cuentas.filter(k => k.id !== this.cuenta) : [];
      },

      async abrirRegistro(clase = 'entrada', fecha = null) {
        const c = this.elegida();
        if (!c) { avisar('Elija primero una cuenta.', { tipo: 'atencion' }); return; }
        try {
          await this.cargarCatalogo();
        } catch (e) {
          avisarError(e);
          return;
        }
        if (clase === 'gmf' && c.tipo === 'efectivo') clase = 'salida';
        this.reg = {
          abierto: false, clase, fecha: fecha || hoyISO(), valor: null, tercero: '', guia: '', descripcion: '',
          categoria_id: '', gmf: 'gmf', operacion: null, sentido: 'sale', otra: '', error: '', enviando: false,
          token: tokenEnvio(), _descAuto: '',
        };
        this.cambiarClase();
        this.reg.abierto = true;
      },

      cambiarClase() {
        const r = this.reg;
        r.error = '';
        if (r.clase === 'gmf') {
          if (!r.descripcion || r.descripcion === r._descAuto) r.descripcion = r._descAuto = DESCRIPCION_GMF[r.gmf];
          this.calcularGmf(r.operacion);
        } else if (r._descAuto && r.descripcion === r._descAuto) {
          r.descripcion = r._descAuto = '';
        }
        r.categoria_id = '';
      },

      /* GMF: el 4 por mil de «Valor de la operación» (la persona puede cambiar el valor después) */
      calcularGmf(operacion) {
        const r = this.reg;
        if (!r || r.clase !== 'gmf' || r.gmf !== 'gmf') return;
        if (operacion === null || operacion === undefined) return;
        r.valor = operacion > 0 ? Math.round(operacion * 4 / 1000) : null;
      },

      regCambios() {
        const r = this.reg;
        return !!(r.valor || r.tercero || r.guia || r.operacion || r.otra || (r.descripcion && r.descripcion !== r._descAuto));
      },
      focoRegistro() {
        const r = this.reg;
        if (r.clase === 'gmf' && r.gmf === 'gmf') return this.$refs.regOperacion;
        if (r.clase === 'traslado') return this.$refs.regOtra;
        return this.$refs.regValor;
      },
      otraCuenta() {
        const id = Number(this.reg.otra);
        return this.catalogo ? this.catalogo.cuentas.find(k => k.id === id) || null : null;
      },
      regTitulo() {
        const r = this.reg, n = this.nombre();
        if (r.clase === 'entrada') return 'Entrada a ' + n;
        if (r.clase === 'salida') return 'Salida de ' + n;
        if (r.clase === 'gmf') return (r.gmf === 'gmf' ? 'GMF 4x1000 de ' : 'Comisión de ') + n;
        return (r.sentido === 'sale' ? 'Traslado desde ' : 'Traslado hacia ') + n;
      },
      regNota() {
        const r = this.reg, c = this.elegida();
        if (r.clase === 'traslado') {
          const o = this.otraCuenta();
          if (!o) return r.sentido === 'sale' ? 'Elija a qué cuenta va el dinero' : 'Elija de qué cuenta viene el dinero';
          return r.sentido === 'sale' ? `Sale de ${this.nombre()} y entra a ${o.nombre}` : `Sale de ${o.nombre} y entra a ${this.nombre()}`;
        }
        if (!c || c.sin_partida || c.saldo === null) return 'Registrar movimiento';
        return 'Saldo de la cuenta: ' + pesos(c.saldo);
      },
      regBoton() { return CLASES[this.reg.clase] ? CLASES[this.reg.clase].boton : 'Registrar'; },

      /* Un movimiento con fecha anterior al saldo inicial de su cuenta queda registrado, pero no cambia el saldo: se
         avisa en el diálogo y en el aviso de después (QA1-administradora-01). En un traslado, las dos cuentas. */
      cuentasAntesDePartida() {
        const r = this.reg, c = this.elegida();
        if (!c || !r.fecha || revisarFecha(r.fecha)) return [];
        const ids = r.clase === 'traslado' && r.otra ? [c.id, Number(r.otra)] : [c.id];
        return ids.map(id => this.saldos.find(k => k.id === id))
          .filter(k => k && !k.sin_partida && ISO.test(k.fecha_saldo_inicial || '') && r.fecha < k.fecha_saldo_inicial);
      },
      regAvisoPartida() {
        const l = this.cuentasAntesDePartida();
        if (!l.length) return '';
        if (l.length > 1) {
          return `La fecha es anterior al saldo inicial de ${l[0].nombre} y de ${l[1].nombre}: el traslado queda registrado, pero no cambia sus saldos.`;
        }
        return `La fecha es anterior al saldo inicial de ${l[0].nombre}, que empieza el ${diaMes(l[0].fecha_saldo_inicial, true)}: el movimiento queda registrado, pero no cambia su saldo.`;
      },

      async registrar(permitirDuplicado = false) {
        const r = this.reg, c = this.elegida();
        if (r.enviando || !c) return;
        r.error = '';
        const fecha = r.fecha;
        if (!fecha) { r.error = 'Escriba la fecha del movimiento.'; return; }
        const malaFecha = revisarFecha(fecha);
        if (malaFecha) { r.error = malaFecha; return; }
        if (r.clase === 'traslado' && !r.otra) { r.error = 'Elija la otra cuenta del traslado.'; return; }
        if (!r.valor || r.valor <= 0) { r.error = 'Escriba el valor.'; return; }
        if (r.clase === 'salida' && !r.tercero.trim() && !r.descripcion.trim()) {
          r.error = 'Escriba a quién se le pagó o el concepto.';
          return;
        }
        const clase = CLASES[r.clase];
        const cuerpo = { fecha, tipo: clase.tipo, valor: r.valor, origen: 'manual', token_envio: r.token,
                         descripcion: r.descripcion.trim() || null };
        if (r.clase === 'traslado') {
          const otra = Number(r.otra);
          cuerpo.cuenta_id = r.sentido === 'sale' ? c.id : otra;
          cuerpo.cuenta_destino_id = r.sentido === 'sale' ? otra : c.id;
        } else {
          cuerpo.cuenta_id = c.id;
          cuerpo.tercero_nombre = r.clase === 'gmf' ? null : r.tercero.trim() || null;
          if (r.clase === 'entrada') cuerpo.guia = r.guia.trim() || null;
          const impuestos = this.categorias('egreso').find(k => k.clave === 'impuestos');
          cuerpo.categoria_id = r.clase === 'gmf' ? (impuestos ? impuestos.id : null) : Number(r.categoria_id) || null;
        }
        if (permitirDuplicado) cuerpo.permitir_duplicado = true;
        const antes = this.cuentasAntesDePartida().map(k => k.nombre);
        r.enviando = true;
        let repetida = null;
        try {
          const m = await api('/api/movimientos', { method: 'POST', body: cuerpo });
          r.abierto = false;
          this.nuevoId = m.id;
          const fuera = (this.ex && (m.fecha < this.ex.desde || m.fecha > this.ex.hasta))
            ? ` Quedó el ${fechaCorta(m.fecha)}, fuera de las fechas que está viendo.` : '';
          const sinSaldo = !antes.length ? ''
            : antes.length > 1 ? ` No cambia el saldo de ${antes[0]} ni el de ${antes[1]}: la fecha es anterior a sus saldos iniciales.`
            : ` No cambia el saldo de ${antes[0]}: la fecha es anterior a su saldo inicial.`;
          avisar(clase.aviso, { detalle: `${this.regTitulo()} · ${pesos(m.valor)}.${fuera}${sinSaldo}` });
          window.dispatchEvent(new CustomEvent('movimiento-guardado', { detail: m }));
        } catch (e) {
          if (e.status === 409 && cuerpo.guia && !permitirDuplicado) repetida = e;
          else if ([400, 409, 422, 423].includes(e.status)) r.error = e.message;
          else avisarError(e);
        } finally {
          r.enviando = false;
        }
        if (repetida) {
          /* Con el foco en Cancelar: un Enter de más (o una segunda lectura) no deja la venta dos veces */
          const ok = await confirmar({
            titulo: `¿Registrar la guía ${cuerpo.guia} otra vez?`,
            mensaje: repetida.message,
            detalle: 'Si es la misma venta, quedaría dos veces en el programa.',
            boton: 'Registrar de todos modos', peligro: true,
          });
          if (ok) this.registrar(true);
        }
      },

      /* ---------------------------------------------------------------------------- saldos iniciales (F06) */
      async abrirPartida() {
        this.par = { abierto: false, fecha: this.hoy, filas: [], cargando: false, error: '', enviando: false };
        const ok = await this.cargarPartida();
        if (ok) this.par.abierto = true;
      },

      async cargarPartida() {
        const par = this.par;
        par.error = '';
        if (!par.fecha) return false;
        if (par.fecha > this.hoy) { par.error = 'El día no puede ser posterior a hoy.'; return false; }
        const p = ultimoPedido('cuentas-partida');
        par.cargando = true;
        try {
          const r = await api(`/api/cuentas/saldos-de-partida?fecha=${par.fecha}`);
          if (!p.vigente()) return false;
          const antes = Object.fromEntries(par.filas.filter(f => f.tocado).map(f => [f.id, f.valor]));
          par.filas = r.cuentas.map(f => ({
            ...f,
            tocado: f.id in antes,
            valor: f.id in antes ? antes[f.id] : (f.sin_partida && f.propuesta !== null ? f.propuesta : null),
          }));
          return true;
        } catch (e) {
          if (e.viejo) return false;
          if (!par.abierto) avisarError(e); else par.error = e.message;
          return false;
        } finally {
          if (p.vigente()) par.cargando = false;
        }
      },

      notaPartida(f) {
        const origen = f.origen === 'cuadre' && f.cuadre
          ? `en el cuadre del ${diaMes(f.cuadre.fecha)} quedaron ${pesos(f.cuadre.valor)}` : '';
        if (f.sin_partida) return origen ? mayuscula(origen) + '.' : 'Sin saldo inicial.';
        const actual = `Saldo inicial desde el ${diaMes(f.fecha_saldo_inicial)}`;
        if (origen) return `${actual}; ${origen}.`;
        if (f.propuesta !== null) return `${actual}; al empezar este día, según el programa: ${pesos(f.propuesta)}.`;
        return actual + '.';
      },
      puedeUsar(f) { return f.propuesta !== null && f.valor !== f.propuesta; },
      usarPropuesta(f) { f.valor = f.propuesta; f.tocado = true; },
      parCambios() { return this.par.filas.some(f => f.tocado && f.valor !== null); },

      async guardarPartida() {
        const par = this.par;
        if (par.enviando) return;
        par.error = '';
        const malaFecha = !par.fecha ? 'Escriba el día de los saldos.' : revisarFecha(par.fecha);
        if (malaFecha) { par.error = malaFecha; return; }
        if (par.fecha > this.hoy) { par.error = 'El día no puede ser posterior a hoy.'; return; }
        const saldos = par.filas.filter(f => f.valor !== null && f.valor !== undefined)
                                .map(f => ({ cuenta_id: f.id, valor: f.valor }));
        if (!saldos.length) { par.error = 'Escriba el saldo de al menos una cuenta.'; return; }
        par.enviando = true;
        try {
          const r = await api('/api/cuentas/saldos-iniciales', { method: 'POST', body: { fecha: par.fecha, saldos } });
          par.abierto = false;
          if (r.cambiadas) {
            avisar('Saldos iniciales guardados',
                   { detalle: `${plural(r.cambiadas, 'cuenta', 'cuentas')} desde el ${diaMes(par.fecha)}.` });
          } else {
            avisar('Los saldos iniciales ya eran esos', { tipo: 'info' });
          }
          window.dispatchEvent(new Event('pendientes-cambiados'));
          this.refrescar();
        } catch (e) {
          if ([400, 409, 422, 423].includes(e.status)) par.error = e.message;
          else avisarError(e);
        } finally {
          par.enviando = false;
        }
      },

      /* ------------------------------------------------------------------------------- verificar saldo (F11) */
      async abrirVerificar(id = null) {
        const cuentaId = id || this.cuenta;
        try {
          const r = await api(`/api/cuentas/${cuentaId}/verificaciones`);
          this.ver = {
            abierto: false, cuenta: r.cuenta, fecha: this.hoy, saldo: null, obs: '', punto: !!r.cuenta.sin_partida,
            lista: r.verificaciones, desde: r.desde_sugerido, ex: null, programa: undefined, cargando: false,
            errorCarga: '', error: '', enviando: false,
          };
          this.ver.abierto = true;
          this.cargarVerificacion();
        } catch (e) {
          avisarError(e);
        }
      },

      async cargarVerificacion() {
        const v = this.ver;
        if (!v.cuenta || !v.fecha || revisarFecha(v.fecha)) return;
        const desde = v.desde && v.desde <= v.fecha ? v.desde : null;
        const q = new URLSearchParams({ hasta: v.fecha });
        if (desde) q.set('desde', desde);
        const p = ultimoPedido('cuentas-verificar');
        v.cargando = true;
        v.errorCarga = '';
        try {
          const e = await api(`/api/cuentas/${v.cuenta.id}/extracto?${q}`, { unico: 'cuentas-verificar' });
          if (!p.vigente()) return;
          v.ex = e;
          // Sin saldo inicial lo registrado contado desde cero no es un saldo: no hay con qué comparar
          v.programa = v.cuenta.sin_partida ? null : e.saldo_final;
        } catch (e) {
          if (!e.viejo && p.vigente()) { v.errorCarga = e.message; v.programa = undefined; }
        } finally {
          if (p.vigente()) v.cargando = false;
        }
      },

      verFuente() { return this.ver.cuenta ? this.ver.cuenta.fuente : 'la cuenta'; },
      /* Hoy no ha terminado: el saldo que se compara es el de ahora, y tomarlo como punto de partida deja la cuenta con
         ese saldo desde ahora (no desde mañana: lo que se registre después con la fecha de hoy cuenta). QA1-administradora-01 */
      verEsHoy() { return this.ver.fecha === this.hoy; },
      verAyudaSaldo() { return this.verEsHoy() ? `El que muestra ${this.verFuente()} ahora.` : 'Al terminar ese día.'; },
      verNota() {
        const v = this.ver;
        if (!v.cuenta) return '';
        if (v.cuenta.sin_partida) return 'Sin saldo inicial: el programa empieza a contar desde este saldo';
        const u = v.lista[0];
        return u ? `Última verificación: ${diaMes(u.fecha)}` : 'Primera verificación de esta cuenta';
      },
      verNotaPrograma() {
        const v = this.ver;
        if (!v.cuenta || !v.ex || v.programa !== null) return '';
        if (v.cuenta.sin_partida) return 'Sin saldo inicial el programa no conoce el saldo: no hay con qué comparar.';
        return `Antes del saldo inicial (${diaMes(v.cuenta.fecha_saldo_inicial, true)}) el programa no conoce el saldo.`;
      },
      verDiferencia() {
        const v = this.ver;
        if (v.saldo === null || v.saldo === undefined || v.programa === null || v.programa === undefined) return null;
        return v.saldo - v.programa;
      },
      verVeredicto() {
        const d = this.verDiferencia();
        if (d === null) return null;
        return { tipo: d === 0 ? 'bien' : 'alerta', texto: textoDiferencia(this.verFuente(), d, this.ver.fecha < this.hoy) };
      },
      verMovs() {
        const e = this.ver.ex;
        return e ? e.filas.slice(-FILAS_VERIFICAR).reverse() : [];
      },
      verTituloMovs() {
        const e = this.ver.ex;
        if (!e) return 'Movimientos';
        if (e.desde === e.hasta) return `Movimientos del ${diaMes(e.desde)}`;
        return 'Movimientos d' + rangoTexto(e.desde, e.hasta).slice(1);          // «Movimientos del 1 al 7 de …»
      },
      /* La lista vacía: lo anterior al saldo inicial no se muestra, pero sí hubo movimientos (como en el extracto,
         QA1-administradora-03) */
      verVacio() {
        const e = this.ver.ex;
        const n = e && !e.sin_partida ? e.n_antes_de_partida : 0;
        if (!n) return 'No hay movimientos en esas fechas.';
        return `${plural(n, 'movimiento', 'movimientos')} de esas fechas ${n === 1 ? 'es anterior' : 'son anteriores'} al saldo inicial y no ${n === 1 ? 'cuenta' : 'cuentan'} para el saldo.`;
      },
      verNotaMovs() {
        const e = this.ver.ex;
        if (!e || !e.total_filas) return '';            // sin renglones lo dice la lista (verVacio)
        const fuera = e.total_filas - Math.min(e.filas.length, FILAS_VERIFICAR);
        const n = plural(e.total_filas, 'movimiento', 'movimientos');
        return fuera > 0 ? `${n}; aquí los ${numero(FILAS_VERIFICAR)} más recientes` : n;
      },
      notaPunto() {
        const v = this.ver;
        const valor = v.saldo === null || v.saldo === undefined ? '' : pesos(v.saldo);
        if (this.verEsHoy()) {
          const n = v.cuenta ? v.cuenta.nombre : 'la cuenta';
          if (!v.punto) return `Si lo marca, ${n} queda con este saldo desde ahora.`;
          return `${mayuscula(n)} queda ${valor ? 'en ' + valor : 'con este saldo'} desde ahora: lo de días anteriores deja de contar para el saldo y lo que se registre después, también hoy, sí cuenta.`;
        }
        const dia = v.fecha ? 'el ' + diaMes(sumarDias(v.fecha, 1)) : 'el día siguiente';
        if (!v.punto) return 'Si lo marca, este saldo pasa a ser el saldo inicial desde el día siguiente.';
        return `El saldo inicial pasa a ser ${valor || 'este saldo'} desde ${dia}; lo registrado antes deja de contar para el saldo.`;
      },
      verCambios() { const v = this.ver; return !!(v.saldo !== null || v.obs.trim()); },
      verificarDesdeAqui(clase) { this.abrirRegistro(clase, this.ver.fecha || this.hoy); },

      async guardarVerificacion() {
        const v = this.ver;
        if (v.enviando || !v.cuenta) return;
        v.error = '';
        const malaFecha = !v.fecha ? 'Escriba la fecha del saldo que va a comparar.' : revisarFecha(v.fecha);
        if (malaFecha) { v.error = malaFecha; return; }
        if (v.fecha > this.hoy) { v.error = 'La fecha del saldo no puede ser posterior a hoy.'; return; }
        if (v.saldo === null || v.saldo === undefined) {
          v.error = `Escriba el saldo que muestra ${this.verFuente()} ${this.verEsHoy() ? 'ahora' : 'al terminar ese día'}.`;
          return;
        }
        if (v.cuenta.sin_partida && !v.punto) {
          v.error = `${v.cuenta.nombre} no tiene saldo inicial: marque «Tomar este saldo como nuevo punto de partida».`;
          return;
        }
        v.enviando = true;
        try {
          const r = await api(`/api/cuentas/${v.cuenta.id}/verificar`, { method: 'POST', body: {
            fecha: v.fecha, saldo_real: v.saldo, observaciones: v.obs.trim() || null, punto_partida: !!v.punto } });
          v.abierto = false;
          const hecha = r.verificacion;
          if (hecha.punto_partida) {
            const desde = (r.cuenta && r.cuenta.fecha_saldo_inicial) || sumarDias(hecha.fecha, 1);
            avisar('Nuevo saldo inicial', { detalle: desde === hecha.fecha
              ? `${v.cuenta.nombre} queda en ${pesos(hecha.saldo_real)} desde ahora; lo que se registre después cuenta para el saldo.`
              : `${v.cuenta.nombre}: ${pesos(hecha.saldo_real)} desde el ${diaMes(desde)}.` });
          } else if (hecha.coincide) {
            avisar('Saldo verificado', { detalle: `${v.cuenta.nombre} al ${diaMes(hecha.fecha)}: coincide con ${this.verFuente()}.` });
          } else {
            avisar('Verificación guardada', { tipo: 'atencion',
              detalle: textoDiferencia(this.verFuente(), hecha.diferencia, hecha.fecha < this.hoy) + '.' });
          }
          window.dispatchEvent(new Event('pendientes-cambiados'));
          this.refrescar();
        } catch (e) {
          if ([400, 409, 422, 423].includes(e.status)) v.error = e.message;
          else avisarError(e);
        } finally {
          v.enviando = false;
        }
      },

      /* Funciones de formato para la plantilla */
      fechaCorta, fechaBreve, diaMes, separar,
    }));
  });
})();
