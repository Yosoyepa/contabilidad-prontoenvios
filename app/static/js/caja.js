/* =====================================================================================================================
   Caja del día (/caja y /caja/<fecha>). Plantilla: templates/caja.html · estilos: css/paginas/caja.css.

   Alpine.data('caja')    la pantalla: registro de ventas con la pistola, libro del día, gastos, entregas y traslados,
                          base y cuadre, cierre, reapertura, filtro (Ctrl+F), otro día.
   Alpine.store('caja')   lo que leen el encabezado y la banda de base.html (fuera del x-data de la página): título,
                          estado, contadores, banda y qué botones se ven. Piden cosas con el evento window
                          `caja-accion` ({que: 'anterior' | 'siguiente' | 'hoy' | 'otro-dia' | 'mes' | 'soportes' | 'reporte'
                          | 'imprimir' | 'cerrar' | 'reabrir' | 'reabrir-y-cerrar'}).

   Pedidos: GET /api/caja/<fecha> (el día con todo: services/caja.resumen_dia + avisos, largos de guía, comprobante,
   estado Certipostal), POST /api/caja/<fecha>/base | cerrar | reabrir (devuelven el día), POST /api/movimientos (venta,
   gasto, entrega, traslado; con token_envio), POST /api/movimientos/<id>/anular, POST /api/cartera/cobrar,
   GET /api/guias/<codigo>, /api/terceros/buscar, /api/categorizar, /api/comprobantes/siguiente y /<numero>.

   Dirección: ?movimiento=<id> resalta esa fila; ?guia=<número> (Buscar guía) la deja escrita y consultada, con el
   cursor en Valor; ?cerrar=1 (Inicio) abre el cierre si la caja está abierta; ?fecha= (buscador). Al cargar el día la
   dirección queda limpia (/caja o /caja/<fecha>).

   Teclado (ui.md §1.6): la pistola funciona con el cursor en cualquier campo de la página (LectorCodigo en modo
   documento: el campo vuelve a su texto y la lectura es la guía siguiente; FRO-02). F1 a F9: forma de pago (F4 =
   crédito; Enter sobre la guía de un crédito sin pagar registra su pago). Ctrl+G gasto, Ctrl+E entrega o traslado,
   Ctrl+F buscar en el día, Ctrl+Z deshacer la última venta, Alt+← y Alt+→ día anterior y siguiente, Ctrl+P imprime la
   hoja del día (registrada aquí: con menos de 1760 px «Imprimir» está en el menú «Más»).
   En el libro: flechas, Inicio y Fin, Enter abre, Supr anula, Esc vuelve a la guía.
   ===================================================================================================================== */
'use strict';

/* Texto con partes en negrita y cifras de dinero, sin innerHTML: ['La guía ', {b: '123'}, ' vale ', {p: 14000}].
   Lo usan la línea de estado de la guía y la banda del día. */
function cajaPartes(el, partes) {
  if (!el) return;
  el.replaceChildren();
  for (const p of partes || []) {
    if (p === null || p === undefined || p === '') continue;
    if (typeof p !== 'object') { el.append(String(p)); continue; }
    if ('b' in p) {
      const s = document.createElement('strong');
      s.textContent = String(p.b ?? '');
      el.append(s);
    } else if ('p' in p) {
      const s = document.createElement('span');
      _pintarPesos(s, p.p);
      el.append(s);
    }
  }
}

(function () {
  const MOTIVO_DESHACER = 'Deshecho al registrar';
  const CLAVE_RAPIDO = 'caja.rapido';
  const RUTA_DIA = /^\/caja\/(\d{4}-\d{2}-\d{2})\/?$/;
  const AVISO_SALIDAS = 30;      // alto del renglón «Hay más abajo» (caja.css, .salidas-mas: min-height)

  const sinTildes = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase().trim();
  const cifras = t => String(t ?? '').replace(/\D/g, '');
  /* La clave con que el servidor une los nombres de clientes (util.normalizar_nombre y util._TITULOS): mayúsculas, sin
     tildes, sin puntuación ni títulos. La deuda del cliente se busca con ella (QA1-cajero-10) */
  const TITULOS = new Set(['DR', 'DRA', 'DOCTOR', 'DOCTORA', 'SR', 'SRA', 'SENOR', 'SENORA', 'SENORITA', 'DON', 'DONA', 'DEBE', 'LIC']);
  const claveNombre = t => String(t ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toUpperCase()
    .replace(/[^A-Z0-9 ]+/g, ' ').split(/\s+/).filter(p => p && !TITULOS.has(p)).join(' ');

  /* Doble clic en un botón que abre un cuadro («Agregar», «Cerrar caja», «Soportes», el calendario, «Registrarla otra
     vez»…): el primer clic lo abre y el segundo caía en el velo y lo cerraba. En la caja, un clic que es parte de un
     doble clic no cierra nada al caer en el velo; un clic suelto sí (Dialogos). Va en la captura de window, que corre
     antes que la de document, donde escucha Dialogos. */
  window.addEventListener('click', e => {
    if (e.detail > 1 && e.target instanceof Element && e.target.classList.contains('velo')) {
      e.stopPropagation();
      e.preventDefault();
    }
  }, true);

  /* «martes 3 de diciembre» (con el año si no es el de hoy) */
  function diaSinAnio(iso, hoy) {
    const t = fechaLarga(iso);
    return t && hoy && iso.slice(0, 4) === hoy.slice(0, 4) ? t.replace(/ de \d{4}$/, '') : t;
  }

  /* Título del encabezado en pantallas de menos de 1600 px: sin el año, si es el de hoy; de otro año, sin el día de la
     semana, que dice la banda (R2-10: «Miércoles 30 de septiembre de 2025» y los botones con su rótulo completo no
     cabían a 1366 px y el estado se cortaba). caja.html arma el mismo título antes de que llegue el día */
  function tituloCorto(iso, hoy) {
    const t = fechaTitulo(iso);
    if (!t || !hoy) return t;
    return iso.slice(0, 4) === hoy.slice(0, 4) ? t.replace(/ de \d{4}$/, '') : t.replace(/^\S+ /, '');
  }

  function esEntrega(m) { return m.categoria_clave === 'propietaria' || m.origen === 'cierre'; }

  /* «cuatro mil ochocientos cincuenta millones cincuenta mil pesos»: en la pregunta de una base desproporcionada, la
     cifra dicha en palabras deja ver los ceros de más (QA1-cajero-01) */
  function pesosEnPalabras(v) {
    const n = Math.round(Math.abs(Number(v) || 0));
    const U = ['', 'un', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve', 'diez', 'once', 'doce', 'trece',
      'catorce', 'quince', 'dieciséis', 'diecisiete', 'dieciocho', 'diecinueve', 'veinte', 'veintiún', 'veintidós',
      'veintitrés', 'veinticuatro', 'veinticinco', 'veintiséis', 'veintisiete', 'veintiocho', 'veintinueve'];
    const D = ['', '', '', 'treinta', 'cuarenta', 'cincuenta', 'sesenta', 'setenta', 'ochenta', 'noventa'];
    const C = ['', 'ciento', 'doscientos', 'trescientos', 'cuatrocientos', 'quinientos', 'seiscientos', 'setecientos',
      'ochocientos', 'novecientos'];
    const cientos = x => {                    // 1 a 999
      if (x === 100) return 'cien';
      const r = x % 100;
      const decenas = r < 30 ? U[r] : D[Math.floor(r / 10)] + (r % 10 ? ' y ' + U[r % 10] : '');
      return [C[Math.floor(x / 100)], decenas].filter(Boolean).join(' ');
    };
    const miles = x => {                      // 1 a 999.999
      const m = Math.floor(x / 1000), r = x % 1000;
      return [m ? (m === 1 ? 'mil' : cientos(m) + ' mil') : '', r ? cientos(r) : ''].filter(Boolean).join(' ');
    };
    if (!n) return 'cero pesos';
    const millones = Math.floor(n / 1e6), resto = n % 1e6;
    const texto = [millones ? (millones === 1 ? 'un millón' : miles(millones) + ' millones') : '', resto ? miles(resto) : '']
      .filter(Boolean).join(' ');
    return texto + (resto ? '' : ' de') + (n === 1 ? ' peso' : ' pesos');
  }

  /* Banda de un día que no es hoy (antes de tener los datos del día) */
  function bandaOtroDia(fecha, hoy) {
    if (!fecha || fecha === hoy) return null;
    const futuro = fecha > hoy;
    return {
      clase: '', ico: 'calendario',
      partes: ['Está en la caja del ', { b: diaSinAnio(fecha, hoy) }, futuro ? ' (todavía no llega).' : ' (no es hoy).'],
      botones: [{ que: 'hoy', texto: 'Ir a hoy' }],
    };
  }

  /* Fecha con que abre la pantalla: la de la ruta, o ?fecha= (enlaces del buscador), o hoy */
  function fechaDeLaPagina(hoy) {
    const ruta = RUTA_DIA.exec(location.pathname);
    if (ruta && fechaRazonable(ruta[1])) return ruta[1];
    const q = new URLSearchParams(location.search).get('fecha');
    if (q && fechaRazonable(q)) return q;
    return hoy;
  }

  document.addEventListener('alpine:init', () => {
    const hoy = hoyISO();
    const fecha = document.getElementById('caja') ? fechaDeLaPagina(hoy) : hoy;

    Alpine.store('caja', {
      listo: false, fecha, hoy,
      titulo: fechaTitulo(fecha), tituloCorto: tituloCorto(fecha, hoy), esHoy: fecha === hoy, haySiguiente: fecha < hoy,
      textoAnterior: diaSinAnio(sumarDias(fecha, -1), hoy), textoSiguiente: diaSinAnio(sumarDias(fecha, 1), hoy),
      estado: { texto: '', clase: '' }, nSoportes: 0, puedeCerrar: false, puedeReabrir: false, reporte: '',
      banda: bandaOtroDia(fecha, hoy),
    });

    Alpine.data('caja', () => ({
      /* ---------------------------------------------------------------- estado */
      r: null, cat: null,
      fecha, hoy, pidiendo: fecha,
      esAdmin: false,
      carga: estadoCarga(),
      ventas: [], salidas: { gasto: [], entrega: [], traslado: [] }, traslados: [],
      pagos: [],
      nuevoId: null, elegidoId: null,

      // registro de la venta
      v: null, rapido: false, masDatos: false,
      estadoGuia: '', guiaConsultada: '', previo: null, reporteGuia: null, porEscaner: false, autollenado: {}, _antes: null,
      falta: '', guardando: false, _enCurso: null, tokenVenta: tokenEnvio(), tokenCobro: tokenEnvio(),
      linea: null, clientes: [], deuda: null, _relojClientes: null, _deshaciendo: false, _deshecha: null,
      otraVez: '',          // la guía repetida que se aceptó registrar otra vez («Sí»): vale hasta registrarla o cambiarla

      // filtro del día
      filtroAbierto: false, filtro: '',

      // gastos y entregas: la lista termina en un renglón entero y «Hay más abajo» va debajo (R2-03, medirSalidas)
      salidasCorte: false, salidasMas: false,

      // base
      base: null, baseSucia: false, guardandoBase: false, baseGuardada: false, _relojBase: null,

      // diálogos
      gastoAbierto: false, g: null, gFalta: '', catManual: false, comprobanteInfo: null, comprobantePropuesto: '',
      gArchivos: [], guardandoGasto: false, tokenGasto: tokenEnvio(), pareceEntrega: false, entregaVieja: false,
      entregaAbierta: false, t: null, tFalta: '', guardandoEntrega: false, tokenEntrega: tokenEnvio(),
      cierreAbierto: false, ci: null, ciError: '', ciFalta: '', cerrando: false, ciPrevio: null, _ciInicial: '',
      otroDiaAbierto: false, otro: { fecha: null, error: '' },

      /* ---------------------------------------------------------------- arranque */
      init() {
        const d = this.$el.dataset;
        this.esAdmin = d.admin === '1';
        this.v = this.ventaVacia();
        this.g = this.gastoVacio();
        this.t = this.entregaVacia();
        this.ci = this.cierreVacio();
        this.linea = this.lineaVacia();
        try { this.rapido = localStorage.getItem(CLAVE_RAPIDO) === '1'; } catch (e) { this.rapido = false; }
        const q = new URLSearchParams(location.search);
        const mov = Number(q.get('movimiento'));
        this.elegidoId = Number.isFinite(mov) && mov > 0 ? mov : null;
        // Llegar con algo por hacer (la dirección se limpia sola al cargar el día, en aplicar):
        //   ?guia=<número>  desde Buscar guía, «Registrar en la caja de hoy»: la guía queda escrita y consultada
        //   ?cerrar=1       desde Inicio, «Cerrar caja»: abre el cierre si la caja está abierta
        this._alAbrir = { guia: (q.get('guia') || '').trim().slice(0, 40), cerrar: q.get('cerrar') === '1' };

        this.$watch('rapido', v => {
          try { localStorage.setItem(CLAVE_RAPIDO, v ? '1' : '0'); } catch (e) { /* sin almacenamiento */ }
          if (this.linea.reposo) this.ponerLinea(this.lineaReposo());
        });
        this.$watch('v.valor', () => {
          if (this.estadoGuia === 'encontrada') this.ponerLinea(this.lineaEncontrada());
          // QA1-cajero-13: con el valor escrito, la línea de la guía nueva dice el paso siguiente
          if (this.estadoGuia === 'nueva' && this.linea.nueva) this.ponerLinea(this.lineaNueva(this.v.guia.trim(), true));
        });
        this.$watch('v.es_credito', () => this.revisarDeuda());

        LectorCodigo.escuchar(codigo => this.siguienteGuia(codigo), { modo: 'documento' });
        this.registrarAtajos();
        this.vigilarSalidas();
        cambioDeDia((nuevo, antes) => this.alCambiarDia(nuevo, antes));
        alRecuperarFoco(() => this.recargar(true), 60);

        this.cargarCatalogos();
        this.cargar(this.fecha, { enfocar: true }).then(ok => { if (ok) this.hacerAlAbrir(); });
      },

      hacerAlAbrir() {
        const p = this._alAbrir;
        this._alAbrir = null;
        if (!p || !this.r) return;
        if (p.guia) {
          if (!this.puedeRegistrar()) {
            this.ponerLinea({ clase: 'es-alerta', ico: 'alerta', partes: ['No se puso la guía ', { b: p.guia }, ': ' + this.textoSinRegistro()] });
            return;
          }
          this.v.guia = p.guia;
          this.guiaLista();
          return;
        }
        if (p.cerrar && !this.r.cerrado && !this.r.mes_cerrado) this.abrirCierre();
      },

      registrarAtajos() {
        for (let i = 1; i <= 9; i++) {
          const tecla = 'F' + i;
          Atajos.registrar({
            tecla, mostrar: i === 1,
            descripcion: i === 1 ? 'Forma de pago de la venta (F1 a F9; F4 es crédito)' : '',
            accion: () => this.teclaPago(tecla),
          });
        }
        Atajos.registrar({ tecla: 'Ctrl+G', descripcion: 'Agregar un gasto del negocio', accion: () => this.abrirGasto() });
        Atajos.registrar({ tecla: 'Ctrl+E', descripcion: 'Agregar una entrega a la propietaria o un traslado',
          accion: () => this.abrirEntrega() });
        Atajos.registrar({ tecla: 'Ctrl+F', descripcion: 'Buscar en la caja del día', accion: () => this.abrirFiltro() });
        Atajos.registrar({ tecla: 'Ctrl+Z', descripcion: 'Deshacer la venta recién registrada', enCampo: 'vacio',
          accion: () => { if (this.linea.deshacer) this.deshacer(this.linea.deshacer, this.linea.deshacerQue); } });
        Atajos.registrar({ tecla: 'Alt+ArrowLeft', descripcion: 'Día anterior',
          accion: () => this.irA(sumarDias(this.pidiendo, -1)) });
        Atajos.registrar({ tecla: 'Alt+ArrowRight', descripcion: 'Día siguiente', accion: () => this.pasoSiguiente() });
        // R2-10: con menos de 1760 px «Imprimir» va en el menú «Más» y no hay un botón a la vista con data-imprimir (el
        // Ctrl+P de todo el programa diría que la pantalla no tiene documento): la caja imprime su hoja
        Atajos.registrar({ tecla: 'Ctrl+P', descripcion: 'Imprimir la hoja de la caja del día',
          accion: () => this.accion({ que: 'imprimir' }) });
      },

      async cargarCatalogos() {
        try {
          this.cat = await api('/api/catalogos');
          this.armarPagos();
        } catch (e) {
          if (e.sesion) avisarError(e);      // sin catálogos, las formas de pago salen de las cuentas del día
        }
      },

      /* ---------------------------------------------------------------- carga del día */
      async cargar(fecha = this.pidiendo, { enfocar = false, silencioso = false } = {}) {
        const pedido = ultimoPedido('caja-dia');
        const antes = this.fecha;
        this.pidiendo = fecha;
        if (fecha !== antes || !this.r) this.sincronizar();
        let fallo = null;
        const r = await this.carga.correr(async () => {
          try { return await api('/api/caja/' + fecha, { unico: 'caja-dia' }); } catch (e) { fallo = e; throw e; }
        });
        if (!pedido.vigente()) return false;
        if (r === undefined) {
          if (!fallo || fallo.viejo) return false;
          if (this.r && (fallo.status === 403 || fallo.status === 400 || fallo.status === 404)) {
            // F15 o una fecha que no sirve: se queda en el día que estaba
            this.carga.error = '';
            this.pidiendo = this.fecha;
            this.sincronizar();
            avisar(fallo.message, { tipo: 'atencion', detalle: 'Sigue en la caja del ' + diaSinAnio(this.fecha, this.hoy) + '.' });
            return false;
          }
          if (this.r) {
            this.carga.error = '';
            if (fecha !== this.fecha) { this.pidiendo = this.fecha; this.sincronizar(); }
            if (!silencioso) {
              avisar('No se pudo cargar la caja', { tipo: 'error', detalle: fallo.message,
                accion: { texto: 'Reintentar', icono: 'refrescar', fn: () => this.cargar(fecha, { enfocar }) } });
            }
          }
          return false;
        }
        this.aplicar(r);
        if (enfocar) this.enfocarGuia();
        return true;
      },

      recargar(silencioso = false) { return this.cargar(this.pidiendo, { silencioso }); },

      /* Pone en la pantalla un día que llegó (de GET o de un POST que lo devuelve). Una respuesta de otro día (la base
         que se guardaba mientras se pedía otro día) no pisa lo que se ve. */
      aplicar(r) {
        if (!r || r.fecha !== this.pidiendo) return false;
        const otroDia = r.fecha !== this.fecha || !this.r;
        this.r = r;
        this.fecha = r.fecha;
        const url = r.fecha === this.hoy ? '/caja' : '/caja/' + r.fecha;
        if (location.pathname + location.search !== url) history.replaceState(history.state, '', url);
        if (otroDia || !this.baseSucia) { this.base = r.base_inicial; this.baseSucia = false; }
        this.prepararFilas();
        if (!this.cat) this.armarPagos();
        this.sincronizar();
        if (this.linea.reposo) this.ponerLinea(this.lineaReposo());
        if (this.elegidoId) this.$nextTick(() => this.mostrarFila(this.elegidoId));
        return true;
      },

      /* Lo que leen el encabezado y la banda (Alpine.store('caja')) */
      sincronizar() {
        const s = Alpine.store('caja');
        const f = this.pidiendo;
        const r = this.r && this.r.fecha === f ? this.r : null;
        Object.assign(s, {
          fecha: f, hoy: this.hoy, titulo: fechaTitulo(f), tituloCorto: tituloCorto(f, this.hoy), esHoy: f === this.hoy,
          haySiguiente: f < this.hoy,
          textoAnterior: diaSinAnio(sumarDias(f, -1), this.hoy), textoSiguiente: diaSinAnio(sumarDias(f, 1), this.hoy),
          estado: r ? this.estadoDia(r) : { texto: '', clase: '' },
          nSoportes: r ? (r.adjuntos_dia || []).length : 0,
          puedeCerrar: !!r && !r.cerrado && !r.mes_cerrado && f <= this.hoy,
          puedeReabrir: !!r && r.cerrado && this.esAdmin && !r.mes_cerrado,
          reporte: r && r.certipostal && r.certipostal.estado === 'diferencias' && r.certipostal.diferencias
            ? numero(r.certipostal.diferencias) : '',
          banda: r ? this.armarBanda(r) : bandaOtroDia(f, this.hoy),
          listo: !!r,
        });
      },

      estadoDia(r) {
        if (r.mes_cerrado) return { texto: 'Mes cerrado', clase: 'estado-bien' };
        if (r.cerrado) {
          // QA1-cifras-02: también cuando lo que cambió es la base (el día anterior cambió o se cerró de nuevo)
          if (r.cambios_tras_cierre || r.base_tras_cierre) return { texto: 'Cambió tras el cierre', clase: 'estado-alerta' };
          const dif = r.cierre && r.cierre.diferencia;
          if (dif) return { texto: 'Cerrada con diferencia', clase: 'estado-error' };
          return { texto: 'Caja cerrada', clase: 'estado-bien' };
        }
        if (r.fecha > this.hoy) return { texto: 'Todavía no llega', clase: '' };
        if (r.reapertura) return { texto: 'Reabierta', clase: 'estado-alerta' };
        if (r.fecha === this.hoy) return { texto: 'Caja abierta', clase: 'estado-activo' };
        return { texto: 'Sin cerrar', clase: 'estado-alerta' };
      },

      armarBanda(r) {
        const f = r.fecha, hoy = this.hoy, dia = diaSinAnio(f, hoy);
        const irHoy = f !== hoy ? [{ que: 'hoy', texto: 'Ir a hoy' }] : [];
        const noHoy = f === hoy ? '' : ' (no es hoy)';
        if (r.mes_cerrado) {
          const m = r.mes_cerrado;
          const fuerte = (m.nombre || 'El mes') + ' está cerrado';
          const resto = m.mensaje && m.mensaje.startsWith(fuerte) ? m.mensaje.slice(fuerte.length) : '. Solo se puede consultar.';
          return { clase: 'banda-cerrado', ico: 'candado', partes: [{ b: fuerte }, resto], botones: irHoy };
        }
        if (r.cerrado) {
          const c = r.cambios_tras_cierre;
          const b = r.base_tras_cierre;
          const rehacer = [...(this.esAdmin ? [{ que: 'reabrir-y-cerrar', texto: 'Reabrir y cerrar de nuevo' }] : []), ...irHoy];
          // QA1-cifras-02: se cerró con la base que se proponía entonces y hoy la propuesta es otra (el día anterior
          // cambió después de su cierre): la diferencia guardada ya no es la de ahora
          const deBase = b ? [{ b: 'La base de este día cambió después del cierre' }, ': se cerró con ', { p: b.base_al_cerrar },
            ' y ahora es ', { p: b.base_ahora }, '; con ella, ',
            ...(b.diferencia_ahora ? [b.diferencia_ahora < 0 ? 'faltan ' : 'sobran ', { p: Math.abs(b.diferencia_ahora) }] : ['cuadra']),
            '.'] : [];
          if (c) {
            return {
              clase: '', ico: 'alerta',
              partes: ['Este día se modificó después del cierre: al cerrar debía haber ', { p: c.esperado_al_cerrar },
                '; con los cambios, ', { p: c.esperado_ahora }, '.', ...(b ? [' ', ...deBase] : [])],
              botones: rehacer,
            };
          }
          if (b) return { clase: '', ico: 'alerta', partes: deBase, botones: rehacer };
          const cual = f === hoy ? ['La caja de hoy está cerrada'] : ['La caja del ', { b: dia }, ' está cerrada' + noHoy];
          if (this.esAdmin) {      // «Reabrir la caja» está en el encabezado
            return { clase: 'banda-cerrado', ico: 'candado',
              partes: [...cual, '. Lo que registre o corrija queda como cambio después del cierre.'], botones: irHoy };
          }
          return { clase: 'banda-cerrado', ico: 'candado',
            partes: [...cual, '. Para cambiar algo, pida a la administradora que la reabra.'], botones: irHoy };
        }
        const re = r.reapertura;
        const textoRe = re && re.en ? 'Se reabrió el ' + marcaTiempo(re.en) + (re.por ? ' (' + re.por + ')' : '')
          + (re.motivo ? ': ' + re.motivo : '') : 'Se reabrió';
        if (f > hoy) return bandaOtroDia(f, hoy);
        if (f !== hoy) {
          return { clase: '', ico: 'calendario',
            partes: ['Está en la caja del ', { b: dia }, ' (no es hoy).', re ? ' ' + textoRe + '. Ciérrela de nuevo cuando termine.' : ''],
            botones: irHoy };
        }
        if (re) {
          return { clase: 'banda-info', ico: 'info', partes: [textoRe + '. ', { b: 'Ciérrela de nuevo cuando termine.' }],
            botones: [] };
        }
        return null;
      },

      /* Filas del libro y de la columna de gastos, ya armadas (no se tocan los movimientos) */
      prepararFilas() {
        const ventas = [], salidas = { gasto: [], entrega: [], traslado: [] };
        let n = 0;
        for (const m of this.r.movimientos || []) {
          if (m.tipo === 'ingreso') {
            const recaudo = m.categoria_clave === 'recaudo';
            if (!recaudo && !m.anulado) n += 1;
            ventas.push(this.filaVenta(m, recaudo || m.anulado ? '' : String(n)));
          } else if (m.tipo === 'egreso') {
            salidas[esEntrega(m) ? 'entrega' : 'gasto'].push(this.filaSalida(m));
          } else {
            salidas.traslado.push(this.filaSalida(m));
          }
        }
        ventas.reverse();                  // lo último arriba
        this.ventas = ventas;
        this.salidas = salidas;
        this.traslados = salidas.traslado;
      },

      filaVenta(m, n) {
        const recaudo = m.categoria_clave === 'recaudo';
        let det1 = '', det2 = '';
        if (recaudo) det1 = 'Pago de crédito' + (m.tercero ? ' de ' + m.tercero : '');
        else if (m.es_credito) { det1 = m.tercero || 'Sin cliente'; det2 = m.destino ? ' · ' + m.destino : ''; }
        else if (m.destino || m.destinatario) {
          det1 = m.destino || 'Para ' + m.destinatario;
          det2 = m.destino && m.destinatario ? ' · para ' + m.destinatario : '';
        } else if (m.descripcion) det1 = m.descripcion;
        else if (m.categoria_clave && m.categoria_clave !== 'envios') det1 = m.categoria || '';
        let pago = m.cuenta || '', punto = '';
        if (m.es_credito) {
          const pagado = !!(m.cobrado_en || m.pagado_con_id);
          pago = pagado ? 'Crédito pagado' : 'Crédito';
          punto = pagado ? 'punto-bien' : 'punto-alerta';
        }
        const guia = m.guia || (m.comprobante ? 'Recibo ' + m.comprobante : '—');
        const titulo = m.anulado ? 'Anulada' + (m.motivo_anulacion ? ': ' + m.motivo_anulacion : '') : '';
        return {
          id: m.id, m, n, guia, det1, det2, pago, punto, titulo,
          hora: m.importacion_id ? '—' : (hora(m.creado_en) || '—'),
          texto: sinTildes([m.guia, m.orden, m.comprobante, m.tercero, m.destino, m.destinatario, m.descripcion,
            m.cuenta, pago, det1].filter(Boolean).join(' ')),
          valorCifras: cifras(m.valor),
        };
      },

      filaSalida(m) {
        let concepto;
        if (m.tipo === 'transferencia') concepto = m.descripcion || 'De ' + (m.cuenta || '') + ' a ' + (m.cuenta_destino || '');
        else if (esEntrega(m)) concepto = m.descripcion || (m.origen === 'cierre' ? 'Entrega al cerrar la caja' : 'Entrega a la propietaria');
        else concepto = m.descripcion || m.categoria || 'Gasto';
        if (m.tipo === 'egreso' && m.tercero && !sinTildes(concepto).includes(sinTildes(m.tercero))) concepto += ' · ' + m.tercero;
        const cta = m.tipo === 'transferencia' ? (m.cuenta_destino || '') : (m.cuenta || '');
        // El concepto va completo en el título: en la columna se corta con «…» cuando es largo
        const partes = [concepto, m.anulado ? 'Anulado' + (m.motivo_anulacion ? ': ' + m.motivo_anulacion : '') : ''];
        if (m.comprobante) partes.push('Comprobante ' + m.comprobante);
        if (m.categoria && m.tipo === 'egreso' && !esEntrega(m)) partes.push(m.categoria);
        if (m.tipo === 'transferencia') partes.push('De ' + (m.cuenta || '') + ' a ' + (m.cuenta_destino || ''));
        if (m.n_adjuntos) partes.push(plural(m.n_adjuntos, 'soporte adjunto', 'soportes adjuntos'));
        return {
          id: m.id, m, concepto, cta,
          titulo: partes.filter(Boolean).join(' · '),
          texto: sinTildes([concepto, m.tercero, m.comprobante, m.categoria, m.cuenta, m.cuenta_destino, m.guia].filter(Boolean).join(' ')),
          valorCifras: cifras(m.valor),
        };
      },

      /* ---------------------------------------------------------------- días */
      async irA(fecha, { enfocar = true } = {}) {
        if (!fecha || !fechaRazonable(fecha)) return;
        if (fecha > this.hoy) {
          avisar('Ese día todavía no llega', { tipo: 'info', detalle: 'La caja llega hasta hoy, ' + fechaLarga(this.hoy) + '.' });
          return;
        }
        if (fecha === this.pidiendo && this.r && this.r.fecha === fecha) { if (enfocar) this.enfocarGuia(); return; }
        this.cerrarFiltro(false);
        this.nuevoId = null;
        this.elegidoId = null;
        await this.cargar(fecha, { enfocar });
      },

      pasoSiguiente() {
        if (this.pidiendo >= this.hoy) return;
        this.irA(sumarDias(this.pidiendo, 1));
      },

      /* FRO-04: el programa quedó abierto de un día para otro */
      alCambiarDia(nuevo, antes) {
        const estabaEnHoy = this.pidiendo === antes;
        this.hoy = nuevo;
        if (!estabaEnHoy) { this.sincronizar(); return; }
        avisar('Cambió el día', {
          tipo: 'atencion', ms: 0,
          detalle: 'La caja pasó a hoy, ' + fechaLarga(nuevo) + '. Lo que registre queda en el día nuevo.',
          accion: { texto: 'Volver al ' + diaSinAnio(antes, nuevo), icono: 'calendario', fn: () => this.irA(antes) },
        });
        // Mientras llega el día nuevo el formulario se apaga y el cursor se cae: al llegar vuelve al valor si hay una
        // venta escrita («Revísela y presione Enter») o a la guía, salvo que la persona ya esté en otro lado
        this.irA(nuevo, { enfocar: false }).then(() => {
          const f = document.activeElement;
          if (Dialogos.abierto() || (f && f !== document.body)) return;
          if (this.v.guia.trim() || this.v.valor > 0) this.enfocarValor(); else this.enfocarGuia();
        });
      },

      abrirOtroDia() {
        this.otro = { fecha: this.pidiendo, error: '' };
        this.otroDiaAbierto = true;
        this.$nextTick(() => { const el = this.$refs.otroFecha; if (el) el.select(); });
      },

      irDesdeDialogo(fecha) {
        const el = this.$refs.otroFecha;
        let f = fecha;
        if (el && fecha === this.otro.fecha) {          // lo escrito en el campo, aunque no haya salido de él
          const escrito = el.value.trim();
          const leida = escrito ? leerFecha(escrito) : null;
          if (escrito && !leida) { this.otro.error = 'Escriba la fecha como 28/05/2025 o 280525.'; el.focus(); return; }
          if (leida) f = leida;
        }
        if (!f || !fechaRazonable(f)) { this.otro.error = 'Revise la fecha: ' + (el ? el.value : ''); return; }
        if (f > this.hoy) { this.otro.error = 'Ese día todavía no llega. La caja llega hasta hoy.'; return; }
        this.otroDiaAbierto = false;
        this.irA(f);
      },

      diaCorto(iso) { return fechaBreve(iso); },

      /* ---------------------------------------------------------------- acciones del encabezado y la banda */
      accion(d) {
        const que = d && d.que;
        switch (que) {
          case 'anterior': return this.irA(sumarDias(this.pidiendo, -1));
          case 'siguiente': return this.pasoSiguiente();
          case 'hoy': return this.irA(this.hoy);
          case 'otro-dia': return this.abrirOtroDia();
          case 'mes':
            location.href = '/caja/mes/' + this.pidiendo.slice(0, 7) + '?dia=' + this.pidiendo;
            return undefined;
          case 'soportes':
            return abrirSoportes({ fecha: this.fecha, titulo: 'Soportes del ' + diaSinAnio(this.fecha, this.hoy) });
          case 'reporte': return this.abrirReporte();
          case 'imprimir': return imprimir('/imprimir/caja/' + this.fecha);
          case 'cerrar': return this.abrirCierre();
          case 'reabrir': return this.reabrir();
          case 'reabrir-y-cerrar': return this.reabrir({ yCerrar: true });
          default: return undefined;
        }
      },

      abrirReporte() { abrirComparacionReporte(this.fecha); },

      alAplicarReporte(d) {
        if (!d || !d.fecha || d.fecha === this.fecha) this.recargar(true);
      },

      alGuardarMovimiento() { this.recargar(true); },

      /* ---------------------------------------------------------------- permisos de la pantalla */
      cerrado() { return !!(this.r && this.r.cerrado); },
      puedeRegistrar() {
        const r = this.r;
        return !!r && r.fecha === this.pidiendo && !r.mes_cerrado && !(r.cerrado && !this.esAdmin) && r.fecha <= this.hoy;
      },
      puedeModificar() {
        const r = this.r;
        return !!r && !r.mes_cerrado && !(r.cerrado && !this.esAdmin);
      },
      puedeBase() {
        const r = this.r;
        return !!r && !r.cerrado && !r.mes_cerrado && r.fecha <= this.hoy && r.fecha === this.pidiendo;
      },
      textoSinRegistro() {
        const r = this.r;
        if (!r) return '';
        if (r.mes_cerrado) return (r.mes_cerrado.nombre || 'El mes') + ' está cerrado: solo se puede consultar.';
        if (r.cerrado && !this.esAdmin) return 'La caja de este día está cerrada: solo se puede consultar.';
        if (r.fecha > this.hoy) return 'Ese día todavía no llega.';
        return '';
      },
      esHoy() { return this.fecha === this.hoy; },

      /* ---------------------------------------------------------------- formas de pago (CJ3, CJ11) */
      armarPagos() {
        const fuente = this.cat && this.cat.cuentas ? this.cat.cuentas
          : (this.r ? this.r.totales.por_cuenta.filter(c => c.activa)
            .map(c => ({ id: c.cuenta_id, nombre: c.cuenta, atajo: c.atajo, clave: c.clave, tipo: c.tipo })) : []);
        // Cada cuenta con la tecla guardada en Configuración › Cuentas (cuentas.atajo), la misma que muestra esa tabla.
        // La que no tiene tecla (o la tiene repetida, o en F4, que es Crédito) no recibe otra: se elige con un clic (R2-09).
        const usadas = new Set(['F4']);
        const lista = fuente.map(c => {
          const a = Atajos.normalizar(c.atajo || '');
          const tecla = /^F[1-9]$/.test(a) && !usadas.has(a) ? a : '';
          if (tecla) usadas.add(tecla);
          return { clave: 'c' + c.id, id: c.id, nombre: c.nombre, tecla, credito: false, cuentaClave: c.clave, tipo: c.tipo };
        });
        lista.push({ clave: 'credito', id: null, nombre: 'Crédito', tecla: 'F4', credito: true });
        const orden = k => (k ? Number(k.slice(1)) : 99);
        lista.sort((a, b) => orden(a.tecla) - orden(b.tecla));
        this.pagos = lista;
        if (!this.v.es_credito && !lista.some(p => !p.credito && p.id === this.v.cuenta_id)) this.v.cuenta_id = this.cuentaEfectivo();
      },

      cuentaEfectivo() {
        const cuentas = this.pagos.filter(p => !p.credito);
        const caja = this.r && this.r.cuenta_caja;
        const p = (caja && cuentas.find(c => c.id === caja.id)) || cuentas.find(c => c.cuentaClave === 'efectivo')
          || cuentas.find(c => c.tipo === 'efectivo') || cuentas[0];
        return p ? p.id : null;
      },

      cuentasActivas() {
        if (this.cat && this.cat.cuentas) return this.cat.cuentas;
        return this.pagos.filter(p => !p.credito).map(p => ({ id: p.id, nombre: p.nombre }));
      },
      nombreCuenta(id) { const c = this.cuentasActivas().find(x => x.id === id); return c ? c.nombre : ''; },

      esPago(p) { return p.credito ? !!this.v.es_credito : (!this.v.es_credito && this.v.cuenta_id === p.id); },
      pagoActual() { return this.pagos.find(p => this.esPago(p)) || null; },

      elegirPago(p) {
        if (!p) return;
        this.falta = '';
        if (p.credito) {
          this.v.es_credito = true;
          this.$nextTick(() => { const el = this.$refs.cliente; if (el && !this.v.cliente) el.focus(); });
        } else {
          // el cliente del crédito se esconde: el cursor no se puede quedar en un campo escondido
          const enCliente = document.activeElement && document.activeElement.id === 'caja-cliente' && !this.masDatos;
          this.v.es_credito = false;
          this.v.cuenta_id = p.id;
          if (enCliente) { if (this.v.guia.trim()) this.enfocarValor(); else this.enfocarGuia(); }
        }
      },

      teclaPago(tecla) {
        const p = this.pagos.find(x => x.tecla === tecla);
        if (!p || !this.puedeRegistrar()) return;
        this.elegirPago(p);
      },

      /* Flechas dentro de las formas de pago (grupo de radios) */
      teclaPagos(e) {
        const mover = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
        if (!mover && e.key !== 'Home' && e.key !== 'End') return;
        e.preventDefault();
        const i = Math.max(0, this.pagos.findIndex(p => this.esPago(p)));
        let j = e.key === 'Home' ? 0 : e.key === 'End' ? this.pagos.length - 1 : (i + mover + this.pagos.length) % this.pagos.length;
        this.elegirPago(this.pagos[j]);
        this.$nextTick(() => {
          const b = this.$refs.pagos && this.$refs.pagos.querySelector('[data-clave="' + this.pagos[j].clave + '"]');
          if (b) b.focus();
        });
      },

      alternarMasDatos() {
        this.masDatos = !this.masDatos;
        if (this.masDatos) this.$nextTick(() => { const el = document.getElementById('caja-cliente'); if (el) el.focus(); });
      },

      /* ---------------------------------------------------------------- registro de la venta */
      ventaVacia(pago) {
        const p = pago || { es_credito: false, cuenta_id: this.pagos.length ? this.cuentaEfectivo() : null };
        return { guia: '', valor: null, orden: '', cliente: '', destino: '', destinatario: '', descripcion: '',
          es_credito: !!p.es_credito, cuenta_id: p.es_credito ? null : p.cuenta_id };
      },

      /* Deja el formulario listo para la venta siguiente. conservarPago: la forma de pago elegida se queda. */
      limpiarVenta(conservarPago = false) {
        const pago = conservarPago ? { es_credito: this.v.es_credito, cuenta_id: this.v.cuenta_id } : null;
        this.v = this.ventaVacia(pago);
        if (!this.v.es_credito && !this.v.cuenta_id) this.v.cuenta_id = this.cuentaEfectivo();
        Object.assign(this, { estadoGuia: '', guiaConsultada: '', previo: null, reporteGuia: null, porEscaner: false,
          falta: '', deuda: null, clientes: [], autollenado: {}, _antes: null, _deshecha: null, otraVez: '' });
        this.tokenVenta = tokenEnvio();
      },

      /* Lo que define la venta escrita: si sigue igual a como quedó al deshacerla, la pistola no la registra sola */
      firmaVenta() {
        const v = this.v;
        return JSON.stringify([v.guia.trim(), v.valor, !!v.es_credito, v.es_credito ? null : v.cuenta_id, v.cliente.trim(),
          v.orden.trim(), v.destino.trim(), v.destinatario.trim(), v.descripcion.trim()]);
      },

      ventaCompleta() {
        return !!this.v.guia.trim() && this.v.valor > 0 && !!this.pagoActual() && (!this.v.es_credito || !!this.v.cliente.trim());
      },

      /* Se escribe otra guía sobre la revisada: lo que trajo el reporte (valor, destino…) se quita, pero se guarda por
         si el campo vuelve a la guía revisada (la pistola leyó con el cursor aquí y el lector le devolvió su texto:
         la lectura es la guía siguiente y la anterior se atiende con su estado, por ejemplo repetida). */
      alEscribirGuia() {
        const g = this.v.guia.trim();
        const s = this._antes;
        if (s && !this.estadoGuia && g === s.guiaConsultada) {
          Object.assign(this, { estadoGuia: s.estadoGuia, guiaConsultada: s.guiaConsultada, previo: s.previo,
            reporteGuia: s.reporteGuia, porEscaner: s.porEscaner, autollenado: s.autollenado, linea: s.linea });
          Object.assign(this.v, s.campos);
          this._antes = null;
          return;
        }
        if (this.estadoGuia && g !== this.guiaConsultada) {
          const campos = {};
          for (const [k, val] of Object.entries(this.autollenado)) {
            if (this.v[k] === val) { campos[k] = val; this.v[k] = k === 'valor' ? null : ''; }
          }
          this._antes = { estadoGuia: this.estadoGuia, guiaConsultada: this.guiaConsultada, previo: this.previo,
            reporteGuia: this.reporteGuia, porEscaner: this.porEscaner, autollenado: this.autollenado, campos, linea: this.linea };
          Object.assign(this, { estadoGuia: '', previo: null, reporteGuia: null, porEscaner: false, autollenado: {} });
          if (!this.linea.deshacer) this.ponerLinea(this.lineaReposo());
        }
      },

      /* Esc en la guía, el valor o la orden: la venta que se escribía se borra (la forma de pago se queda) */
      escapeEnVenta(e) {
        if (!this.v.guia.trim() && !this.v.valor && !this.v.orden.trim()) return;
        e.preventDefault();
        this.limpiarVenta(true);
        this.ponerLinea(this.lineaReposo());
        this.enfocarGuia();
      },

      /* Enter en la guía: si ya se revisó, pasa al valor (o registra si está completa); si no, la revisa */
      enterGuia() {
        const g = this.v.guia.trim();
        if (!g) return;
        if (g === this.guiaConsultada && ['encontrada', 'nueva', 'error'].includes(this.estadoGuia)) {
          if (this.ventaCompleta()) { this.registrarVenta(); return; }
          this.enfocarValor();
          return;
        }
        if (g === this.guiaConsultada && this.estadoGuia === 'repetida') {
          if (this.otraVez === g) {           // ya dijo «Sí, registrarla otra vez»
            if (this.ventaCompleta()) this.registrarVenta(); else this.enfocarValor();
            return;
          }
          if (this.porCobrar()) { this.cobrarPendiente(); return; }
          Sonido.error(); this.seleccionarGuia(); return;
        }
        this.guiaLista();
      },
      /* Enter en el valor registra la venta; con un crédito sin pagar leído, registra su pago (QA1-cajero-12) */
      enterValor() {
        if (this.porCobrar()) { this.cobrarPendiente(); return; }
        this.registrarVenta();
      },
      /* La guía leída es un crédito sin pagar: no es un error (ni se pinta ni suena como tal) y Enter registra el pago.
         Sigue siendo una guía ya registrada: no se vende otra vez y la pistola la deja al leer la siguiente */
      porCobrar() {
        const p = this.previo;
        return this.estadoGuia === 'repetida' && !!p && !!p.es_credito && !p.cobrado_en && !p.pagado_con_id
          && this.otraVez !== this.v.guia.trim() && this.puedeRegistrar();
      },

      /* La pistola leyó una guía con el cursor en cualquier campo (o en ninguno) */
      async siguienteGuia(codigo) {
        codigo = String(codigo || '').trim();
        if (!codigo) return;
        if (!this.r) return;
        if (!this.puedeRegistrar()) {
          Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: ['No se leyó la guía ', { b: codigo }, ': ' + this.textoSinRegistro()] });
          return;
        }
        if (this._enCurso) { try { await this._enCurso; } catch (e) { /* ya se avisó */ } }
        const anterior = this.v.guia.trim();
        if (anterior && anterior !== codigo) {
          // La venta que se deshizo y no se tocó no vuelve sola a la caja: se registra con Enter o al corregirla
          const deshecha = !!this._deshecha && this._deshecha === this.firmaVenta();
          // La repetida se deja (FRO-01), salvo la que se aceptó registrar otra vez: esa es una venta como cualquiera
          const repetida = this.estadoGuia === 'repetida' && this.otraVez !== anterior;
          if (!repetida && this.ventaCompleta() && !deshecha) {
            // FRO-02: la anterior estaba completa: se registra antes de pasar a la nueva
            const ok = await this.registrarVenta({ desdeLectura: true });
            if (!ok) {
              Sonido.error();
              avisar('No se leyó la guía ' + codigo, { tipo: 'atencion', ms: 0,
                detalle: 'La guía ' + anterior + ' no se pudo registrar. Revísela y vuelva a pasar la pistola por la siguiente.' });
              return;
            }
          } else if (!repetida) {
            // FRO-18: la anterior queda a la vista, con sonido de error, hasta que se atienda (la deshecha, sin sonido:
            // el cajero acaba de quitarla)
            if (!deshecha) Sonido.error();
            const datos = { ...this.v };
            const falta = deshecha ? 'La había deshecho.' : !(this.v.valor > 0) ? 'Le faltaba el valor.'
              : (this.v.es_credito && !this.v.cliente.trim() ? 'Le faltaba el cliente del crédito.' : 'Le faltaban datos.');
            avisar('La guía ' + anterior + ' no se registró', { tipo: 'atencion', ms: 0, detalle: falta + ' Se leyó la ' + codigo + '.',
              accion: { texto: 'Volver a ella', icono: 'deshacer', fn: () => this.volverA(datos) } });
          }
          // Si la anterior no se registró (repetida o incompleta), la forma de pago elegida se queda
          this.limpiarVenta(!!this.v.guia.trim());
        }
        // Con la guía vacía (escribió el valor o eligió el pago antes de leer), lo demás se conserva
        this.v.guia = codigo;
        this.porEscaner = true;
        await this.guiaLista({ escaneada: true });
      },

      volverA(datos) {
        this.limpiarVenta(false);
        this.v = { ...this.ventaVacia(), ...datos };
        this.guiaLista({ silenciosa: true });
        this.enfocarValor();
      },

      /* Revisa la guía: repetida (FRO-01: queda seleccionada para que la lectura siguiente la reemplace), en el
         reporte de Certipostal (trae valor, destino y destinatario; F16: avisa si el valor escrito es otro) o nueva
         (F16: largo raro si se escribió a mano). Con «Registro rápido», una guía leída que está en el reporte se
         registra sola. */
      async guiaLista({ escaneada = false, silenciosa = false, desdeRegistro = false } = {}) {
        const guia = this.v.guia.trim();
        if (!guia) { this.enfocarGuia(); return; }
        if (!escaneada && !desdeRegistro && !silenciosa) this.porEscaner = false;
        const pedido = ultimoPedido('caja-guia');
        Object.assign(this, { estadoGuia: 'consultando', guiaConsultada: guia, previo: null, reporteGuia: null, _antes: null,
          otraVez: '' });
        this.ponerLinea({ giro: true, partes: ['Revisando la guía ', { b: guia }, '…'] });
        let r;
        try {
          r = await api('/api/guias/' + encodeURIComponent(guia), { unico: 'caja-guia' });
        } catch (e) {
          if (e.viejo || !pedido.vigente()) return;
          this.estadoGuia = 'error';
          if (e.sesion) { avisarError(e); return; }
          if (!silenciosa) Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', reintentar: true,
            partes: ['No se pudo revisar la guía ', { b: guia }, '. ' + (e.message || '') + ' Puede registrarla igual.'] });
          if (!desdeRegistro) this.enfocarValor();
          return;
        }
        if (!pedido.vigente() || this.v.guia.trim() !== guia) return;
        if (r.guia && r.guia !== guia) { this.v.guia = r.guia; this.guiaConsultada = r.guia; }   // código de impresión
        const g = this.v.guia.trim();
        const previos = (r.movimientos || []).filter(m => !m.anulado && m.tipo === 'ingreso' && m.categoria_clave !== 'recaudo');
        if (previos.length) {
          this.estadoGuia = 'repetida';
          this.previo = previos[previos.length - 1];
          if (!silenciosa && !this.porCobrar()) Sonido.error();
          this.ponerLinea(this.lineaRepetida(g, this.previo));
          this.seleccionarGuia();
          return;
        }
        if (r.plataforma) {
          const rep = r.plataforma;
          this.estadoGuia = 'encontrada';
          this.reporteGuia = rep;
          const lleno = {};
          const poner = (k, val) => { this.v[k] = val; lleno[k] = val; };
          if (!(this.v.valor > 0) && rep.valor > 0) poner('valor', Math.round(rep.valor));
          if (!this.v.destino && rep.destino) poner('destino', rep.destino);
          if (!this.v.destinatario && rep.destinatario) poner('destinatario', rep.destinatario);
          if (!this.v.orden && rep.orden) poner('orden', String(rep.orden));
          if (this.v.es_credito && !this.v.cliente && rep.remitente) poner('cliente', rep.remitente);
          this.autollenado = lleno;
          this.ponerLinea(this.lineaEncontrada());
          if (this.rapido && escaneada && this.v.valor > 0 && !this.v.es_credito) {
            await this.registrarVenta({ desdeLectura: true, rapida: true });
            return;
          }
        } else {
          this.estadoGuia = 'nueva';
          this.ponerLinea(this.lineaNueva(g, escaneada || this.porEscaner));
        }
        if (!desdeRegistro) this.enfocarValor();
      },

      async registrarVenta(opciones = {}) {
        if (this._enCurso) return this._enCurso;       // un segundo Enter no manda la venta dos veces
        const p = this._registrar(opciones);
        this._enCurso = p;
        try { return await p; } finally { this._enCurso = null; }
      },

      async _registrar({ desdeLectura = false, permitirDuplicado = false, rapida = false, valorVisto = false } = {}) {
        if (!this.puedeRegistrar()) {
          Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: [this.textoSinRegistro() || 'No se puede registrar en este día.'] });
          return false;
        }
        const fechaAntes = this.pidiendo;
        if (revisarDia() && this.pidiendo !== fechaAntes) {
          this.ponerLinea({ clase: 'es-alerta', ico: 'alerta', partes: ['Cambió el día: la venta no se registró. Revísela y presione Enter.'] });
          return false;
        }
        let guia = this.v.guia.trim();
        this.falta = '';
        if (!guia && !(this.v.valor > 0) && !this.v.descripcion.trim()) { this.enfocarGuia(); return false; }
        if (guia && this.guiaConsultada !== guia) {
          await this.guiaLista({ desdeRegistro: true });
          guia = this.v.guia.trim();
        }
        const repetirla = permitirDuplicado || (!!guia && this.otraVez === guia);
        if (guia && this.estadoGuia === 'repetida' && !repetirla) { Sonido.error(); this.seleccionarGuia(); return false; }
        const valor = this.v.valor;
        if (!(valor > 0)) {
          this.falta = 'valor';
          if (desdeLectura) Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error',
            partes: guia ? ['Escriba el valor de la guía ', { b: guia }, '.'] : ['Escriba el valor de la venta.'] });
          this.enfocarValor();
          return false;
        }
        const pago = this.pagoActual();
        if (!pago) {
          this.falta = 'pago';
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: ['Elija la forma de pago (F1 a F9).'] });
          return false;
        }
        const cliente = this.v.cliente.trim();
        if (pago.credito && !cliente) {
          this.falta = 'cliente';
          if (desdeLectura) Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: ['Escriba el cliente del crédito.'] });
          this.$nextTick(() => { const el = this.$refs.cliente; if (el) el.focus(); });
          return false;
        }
        const desde = this.r.avisos && this.r.avisos.venta_desde;
        if (desde && valor >= desde && !valorVisto) {
          const si = await confirmar({
            titulo: guia ? `¿La guía ${guia} vale ${pesos(valor)}?` : `¿La venta vale ${pesos(valor)}?`,
            mensaje: 'Es más de lo que suele valer una venta en esta oficina. Revise que no tenga ceros de más.',
            boton: 'Sí, registrar', cancelar: 'Corregir el valor',
          });
          if (!si) { this.enfocarValor(); return false; }
        }
        const v = this.v;
        const cuerpo = {
          fecha: this.fecha, tipo: 'ingreso', valor, es_credito: !!pago.credito, cuenta_id: pago.credito ? null : pago.id,
          guia: guia || null, orden: v.orden.trim() || null, destino: v.destino.trim() || null,
          destinatario: v.destinatario.trim() || null, descripcion: v.descripcion.trim() || null,
          tercero_nombre: cliente || null, tercero_tipo: cliente ? 'cliente' : null,
          origen: this.porEscaner ? 'escaner' : 'manual', permitir_duplicado: repetirla, token_envio: this.tokenVenta,
        };
        this.guardando = true;
        let m;
        try {
          m = await api('/api/movimientos', { method: 'POST', body: cuerpo });
        } catch (e) {
          this.guardando = false;
          // Otra caja la registró entre la consulta y el envío: el 409 trae la guía en e.datos o en la frase (modales.js)
          const repetida = guiaRepetida(e);
          if (repetida) {
            Sonido.error();
            // con «Sí» se manda otra vez, sin volver a preguntar por el valor grande (ya se respondió)
            if (await confirmarGuiaRepetida(repetida, 'Sí, registrarla otra vez')) {
              return this._registrar({ desdeLectura, permitirDuplicado: true, valorVisto: true });
            }
            this.estadoGuia = 'repetida';
            this.guiaConsultada = guia;
            this.previo = { id: repetida.movimiento_id || null, fecha: repetida.fecha, valor: repetida.valor || null,
              guia: repetida.guia || guia, cuenta: repetida.cuenta || '' };
            this.ponerLinea(this.lineaRepetida(guia, this.previo));
            this.seleccionarGuia();
            return false;
          }
          if (e.sesion) { avisarError(e); return false; }
          Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: ['No se registró: ' + (e.message || Mensajes.inesperado)] });
          if (e.status === 423) this.recargar(true);
          return false;
        }
        this.guardando = false;
        Sonido.ok();
        this.nuevoId = m.id;
        const enCuenta = pago.credito ? 'a crédito de ' + (m.tercero || cliente) : 'en ' + (m.cuenta || pago.nombre);
        this.ponerLinea({ clase: 'es-bien', ico: 'comprobado', deshacer: m.id,
          partes: [...(guia ? ['Guía ', { b: guia }] : ['Venta']), rapida ? ' registrada sola por ' : ' registrada por ',
            { p: m.valor }, ' ' + enCuenta + ', a las ' + (hora(m.creado_en) || hora(marcaAhora()))] });
        this.limpiarVenta(false);
        this.masDatos = false;
        this.recargar(true);
        if (!desdeLectura) this.enfocarGuia();
        return true;
      },

      /* Deshacer de la línea (Ctrl+Z) o del aviso del gasto: anula con el motivo «Deshecho al registrar» */
      async deshacer(id, que = 'venta') {
        if (!id || this._deshaciendo) return;
        this._deshaciendo = true;
        let m;
        try {
          m = await api(`/api/movimientos/${id}/anular`, { method: 'POST', body: { motivo: MOTIVO_DESHACER } });
        } catch (e) {
          this._deshaciendo = false;
          avisarError(e);
          return;
        }
        this._deshaciendo = false;
        if (this.nuevoId === id) this.nuevoId = null;
        if (que === 'cobro') {
          // el pago se anula y el crédito vuelve a quedar sin pagar (services/movimientos.anular); el formulario no se
          // llena: Enter registraría la guía como una venta nueva
          this.ponerLinea({ ico: 'deshacer', partes: m.guia
            ? ['Se deshizo el pago del crédito de la guía ', { b: m.guia }, ': el crédito quedó otra vez sin pagar.']
            : ['Se deshizo el pago del crédito: quedó otra vez sin pagar.'] });
        } else if (que === 'venta') {
          const vacio = !this.v.guia.trim() && !(this.v.valor > 0);
          const cola = vacio ? ': quedó otra vez en el formulario para corregirla.' : '.';
          this.ponerLinea({ ico: 'deshacer',
            partes: m.guia ? ['Se deshizo la venta de la guía ', { b: m.guia }, cola] : ['Se deshizo la venta' + cola] });
          if (vacio) {
            this.v = { ...this.ventaVacia({ es_credito: !!m.es_credito, cuenta_id: m.cuenta_id }),
              guia: m.guia || '', valor: m.valor, orden: m.orden || '', cliente: m.tercero || '', destino: m.destino || '',
              destinatario: m.destinatario || '', descripcion: m.descripcion || '' };
            this.tokenVenta = tokenEnvio();
            if (m.guia) { this.guiaConsultada = m.guia; this.estadoGuia = 'nueva'; }
            this._deshecha = this.firmaVenta();       // si la pistola lee otra guía sin tocarla, no se registra sola
            this.enfocarValor();
          }
        } else {
          avisar({ gasto: 'Se deshizo el gasto', entrega: 'Se deshizo la entrega' }[que] || 'Se deshizo el registro', { tipo: 'atencion',
            detalle: 'Quedó anulado: ya no cuenta en la caja.', accion: { texto: 'Restaurar', icono: 'deshacer', fn: () => restaurarMovimiento(id) } });
        }
        this.recargar(true);
      },

      verAnterior() {
        if (this.previo && this.previo.id) editarMovimiento({ id: this.previo.id });
      },

      /* El «Sí» vale para esta guía hasta que se registre o se cambie (otraVez): si falta el valor, se escribe y Enter la
         registra sin volver a preguntar (antes Enter pitaba y seleccionaba la guía, que seguía repetida) */
      async registrarOtraVez() {
        if (!this.previo) return;
        const guia = this.v.guia.trim();
        const si = await confirmarGuiaRepetida({ guia, fecha: this.previo.fecha, valor: this.previo.valor },
          'Sí, registrarla otra vez');
        if (!si) { this.seleccionarGuia(); return; }
        if (this.v.guia.trim() !== guia) return;          // la pistola leyó otra mientras preguntaba
        this.otraVez = guia;
        if (!(this.v.valor > 0)) {
          this.ponerLinea({ ico: 'info', partes: ['Escriba el valor y presione Enter: la guía ', { b: guia }, ' se registra otra vez.'] });
          this.enfocarValor();
          return;
        }
        await this.registrarVenta({ permitirDuplicado: true });
      },

      /* Pago de un crédito de otro día que se lee en la caja: entra en la cuenta elegida, con la fecha de esta caja */
      async cobrarPendiente() {
        const p = this.previo;
        if (!p || !p.es_credito || p.cobrado_en || p.pagado_con_id) return;
        const fechaAntes = this.pidiendo;
        if (revisarDia() && this.pidiendo !== fechaAntes) return;
        const pago = this.pagoActual();
        if (!pago || pago.credito) {
          this.falta = 'pago';
          this.ponerLinea({ clase: 'es-alerta', ico: 'alerta', cobrar: true, ver: true,
            partes: ['Elija con qué pagó (F1, F2…) y presione Enter o haga clic en «Registrar el pago».'] });
          return;
        }
        let r;
        try {
          r = await api('/api/cartera/cobrar', { method: 'POST',
            body: { credito_ids: [p.id], fecha: this.fecha, cuenta_id: pago.id, token_envio: this.tokenCobro } });
        } catch (e) {
          if (e.sesion) { avisarError(e); return; }
          Sonido.error();
          this.ponerLinea({ clase: 'es-error', ico: 'error', partes: ['No se registró el pago: ' + e.message] });
          return;
        }
        this.tokenCobro = tokenEnvio();
        Sonido.ok();
        const guia = p.guia || this.v.guia.trim();
        this.limpiarVenta(false);
        this.nuevoId = r && r.id;
        this.ponerLinea({ clase: 'es-bien', ico: 'comprobado', deshacer: r && r.id, deshacerQue: 'cobro',
          partes: ['Pago del crédito de la guía ', { b: guia }, ' registrado por ', { p: r ? r.valor : p.valor }, ' en ' + pago.nombre + '.'] });
        this.recargar(true);
        this.enfocarGuia();
      },

      /* ---------------------------------------------------------------- clientes (F04) */
      buscarClientes() {
        clearTimeout(this._relojClientes);
        this._relojClientes = setTimeout(() => this._buscarClientes(), 250);
      },
      async _buscarClientes() {
        const q = this.v.cliente.trim();
        if (q.length < 2) { this.clientes = []; this.deuda = null; return; }
        const pedido = ultimoPedido('caja-clientes');
        try {
          const r = await api('/api/terceros/buscar?q=' + encodeURIComponent(q), { unico: 'caja-clientes', sesion: false });
          if (!pedido.vigente()) return;
          this.clientes = Array.isArray(r) ? r : [];
          this.revisarDeuda();
        } catch (e) { /* la búsqueda es una ayuda: si falla, se escribe el nombre */ }
      },
      revisarDeuda() {
        const q = claveNombre(this.v.cliente);
        const c = q ? this.clientes.find(x => claveNombre(x.nombre) === q) : null;
        this.deuda = c && c.pendiente > 0 ? c : null;
      },
      textoDeuda() {
        const c = this.deuda;
        if (!c || !this.v.es_credito) return '';
        const dias = c.dias_mas_antiguo;
        const antigua = dias === null || dias === undefined ? '' : (dias === 0 ? '; la más antigua, de hoy'
          : '; la más antigua, de hace ' + plural(dias, 'día', 'días'));
        return 'Debe ' + pesos(c.pendiente) + ' en ' + plural(c.n_pendientes, 'guía', 'guías') + antigua + '.';
      },

      /* ---------------------------------------------------------------- línea de estado (alto fijo, CJ9) */
      lineaVacia() {
        return { clase: '', ico: '', giro: false, partes: [], deshacer: null, deshacerQue: 'venta', cobrar: false, ver: false,
          repetir: false, reintentar: false, reposo: true };
      },
      ponerLinea(l) { this.linea = { ...this.lineaVacia(), reposo: false, ...l }; },
      lineaReposo() {
        const sin = this.r ? this.textoSinRegistro() : '';
        if (sin) return { ...this.lineaVacia(), ico: 'candado', partes: [sin] };
        if (this.rapido) {
          return { ...this.lineaVacia(), ico: 'info',
            partes: [{ b: 'Registro rápido:' }, ' las guías del reporte de Certipostal se registran solas al pasar la pistola por ellas.'] };
        }
        if (!this.r) return this.lineaVacia();
        return { ...this.lineaVacia(),
          partes: ['Pase la pistola por la guía o escríbala y presione Enter. F1 a F9 cambian la forma de pago.'] };
      },
      /* La guía está en el campo, en rojo: la línea dice cuándo y cómo se registró (corta, para que quepa con sus
         botones). Un crédito sin pagar ofrece registrar el pago (cobrarPendiente) en vez de registrarla otra vez; si
         tiene abonos dice lo que debe (lo que se registra al cobrarlo), no el valor de la guía. */
      lineaRepetida(g, p) {
        const cuando = p.fecha === this.fecha ? 'en esta caja' : (p.fecha ? 'el ' + fechaBreve(p.fecha) : 'antes');
        let partes, cobrar = false;
        if (p.es_credito) {
          const pagada = !!(p.cobrado_en || p.pagado_con_id);
          const abonado = pagada ? 0 : (p.abonado || 0);
          // sin pagar: lo que decide el cajero va primero, para que no lo corte el ancho a 1366 con un cliente largo
          const de = p.fecha === this.fecha ? 'de esta caja' : 'del ' + fechaBreve(p.fecha);
          partes = pagada
            ? ['Ya se registró ' + cuando + ' a crédito' + (p.tercero ? ' de ' : ''), ...(p.tercero ? [{ b: p.tercero }] : []),
              ' por ', { p: p.valor }, '; ya está pagada.']
            : abonado > 0
              ? ['Crédito ' + de + ': ', ...(p.tercero ? [{ b: p.tercero }, ' '] : []), 'debe ',
                { p: p.valor - abonado }, ' de ', { p: p.valor }, '.']
              : ['Crédito sin pagar ' + de + (p.tercero ? ': ' : ' por '), ...(p.tercero ? [{ b: p.tercero }, ', '] : []),
                { p: p.valor }, '.'];
          cobrar = !pagada && this.puedeRegistrar();
        } else {
          partes = ['Esta guía ya se registró ' + cuando, ...(p.valor ? [' por ', { p: p.valor }] : []),
            p.cuenta ? ' en ' + p.cuenta + '.' : '.'];
        }
        return { clase: cobrar ? 'es-pago' : 'es-error', ico: cobrar ? 'info' : 'error', partes, cobrar, ver: !!p.id, repetir: !cobrar };
      },
      lineaEncontrada() {
        const rep = this.reporteGuia;
        if (!rep) return this.lineaVacia();
        const donde = [rep.destino, rep.destinatario ? 'para ' + rep.destinatario : ''].filter(Boolean).join(' · ');
        const partes = ['En el reporte de Certipostal', donde ? ': ' + donde : '', '.'];
        const distinto = rep.valor > 0 && this.v.valor > 0 && Math.round(rep.valor) !== this.v.valor;
        if (distinto) return { clase: 'es-alerta', ico: 'alerta', partes: [...partes, ' En el reporte figura por ', { p: rep.valor }, '.'] };
        return { ico: 'guia', partes };
      },
      lineaNueva(g, escaneada) {
        const largos = (this.r && this.r.largos_guia) || [];
        if (!escaneada && largos.length && !largos.includes(g.length)) {
          const usuales = largos.length === 1 ? String(largos[0]) : largos.slice(0, -1).join(', ') + ' o ' + largos[largos.length - 1];
          return { clase: 'es-alerta', ico: 'alerta',
            partes: ['La guía tiene ' + plural(g.length, 'cifra', 'cifras') + '; las de esta oficina suelen tener ' + usuales + '. Revise que esté bien escrita.'] };
        }
        // QA1-cajero-13: el reporte de Certipostal se nombra solo si este día ya se comparó (casi siempre se compara al
        // final del día); con el valor escrito, la línea dice cómo registrarla
        const c = this.r && this.r.certipostal;
        const estado = (c && c.estado) || 'sin_comparar';
        const inicio = estado !== 'sin_comparar' ? 'Guía nueva: no está en el reporte de Certipostal.' : 'Guía nueva.';
        const sigue = this.v && this.v.valor > 0 ? ' Presione Enter para registrarla.' : ' Escriba el valor.';
        return { ico: 'info', nueva: true, partes: [inicio + sigue] };
      },

      /* ---------------------------------------------------------------- foco */
      enfocarGuia() {
        this.$nextTick(() => {
          const el = this.$refs.guia;
          if (Dialogos.abierto()) return;
          if (el && !el.disabled && _visible(el)) { el.focus(); el.select(); }
        });
      },
      enfocarValor() {
        this.$nextTick(() => {
          const el = this.$refs.valor;
          if (el && !el.disabled && !Dialogos.abierto()) { el.focus(); el.select(); }
        });
      },
      seleccionarGuia() {
        this.$nextTick(() => {
          const el = this.$refs.guia;
          if (el && !el.disabled && !Dialogos.abierto()) { el.focus(); el.select(); }
        });
      },

      /* ---------------------------------------------------------------- libro */
      coincide(fila, q) {
        if (!q) return true;
        const t = sinTildes(q);
        if (fila.texto.includes(t)) return true;
        const c = cifras(q);
        return !!c && c === q.replace(/[\s.$]/g, '') && fila.valorCifras === c;
      },
      ventasVista() {
        const q = this.filtro.trim();
        return q ? this.ventas.filter(f => this.coincide(f, q)) : this.ventas;
      },
      salidasVista(tipo) {
        const q = this.filtro.trim();
        const lista = this.salidas[tipo] || [];
        return q ? lista.filter(f => this.coincide(f, q)) : lista;
      },
      totalSalidas(tipo) {
        let n = 0, valor = 0;
        for (const s of this.salidasVista(tipo)) if (!s.m.anulado) { n += 1; valor += s.m.valor || 0; }
        return { n, valor };
      },
      /* El total de un grupo sale con dos renglones o más (uno anulado cuenta: el total dice lo que vale). Con un solo
         renglón repetía su valor y le quitaba a la columna el lugar de la entrega en 1366 × 697 (R2-03) */
      conTotal(tipo) { return this.totalSalidas(tipo).n > 0 && this.salidasVista(tipo).length > 1; },

      /* «Hay más abajo» (R2-03; QA1-cajero-06). Encima del pie de la lista tapaba la mitad de la última entrega. Si la
         lista no cabe en su bloque, termina en el último renglón entero que cabe con el aviso debajo (--salidas-alto,
         caja.css) y el aviso dice que hay más; al llegar al final se apaga y su lugar queda: nada se mueve al desplazar.
         Se mide cuando cambia el alto del bloque (la ventana, la nota de la base) o el de un grupo (un gasto más, el
         filtro, otro día). Medir no cambia esos altos (solo la primera vez, al descontar el canal de la barra del
         relleno, cambia el ancho de los grupos): el observador no queda llamándose a sí mismo */
      vigilarSalidas() {
        const d = this.$refs.salidas;
        if (!d || typeof ResizeObserver !== 'function') return;
        const vigia = new ResizeObserver(() => this.medirSalidas());
        vigia.observe(d.parentElement);
        for (const g of d.querySelectorAll('.salidas-grupo')) vigia.observe(g);
      },
      medirSalidas() {
        const d = this.$refs.salidas;
        if (!d) return;
        const bloque = d.parentElement.clientHeight;
        if (bloque <= 0) return;                                      // la página no se ve: se mide al volver
        // El canal de la barra (scrollbar-gutter: stable; 10 px en Windows, 0 si la barra va encima) se descuenta del
        // relleno de la derecha (caja.css): la lista tiene el mismo ancho con barra o sin ella. No cambia al desplazar
        // ni al desbordarse, así que ponerlo no vuelve a llamar al observador más de una vez
        const barra = d.offsetWidth - d.clientWidth;
        if (barra > 0) d.style.setProperty('--salidas-barra', barra + 'px');
        else d.style.removeProperty('--salidas-barra');
        const arriba = d.getBoundingClientRect().top - d.scrollTop;   // el borde de arriba de la lista, sin desplazar
        // Dónde termina cada renglón y cada título de grupo, desde ese borde (los títulos se miden por su grupo: fijos
        // al desplazar, su caja no está en su lugar)
        const fondos = [];
        for (const g of d.querySelectorAll('.salidas-grupo')) {
          if (!g.offsetHeight) continue;
          const cabeza = g.querySelector('.margen-cabeza');
          if (cabeza) fondos.push(g.getBoundingClientRect().top - arriba + cabeza.offsetHeight);
          for (const e of g.querySelectorAll('.salida, .salida-vacia')) {
            if (e.offsetHeight) fondos.push(e.getBoundingClientRect().bottom - arriba);
          }
        }
        const ultimo = fondos.length ? Math.max(...fondos) : 0;
        if (ultimo <= bloque + 0.5) {
          d.style.removeProperty('--salidas-alto');
          this.salidasCorte = false;
        } else {
          const libre = bloque - AVISO_SALIDAS;
          const caben = fondos.filter(f => f <= libre + 0.5);
          d.style.setProperty('--salidas-alto', Math.ceil(caben.length ? Math.max(...caben) : libre) + 'px');
          this.salidasCorte = true;
        }
        this.verSalidas();
      },
      verSalidas() {
        const d = this.$refs.salidas;
        if (!d) return;
        const pie = parseFloat(getComputedStyle(d).paddingBottom) || 0;   // el aire al final de la lista no es «más»
        this.salidasMas = this.salidasCorte && d.scrollHeight - pie - d.scrollTop - d.clientHeight > 1;
      },
      vacioSalidas(tipo) {
        if (this.filtro.trim()) return 'Ninguno con «' + this.filtro.trim() + '»';
        return { gasto: 'Sin gastos este día', entrega: 'Sin entregas este día', traslado: 'Sin traslados' }[tipo] || '';
      },
      claseFila(f) {
        return [f.id === this.nuevoId ? 'fila-nueva' : '', f.id === this.elegidoId ? 'es-elegida' : '',
          f.m.anulado ? 'fila-anulada' : ''].filter(Boolean).join(' ');
      },
      claseSalida(s) {
        return [s.id === this.nuevoId ? 'fila-nueva' : '', s.id === this.elegidoId ? 'es-elegida' : '',
          s.m.anulado ? 'es-anulada' : ''].filter(Boolean).join(' ');
      },
      etiquetaLibro() {
        const n = this.r ? this.r.totales.n_ventas : 0;
        return 'Ventas del ' + (this.esHoy() ? 'día' : diaSinAnio(this.fecha, this.hoy)) + ': ' + plural(n, 'venta', 'ventas')
          + ', la más reciente primero';
      },
      movDe(tr) {
        const id = Number(tr && tr.dataset.id);
        const f = this.ventas.find(x => x.id === id);
        return f ? f.m : null;
      },
      teclaLibro(e) {
        if (e.altKey || e.ctrlKey || e.metaKey) return;
        const filas = [...this.$refs.cuerpo.querySelectorAll('tr[data-id]')];
        const actual = e.target.closest && e.target.closest('tr[data-id]');
        const i = actual ? filas.indexOf(actual) : -1;
        let destino = null;
        switch (e.key) {
          case 'ArrowDown': destino = filas[Math.min(filas.length - 1, i + 1)]; break;
          case 'ArrowUp': destino = filas[Math.max(0, i - 1)]; break;
          case 'Home': destino = filas[0]; break;
          case 'End': destino = filas[filas.length - 1]; break;
          case 'Enter':
            if (actual && e.target === actual) { e.preventDefault(); this.abrirMovimiento(this.movDe(actual)); }
            return;
          case 'Delete':
            if (actual) {
              e.preventDefault();
              const m = this.movDe(actual);
              if (m && !m.anulado && this.puedeModificar()) this.anular(m);
            }
            return;
          case 'Escape':
            e.preventDefault();
            this.enfocarGuia();
            return;
          default: return;
        }
        if (destino) {
          e.preventDefault();
          destino.focus();
          destino.scrollIntoView({ block: 'nearest' });
        }
      },
      abrirMovimiento(m) {
        if (!m) return;
        this.elegidoId = m.id;
        editarMovimiento({ id: m.id });
      },
      /* El segundo clic de un doble clic no abre nada: si el primero cerró un diálogo («Registrar gasto»), caería en la
         fila de abajo y abriría otro movimiento. Con el teclado, detail es 0. */
      clicSuelto(e) { return !(e && e.detail > 1); },
      soportesDe(m) {
        abrirSoportes({ movimiento_id: m.id, titulo: this.objetoDe(m, true) });
      },
      mostrarFila(id) {
        const el = this.$root.querySelector(`.libro tr[data-id="${id}"], .salidas [data-id="${id}"]`);
        if (el) el.scrollIntoView({ block: 'center' });
      },

      /* «la guía 2936955101165», «el gasto Cafetería»… (titulo: con mayúscula, para un título) */
      objetoDe(m, titulo = false) {
        let t;
        if (m.tipo === 'ingreso') {
          if (m.categoria_clave === 'recaudo') t = 'el pago de crédito' + (m.tercero ? ' de ' + m.tercero : '');
          else if (m.guia) t = 'la guía ' + m.guia;
          else t = m.comprobante ? 'la venta del recibo ' + m.comprobante : 'la venta de ' + pesos(m.valor);
        } else if (m.tipo === 'egreso') {
          t = esEntrega(m) ? 'la entrega de ' + pesos(m.valor) : 'el gasto «' + (m.descripcion || m.categoria || 'sin concepto') + '»';
        } else t = 'el traslado de ' + pesos(m.valor);
        return titulo ? t[0].toUpperCase() + t.slice(1) : t;
      },

      async anular(m) {
        if (!m || m.anulado) return;
        if (m.origen === 'cierre') {
          avisar('Esta entrega se registró al cerrar la caja', { tipo: 'info', detalle: 'Para anularla, reabra la caja de ese día.' });
          return;
        }
        const que = m.tipo === 'ingreso' ? (m.categoria_clave === 'recaudo' ? 'el pago' : (m.guia ? 'la guía' : 'la venta'))
          : m.tipo === 'egreso' ? (esEntrega(m) ? 'la entrega' : 'el gasto') : 'el traslado';
        // Un pago de créditos (paga_creditos: pagó o abonó guías) no se restaura: se dice con las palabras de Cartera.
        // El dinero sale de la cuenta donde entró: «la caja» si fue en efectivo; si no, su nombre (Nequi 1, el banco…)
        const cta = this.pagos.find(p => !p.credito && p.id === m.cuenta_id);
        const deDonde = cta ? (cta.tipo === 'efectivo' ? 'la caja' : cta.nombre) : (m.cuenta || 'la caja');
        const res = await confirmar({
          titulo: '¿Anular ' + this.objetoDe(m) + '?',
          mensaje: m.paga_creditos
            ? 'Las guías vuelven a deber lo que este pago les dio y el dinero sale de ' + deDonde + '. Si fue un error, se registra de nuevo desde Cartera.'
            : 'Deja de contar en la caja, en las cuentas y en los informes. Queda registrado quién lo anuló y por qué, y se puede restaurar.',
          boton: 'Sí, anular ' + que, peligro: true, icono: 'anular',
          motivo: { etiqueta: 'Motivo de la anulación', ejemplo: 'Por ejemplo: se registró dos veces' },
        });
        if (!res) return;
        const motivo = res && typeof res === 'object' ? (res.motivo || '').trim() : '';
        let r;
        try {
          r = await api(`/api/movimientos/${m.id}/anular`, { method: 'POST', body: { motivo: motivo || null } });
        } catch (e) { avisarError(e); return; }
        const restaurable = !r.creditos_soltados && r.origen !== 'cobro';
        avisar('Movimiento anulado', { tipo: 'atencion', detalle: 'Ya no cuenta en la caja ni en los informes.',
          accion: restaurable ? { texto: 'Restaurar', icono: 'deshacer', fn: () => restaurarMovimiento(r.id) } : null });
        this.recargar(true);
      },

      /* ---------------------------------------------------------------- filtro (CJ18, FRO-18) */
      abrirFiltro() {
        this.filtroAbierto = true;
        this.$nextTick(() => { const el = this.$refs.filtro; if (el) { el.focus(); el.select(); } });
      },
      cerrarFiltro(enfocar = true) {
        this.filtro = '';
        this.filtroAbierto = false;
        if (enfocar) this.enfocarGuia();
      },
      notaFiltro() {
        const nv = this.ventasVista().length;
        const ns = ['gasto', 'entrega', 'traslado'].reduce((n, t) => n + this.salidasVista(t).length, 0);
        return plural(nv, 'venta', 'ventas') + ' y ' + plural(ns, 'gasto o entrega', 'gastos o entregas');
      },

      /* ---------------------------------------------------------------- pie y cuadre */
      /* Lo vendido por cuenta. Con menos de 1600 px, las cuentas sin ventas se esconden (es-cero), menos la de la caja */
      franjaCuentas() {
        if (!this.r) return [];
        const caja = this.r.cuenta_caja ? this.r.cuenta_caja.id : null;
        return this.r.totales.por_cuenta.filter(c => c.activa || c.ventas || c.n_ventas).map(c => ({
          id: c.cuenta_id, valor: c.ventas, cero: !c.ventas && !c.n_ventas && c.cuenta_id !== caja,
          rotulo: c.cuenta + (c.n_ventas ? ' · ' + numero(c.n_ventas) : ''),
          titulo: c.cuenta + ': ' + plural(c.n_ventas, 'venta', 'ventas') + ' de contado'
            + (c.recaudos ? '; además, ' + pesos(c.recaudos) + ' en pagos de crédito' : '') + (c.activa ? '' : ' (cuenta inactiva)'),
        }));
      },
      sinPagarDistinto() {
        const t = this.r && this.r.totales;
        return !!t && t.creditos_sin_pagar > 0 && t.creditos_sin_pagar !== t.creditos;
      },
      cerradoConConteo() {
        const r = this.r;
        return !!(r && r.cerrado && r.cierre && r.cierre.efectivo_contado !== null && r.cierre.efectivo_contado !== undefined);
      },
      diferenciaCierre() { return this.cerradoConConteo() ? Number(this.r.cierre.diferencia || 0) : 0; },
      /* QA1-cifras-01: un día que cambió después del cierre muestra lo registrado después aparte, y la diferencia dice
         que es la de cuando se contó (la hoja impresa hace la misma cuenta) */
      registradoTrasCierre() {
        const c = this.cerradoConConteo() ? this.r.cambios_tras_cierre : null;
        return c ? c.esperado_ahora - c.esperado_al_cerrar : 0;
      },
      rotuloDiferenciaCierre() {
        // también si lo que cambió es la base: la banda dice la diferencia con la base de ahora (QA1-cifras-02)
        const cambio = this.cerradoConConteo() && !!(this.r.cambios_tras_cierre || this.r.base_tras_cierre);
        return this.textoDiferencia(this.diferenciaCierre()) + (cambio ? ' al cerrar' : '');
      },
      debeHaber() {
        if (!this.r) return null;
        if (this.cerradoConConteo() && this.r.cierre.queda_en_caja !== null) return this.r.cierre.queda_en_caja;
        return this.r.cuadre.debe_haber;
      },
      claseDiferencia(d) { return d < 0 ? 'es-falta' : d > 0 ? 'es-sobra' : 'es-cuadra'; },
      textoDiferencia(d, pasado = true) {
        if (d < 0) return pasado ? 'Faltó' : 'Falta';
        if (d > 0) return pasado ? 'Sobró' : 'Sobra';
        return pasado ? 'Cuadró' : 'Cuadra';
      },
      entregaCierre() {
        return this.cerradoConConteo() ? Number(this.r.cierre.entrega_cierre || 0) : 0;
      },

      /* Nota bajo la base (CJ12, REN-01, SER-05). Solo cuando la base se puede escribir: con el mes cerrado o un día que
         no llega, el campo está apagado y la nota no debe pedir que se escriba */
      notaBase() {
        const r = this.r;
        if (!r || !this.puedeBase()) return { texto: '', clase: '' };
        if (this.baseGuardada) return { texto: 'Base guardada.', clase: 'es-bien' };
        if (this.baseSucia) return { texto: 'Se guarda con Enter o al salir del campo.', clase: '' };
        const u = r.ultimo_cierre;
        const dias = r.dias_en_base || [];
        const efecto = dias.reduce((s, d) => s + (d.efecto || 0), 0);
        const deDias = dias.length ? (efecto >= 0 ? ', más ' : ', menos ') + pesos(Math.abs(efecto)) + ' de '
          + plural(dias.length, 'día sin cerrar', 'días sin cerrar') : '';
        // QA1-cifras-02: lo que entró o salió de la caja el día del último cierre después de cerrarla va en la base
        const cambio = u ? Number(u.cambio || 0) : 0;
        const deCambio = cambio ? (cambio > 0 ? ', más ' : ', menos ') + pesos(Math.abs(cambio))
          + ' registrados ese día después de cerrarla' : '';
        if (r.base_distinta && u) {
          return { texto: 'No es la propuesta: ' + pesos(r.base_sugerida) + ' (quedaron ' + pesos(u.queda) + ' el '
            + fechaBreve(u.fecha) + deCambio + deDias + ').', clase: 'es-alerta' };
        }
        if (r.base_guardada === null && u) {
          if (cambio) {
            return { texto: 'Propuesta: ' + pesos(r.base_sugerida) + ' (quedaron ' + pesos(u.queda) + ' el ' + fechaBreve(u.fecha)
              + deCambio + deDias + ').', clase: '' };
          }
          return { texto: 'Propuesta: ' + pesos(u.queda) + ' que quedaron el ' + fechaBreve(u.fecha) + deDias + '.', clase: '' };
        }
        if (r.base_guardada === null && !u) return { texto: 'No hay un cierre anterior: escriba con cuánto abrió la caja.', clase: '' };
        if (cambio) {
          return { texto: 'Incluye ' + (cambio > 0 ? '' : '−') + pesos(Math.abs(cambio)) + ' registrados el ' + fechaBreve(u.fecha)
            + ' después de cerrarla' + (dias.length ? ' y ' + plural(dias.length, 'día sin cerrar', 'días sin cerrar') : '') + '.', clase: '' };
        }
        if (dias.length) return { texto: 'Incluye ' + plural(dias.length, 'día sin cerrar', 'días sin cerrar') + ' (' + (efecto >= 0 ? '' : '−') + pesos(Math.abs(efecto)) + ').', clase: '' };
        return { texto: '', clase: '' };
      },

      /* ---------------------------------------------------------------- base (CJ12, SER-05, FRO-18) */
      async guardarBase(conEnter) {
        if (!this.puedeBase() || this.guardandoBase) return;
        const r = this.r;
        const valor = this.base;
        const sugerida = r.base_sugerida;
        if (valor === null || valor === undefined) {              // vacío: vuelve a lo que había
          this.base = r.base_inicial;
          this.baseSucia = false;
          if (conEnter) this.enfocarGuia();
          return;
        }
        const guardada = r.base_guardada;
        if ((guardada !== null && valor === guardada) || (guardada === null && valor === r.base_inicial && !conEnter)) {
          this.baseSucia = false;
          if (conEnter) this.enfocarGuia();
          return;
        }
        this.guardandoBase = true;
        try {
          let nota = null;
          const u = r.ultimo_cierre;
          // QA1-cajero-01: una base desproporcionada (lo escrito se pegó a la propuesta: 4.850.050.000) se detiene con
          // la cifra en palabras y una nota obligatoria, para que dos Enter seguidos no la guarden
          const grande = this.baseMuyAlta(valor);
          if (grande || (u && valor !== sugerida)) {
            const propuesta = u ? 'Lo propuesto es ' + pesos(sugerida) + ': lo que quedó al cerrar el ' + fechaBreve(u.fecha)
              + (u.cambio ? ' con lo registrado ese día después de cerrarla' : '')
              + ((r.dias_en_base || []).length ? ' más lo de los días sin cerrar' : '') + '.' : '';
            const res = await confirmar(grande ? {
              titulo: '¿Abrir la caja con ' + pesos(valor) + '?',
              mensaje: 'Son ' + pesosEnPalabras(valor) + ', mucho más de lo que suele haber al abrir la caja. Revise que no tenga ceros de más.',
              detalle: propuesta || undefined,
              boton: 'Sí, guardar la base', cancelar: 'Corregir la base',
              motivo: { obligatorio: true, etiqueta: 'Motivo', ejemplo: 'Por ejemplo: la propietaria dejó el dinero de un pago grande' },
            } : {
              titulo: '¿Abrir la caja con ' + pesos(valor) + '?',
              mensaje: propuesta + ' Si la base es otra, anote por qué.',
              boton: 'Sí, guardar la base', cancelar: 'No, dejar la anterior',
              motivo: { etiqueta: 'Nota', ejemplo: 'Por ejemplo: la propietaria dejó $ 50.000 más' },
            });
            if (!res) {
              this.base = guardada !== null ? guardada : r.base_inicial;
              this.baseSucia = false;
              if (grande) this.$nextTick(() => { const el = this.$refs.base; if (el && !el.disabled) { el.focus(); el.select(); } });
              return;
            }
            nota = typeof res === 'object' && res.motivo ? res.motivo.trim() || null : null;
          }
          const fecha = this.fecha;
          let resp;
          try {
            resp = await api(`/api/caja/${fecha}/base`, { method: 'POST', body: { base: valor, nota } });
          } catch (e) {
            avisarError(e);
            if (e.status === 423 || e.status === 400) { this.baseSucia = false; this.recargar(true); }
            return;
          }
          this.baseSucia = false;
          if (this.aplicar(resp)) {
            this.baseGuardada = true;
            clearTimeout(this._relojBase);
            this._relojBase = setTimeout(() => { this.baseGuardada = false; }, 3500);
          }
          if (conEnter) this.enfocarGuia();
        } finally {
          this.guardandoBase = false;
        }
      },
      /* Diez veces la propuesta (y por encima del valor alto de un gasto, F16), o sin propuesta, más que ese valor alto */
      baseMuyAlta(valor) {
        const r = this.r;
        if (!r || !(valor > 0)) return false;
        const alto = Number(r.avisos && r.avisos.gasto_desde) || 1000000;
        const referencia = Number(r.base_sugerida) || 0;
        if (referencia > 0) return valor >= 10 * referencia && valor >= alto;
        return valor >= alto;
      },
      volverBase(e) {
        if (!this.r) return;
        e.preventDefault();
        this.base = this.r.base_inicial;
        this.baseSucia = false;
        this.enfocarGuia();
      },

      /* ---------------------------------------------------------------- gasto (Ctrl+G; F16, F19, CJ16, CJ21, FRO-05) */
      gastoVacio() {
        return { concepto: '', valor: null, cuenta_id: this.cuentaEfectivo ? this.cuentaEfectivo() : null, categoria_id: '',
          comprobante: '', tercero: '', guia: '', imprimir: false };
      },
      categoriasGasto() {
        const cats = (this.cat && this.cat.categorias) || [];
        return cats.filter(c => c.tipo === 'egreso' && c.clave !== 'propietaria');
      },
      categoriaPropietaria() {
        const cats = (this.cat && this.cat.categorias) || [];
        const c = cats.find(x => x.clave === 'propietaria');
        return c ? c.id : null;
      },
      gastoConDatos() { return !!(this.g.concepto.trim() || this.g.valor || this.gArchivos.length); },
      abrirGasto() {
        if (!this.puedeRegistrar()) { avisar(this.textoSinRegistro() || 'No se puede registrar en este día.', { tipo: 'atencion' }); return; }
        if (this.gastoAbierto) return;
        this.limpiarArchivos();
        this.g = this.gastoVacio();
        Object.assign(this, { gFalta: '', catManual: false, comprobanteInfo: null, comprobantePropuesto: '', pareceEntrega: false,
          entregaVieja: false });
        this.tokenGasto = tokenEnvio();
        this.gastoAbierto = true;
        this.proponerComprobante();
      },
      async proponerComprobante() {
        try {
          const r = await api('/api/comprobantes/siguiente', { sesion: false });
          if (this.gastoAbierto && !this.g.comprobante && r && r.numero) {
            this.g.comprobante = String(r.numero);
            this.comprobantePropuesto = this.g.comprobante;
            this.revisarComprobante();
          }
        } catch (e) { /* sin número propuesto: se escribe a mano */ }
      },
      async revisarComprobante() {
        const n = this.g.comprobante.trim();
        if (!n) { this.comprobanteInfo = null; return; }
        const pedido = ultimoPedido('caja-comprobante');
        try {
          const r = await api(`/api/comprobantes/${encodeURIComponent(n)}?fecha=${this.fecha}`, { unico: 'caja-comprobante', sesion: false });
          if (pedido.vigente() && this.g.comprobante.trim() === n) this.comprobanteInfo = r;
        } catch (e) { /* el aviso es una ayuda */ }
      },
      textoComprobante() {
        const i = this.comprobanteInfo;
        if (i && i.aviso) return i.aviso + '. Revise el número; si es correcto, puede seguir.';
        if (i && i.mismo_dia) {
          return 'Este día ya tiene ' + plural(i.mismo_dia.n, 'gasto', 'gastos') + ' con ese número: van en el mismo comprobante.';
        }
        if (this.g.comprobante && this.g.comprobante === this.comprobantePropuesto) return 'El que sigue en la serie.';
        return '';
      },
      /* El aviso «Parece una entrega» se revisa 400 ms después de escribir. Mientras tanto (entregaVieja) su botón no
         entra en el orden de Tab: quien corrige el concepto y pasa con Tab llega al valor, no a un botón que se va a
         esconder. Si aun así el cursor estaba en él, sigue al valor y no se pierde. */
      ponerPareceEntrega(si) {
        const f = document.activeElement;
        if (!si && this.pareceEntrega && f && f.closest && f.closest('.g-entrega')) {
          const valor = document.getElementById('g-valor');
          if (valor) valor.focus();
        }
        this.pareceEntrega = si;
        this.entregaVieja = false;
      },
      async sugerirCategoria() {
        const texto = this.g.concepto.trim();
        if (texto.length < 3) { if (!this.catManual) this.g.categoria_id = ''; this.ponerPareceEntrega(false); return; }
        const pedido = ultimoPedido('caja-categoria');
        try {
          const r = await api('/api/categorizar?tipo=egreso&texto=' + encodeURIComponent(texto), { unico: 'caja-categoria', sesion: false });
          if (!pedido.vigente()) return;
          const id = r && r.categoria_id;
          this.ponerPareceEntrega(!!id && id === this.categoriaPropietaria());
          if (this.catManual) return;
          this.g.categoria_id = id && this.categoriasGasto().some(c => c.id === id) ? String(id) : '';
        } catch (e) { this.entregaVieja = false; /* la categoría la pone el programa al guardar */ }
      },
      pasarAEntrega() {
        const valor = this.g.valor, nota = this.g.concepto.trim(), de = this.g.cuenta_id;
        this.limpiarArchivos();
        this.g = this.gastoVacio();
        this.gastoAbierto = false;
        this.$nextTick(() => {
          this.abrirEntrega();
          Object.assign(this.t, { valor, nota, de: de || this.t.de });
        });
      },
      textoEnCaja(cuentaId) {
        const r = this.r;
        if (!r || !r.cuenta_caja || cuentaId !== r.cuenta_caja.id || r.cerrado) return '';
        return 'En la caja debe haber ' + pesos(r.cuadre.debe_haber) + '.';
      },
      /* QA1-cajero-02: un gasto, una entrega o un traslado que sale de la caja por más de lo que debe haber la deja en
         negativo según lo registrado: se pregunta antes (¿lo pagó con otra cuenta?). Devuelve lo que debe haber, o null */
      dejaCajaNegativa(cuentaId, valor) {
        const r = this.r;
        if (!r || !r.cuenta_caja || Number(cuentaId) !== r.cuenta_caja.id || r.cerrado || !(valor > 0)) return null;
        return r.cuadre.debe_haber - valor < 0 ? r.cuadre.debe_haber : null;
      },
      mensajeCajaNegativa(hay, valor) {
        return (hay > 0 ? 'Según lo registrado, en la caja debe haber ' + pesos(hay) : 'Según lo registrado, la caja no tiene efectivo')
          + ' y quedaría en ' + pesos(hay - valor) + '. Si salió de otra cuenta, cámbiela.';
      },
      agregarArchivos(e) {
        const lista = [...(e.target.files || [])];
        e.target.value = '';
        this.sumarArchivos(lista);
      },
      soltarEnGasto(e) { this.sumarArchivos([...((e.dataTransfer && e.dataTransfer.files) || [])]); },
      sumarArchivos(lista) {
        if (!lista.length) return;
        const { buenos, problema } = revisarSoportes(lista);
        for (const f of buenos) { const r = reciboDe(f); if (r) this.gArchivos.push(r); }
        if (problema) avisar(problema, { tipo: 'atencion' });
      },
      quitarArchivo(i) {
        const [r] = this.gArchivos.splice(i, 1);
        soltarRecibo(r);
      },
      limpiarArchivos() {
        this.gArchivos.forEach(soltarRecibo);
        this.gArchivos = [];
      },
      async registrarGasto() {
        if (this.guardandoGasto) return;
        const fechaAntes = this.pidiendo;
        if (revisarDia() && this.pidiendo !== fechaAntes) return;
        const g = this.g;
        this.gFalta = '';
        if (!g.concepto.trim()) { this.gFalta = 'concepto'; this.$refs.gConcepto.focus(); return; }
        if (!(g.valor > 0)) { this.gFalta = 'valor'; document.getElementById('g-valor').focus(); return; }
        if (!g.cuenta_id) { this.gFalta = 'cuenta'; return; }
        this.guardandoGasto = true;
        try {
          const desde = this.r && this.r.avisos && this.r.avisos.gasto_desde;
          if (desde && g.valor >= desde) {
            const si = await confirmar({
              titulo: '¿El gasto «' + g.concepto.trim() + '» vale ' + pesos(g.valor) + '?',
              mensaje: 'Es más de lo que suele valer un gasto en esta oficina. Revise que no tenga ceros de más.',
              boton: 'Sí, registrar', cancelar: 'Corregir el valor',
            });
            if (!si) { document.getElementById('g-valor').focus(); return; }
          }
          const hay = this.dejaCajaNegativa(g.cuenta_id, g.valor);
          if (hay !== null) {
            const si = await confirmar({
              titulo: '¿El gasto de ' + pesos(g.valor) + ' se pagó con la caja?', mensaje: this.mensajeCajaNegativa(hay, g.valor),
              boton: 'Sí, se pagó con la caja', cancelar: 'Cambiar la cuenta',
            });
            if (!si) { const el = document.getElementById('g-cuenta'); if (el) el.focus(); return; }
          }
          const comprobante = g.comprobante.trim();
          const cuerpo = {
            fecha: this.fecha, tipo: 'egreso', valor: g.valor, cuenta_id: g.cuenta_id,
            categoria_id: g.categoria_id ? Number(g.categoria_id) : null, comprobante: comprobante || null,
            tercero_nombre: g.tercero.trim() || null, tercero_tipo: g.tercero.trim() ? 'proveedor' : null,
            guia: g.guia.trim() || null, descripcion: g.concepto.trim(), origen: 'manual', token_envio: this.tokenGasto,
          };
          let m;
          try {
            m = await api('/api/movimientos', { method: 'POST', body: cuerpo });
          } catch (e) {
            avisarError(e);
            if (e.status === 423) this.recargar(true);
            return;
          }
          const archivos = this.gArchivos.slice();
          const token = this.tokenGasto;
          const imprimirlo = g.imprimir && comprobante;
          this.gArchivos = [];
          this.gastoAbierto = false;
          this.tokenGasto = tokenEnvio();
          this.nuevoId = m.id;
          avisar('Gasto registrado', { detalle: cuerpo.descripcion + ' · ' + pesos(m.valor) + ' · ' + (m.cuenta || ''),
            accion: { texto: 'Deshacer', fn: () => this.deshacer(m.id, 'gasto') } });
          if (archivos.length) {
            try {
              await guardarRecibos(m.id, archivos, token);
            } catch (e) {
              avisar('El gasto quedó registrado, pero el soporte no se guardó', { tipo: 'error', ms: 0, detalle: _frase(e),
                accion: { texto: 'Adjuntarlo', icono: 'clip', fn: () => abrirSoportes({ movimiento_id: m.id, titulo: this.objetoDe(m, true) }) } });
            } finally {
              archivos.forEach(soltarRecibo);
            }
          }
          this.recargar(true);
          if (imprimirlo) imprimir(`/imprimir/comprobante/${encodeURIComponent(comprobante)}?fecha=${this.fecha}`);
          this.enfocarGuia();
        } finally {
          this.guardandoGasto = false;
        }
      },

      /* ---------------------------------------------------------------- entrega o traslado (Ctrl+E; FRO-05, FRO-18) */
      entregaVacia() {
        return { valor: null, de: this.cuentaEfectivo ? this.cuentaEfectivo() : null, a: 'propietaria', nota: '' };
      },
      abrirEntrega() {
        if (!this.puedeRegistrar()) { avisar(this.textoSinRegistro() || 'No se puede registrar en este día.', { tipo: 'atencion' }); return; }
        if (this.entregaAbierta) return;
        this.t = this.entregaVacia();
        this.tFalta = '';
        this.tokenEntrega = tokenEnvio();
        this.entregaAbierta = true;
      },
      async registrarEntrega() {
        if (this.guardandoEntrega) return;
        const fechaAntes = this.pidiendo;
        if (revisarDia() && this.pidiendo !== fechaAntes) return;
        const t = this.t;
        this.tFalta = '';
        if (!(t.valor > 0)) { this.tFalta = 'valor'; this.$refs.tValor.focus(); return; }
        if (!t.de) { this.tFalta = 'de'; return; }
        const aPropietaria = t.a === 'propietaria';
        if (!aPropietaria && Number(t.a) === t.de) { this.tFalta = 'a'; return; }
        const cat = this.categoriaPropietaria();
        if (aPropietaria && !cat) { avisar('Falta la categoría de las entregas a la propietaria', { tipo: 'error', detalle: 'Recargue la página e intente de nuevo.' }); return; }
        this.guardandoEntrega = true;
        try {
          const desde = this.r && this.r.avisos && this.r.avisos.gasto_desde;
          if (desde && t.valor >= desde) {
            const si = await confirmar({
              titulo: (aPropietaria ? '¿La entrega' : '¿El traslado') + ' es de ' + pesos(t.valor) + '?',
              mensaje: 'Es un valor alto. Revise que no tenga ceros de más.', boton: 'Sí, registrar', cancelar: 'Corregir el valor',
            });
            if (!si) { this.$refs.tValor.focus(); return; }
          }
          const hay = this.dejaCajaNegativa(t.de, t.valor);
          if (hay !== null) {
            const si = await confirmar({
              titulo: (aPropietaria ? '¿La entrega' : '¿El traslado') + ' de ' + pesos(t.valor) + ' salió de la caja?',
              mensaje: this.mensajeCajaNegativa(hay, t.valor),
              boton: 'Sí, salió de la caja', cancelar: 'Cambiar la cuenta',
            });
            if (!si) { const el = document.getElementById('t-de'); if (el) el.focus(); return; }
          }
          const nota = t.nota.trim() || null;
          const cuerpo = aPropietaria
            ? { fecha: this.fecha, tipo: 'egreso', valor: t.valor, cuenta_id: t.de, categoria_id: cat, descripcion: nota,
              origen: 'manual', token_envio: this.tokenEntrega }
            : { fecha: this.fecha, tipo: 'transferencia', valor: t.valor, cuenta_id: t.de, cuenta_destino_id: Number(t.a),
              descripcion: nota, origen: 'manual', token_envio: this.tokenEntrega };
          let m;
          try {
            m = await api('/api/movimientos', { method: 'POST', body: cuerpo });
          } catch (e) {
            avisarError(e);
            if (e.status === 423) this.recargar(true);
            return;
          }
          this.entregaAbierta = false;
          this.tokenEntrega = tokenEnvio();
          this.nuevoId = m.id;
          avisar(aPropietaria ? 'Entrega registrada' : 'Traslado registrado', {
            detalle: pesos(m.valor) + (aPropietaria ? ' de ' + (m.cuenta || '') : ' de ' + (m.cuenta || '') + ' a ' + (m.cuenta_destino || '')),
            accion: { texto: 'Deshacer', fn: () => this.deshacer(m.id, 'entrega') } });
          this.recargar(true);
          this.enfocarGuia();
        } finally {
          this.guardandoEntrega = false;
        }
      },

      /* ---------------------------------------------------------------- cierre (CJ13, CJ14) */
      cierreVacio() { return { conteo: {}, otros: null, entrega: null, destino: '', observaciones: '' }; },
      denominaciones() { return (this.r && this.r.denominaciones) || (this.cat && this.cat.denominaciones) || []; },
      primeraDenominacion() { return document.getElementById('ci-den-0'); },
      cierreConDatos() {
        if (this._ciInicial && JSON.stringify(this.ci) === this._ciInicial) return false;     // lo traído, sin tocar
        return Object.keys(this.ci.conteo).length > 0 || !!this.ci.otros || !!this.ci.entrega || !!this.ci.observaciones.trim();
      },
      /* QA1-cajero-03: «Reabrir y cerrar de nuevo» trae el conteo, la entrega (y a quién se hizo) y las observaciones
         del cierre anterior, para cambiar solo lo que cambió. La entrega anterior se anuló al reabrir (lo dice la
         pregunta): vuelve a quedar con este cierre */
      cierreAnterior() {
        const r = this.r;
        const c = r && r.reapertura && r.cierre;
        if (!c || c.efectivo_contado === null || c.efectivo_contado === undefined) return null;
        let leido = c.conteo;
        if (typeof leido === 'string') { try { leido = JSON.parse(leido); } catch (e) { leido = null; } }
        const usadas = new Set(this.denominaciones().map(String));
        const conteo = {};
        let otros = 0;
        for (const [d, n] of Object.entries(leido || {})) {
          const cant = Number(n) || 0;
          if (cant <= 0) continue;
          if (d === 'otros') otros += cant;
          else if (usadas.has(String(Number(d)))) conteo[String(Number(d))] = cant;
          else otros += Number(d) * cant;               // un billete que ya no está en la lista va en «Otras monedas»
        }
        const entrega = Number(c.entrega_cierre || 0);
        const mov = entrega > 0 ? [...(r.movimientos || [])].reverse()
          .find(x => x.origen === 'cierre' && x.anulado && Number(x.valor) === entrega) : null;
        const destino = mov && mov.tipo === 'transferencia' && mov.cuenta_destino_id ? String(mov.cuenta_destino_id) : '';
        return { conteo, otros: otros || null, entrega: entrega || null, destino, observaciones: c.observaciones || '' };
      },
      textoCierreAnterior() {
        const p = this.ciPrevio;
        if (!p) return '';
        return 'Se trajo el cierre anterior: contado ' + pesos(p.contado) + (p.entrega ? ', entregado ' + pesos(p.entrega) : '')
          + '. Cambie solo lo que cambió.';
      },
      async abrirCierre() {
        const r = this.r;
        if (!r || r.cerrado || r.mes_cerrado) return;
        const fechaAntes = this.pidiendo;
        if (revisarDia() && this.pidiendo !== fechaAntes) return;
        if (r.fecha > this.hoy) { avisar('Ese día todavía no llega', { tipo: 'info' }); return; }
        if (this.baseSucia) await this.guardarBase(false);
        const anterior = this.cierreAnterior();
        this.ci = anterior || this.cierreVacio();
        this._ciInicial = JSON.stringify(this.ci);
        this.ciPrevio = anterior ? { contado: Number(r.cierre.efectivo_contado), entrega: anterior.entrega || 0 } : null;
        this.ciError = '';
        this.ciFalta = '';
        this.cierreAbierto = true;
      },
      ponerCantidad(d, e) {
        const t = e.target;
        const limpio = t.value.replace(/\D/g, '').slice(0, 6);
        if (limpio !== t.value) t.value = limpio;
        const n = limpio ? Number(limpio) : 0;
        if (n) this.ci.conteo[d] = n; else delete this.ci.conteo[d];
        this.ciError = '';
      },
      moverConteo(e, paso) {
        const campos = [...this.$root.querySelectorAll('.dialogo-cierre [data-conteo]')];
        const i = campos.indexOf(e.target);
        const sig = campos[i + paso];
        if (sig) { sig.focus(); sig.select(); return; }
        if (paso > 0) { const el = document.getElementById('ci-entrega'); if (el) { el.focus(); el.select(); } }
      },
      despuesEntrega() {
        this.$nextTick(() => {
          const destino = this.$refs.ciDestino;
          if (this.ci.entrega > 0 && destino && _visible(destino)) destino.focus();
          else if (this.$refs.ciObs) this.$refs.ciObs.focus();
        });
      },
      contado() {
        let total = 0;
        for (const [d, n] of Object.entries(this.ci.conteo)) total += Number(d) * Number(n || 0);
        return total + (Number(this.ci.otros) || 0);
      },
      diferenciaConteo() { return this.contado() - (this.r ? this.r.cuadre.debe_haber : 0); },
      dejarBase() {
        const base = this.r ? this.r.cuadre.base : 0;
        this.ci.entrega = Math.max(0, this.contado() - base) || null;
      },
      cuentasDestinoCierre() {
        const caja = this.r && this.r.cuenta_caja;
        return this.cuentasActivas().filter(c => !caja || c.id !== caja.id);
      },
      notaCierre() {
        if (this.ciError) return { texto: this.ciError, clase: 'es-error' };
        if (!this.r) return { texto: '', clase: '' };
        const dh = this.r.cuadre.debe_haber;
        const c = this.contado();
        // QA1-cajero-02: lo registrado en efectivo da negativo (un gasto o una entrega que no salió de la caja): no hay
        // «sobrante» que valga; se corrige antes de cerrar
        if (dh < 0) return { texto: 'Lo registrado en efectivo da negativo (' + pesos(dh) + '): revise los gastos y las entregas.', clase: 'es-error' };
        if (c < dh) return { texto: 'Falta contar ' + pesos(dh - c), clase: '' };
        if (c === dh) return { texto: 'Cuadra con lo registrado', clase: 'es-bien' };
        return { texto: 'Sobran ' + pesos(c - dh), clase: 'es-alerta' };
      },
      textoCertipostal() {
        const c = this.r && this.r.certipostal;
        if (!c) return '';
        if (c.estado === 'coincide') return 'Coincide con el reporte de Certipostal';
        if (c.estado === 'diferencias') {
          return c.diferencias ? plural(c.diferencias, 'diferencia', 'diferencias') + ' con el reporte de Certipostal'
            : 'Tiene diferencias con el reporte de Certipostal';
        }
        return 'Sin comparar con el reporte de Certipostal';
      },
      claseCertipostal() {
        const c = this.r && this.r.certipostal;
        if (!c) return '';
        return c.estado === 'coincide' ? 'estado-bien' : c.estado === 'diferencias' ? 'estado-alerta' : '';
      },
      async confirmarCierre(imprimirDespues) {
        if (this.cerrando || !this.r) return;
        const r = this.r;
        const contado = this.contado();
        const dh = r.cuadre.debe_haber;
        const entrega = this.ci.entrega || 0;
        this.ciError = '';
        this.ciFalta = '';
        if (dh < 0) {
          this.ciError = 'Lo registrado en efectivo da negativo (' + pesos(dh) + '): revise los gastos y las entregas en efectivo; '
            + 'si alguno salió de otra cuenta, cámbiela antes de cerrar.';
          return;
        }
        if (!contado && dh > 0) {
          this.ciError = 'Cuente el efectivo antes de cerrar: debe haber ' + pesos(dh) + '.';
          const el = this.primeraDenominacion();
          if (el) el.focus();
          return;
        }
        if (entrega > contado) {
          this.ciFalta = 'entrega';
          this.ciError = 'La entrega no puede ser mayor que lo contado (' + pesos(contado) + ').';
          const el = document.getElementById('ci-entrega');
          if (el) el.focus();
          return;
        }
        const dif = contado - dh;
        let obs = this.ci.observaciones.trim();
        if (dif !== 0 && !obs) {
          const res = await confirmar({
            titulo: dif < 0 ? '¿Cerrar con un faltante de ' + pesos(-dif) + '?' : '¿Cerrar con un sobrante de ' + pesos(dif) + '?',
            mensaje: 'Se contaron ' + pesos(contado) + ' y debía haber ' + pesos(dh) + '. La diferencia queda en el cierre y en los informes.',
            boton: 'Sí, cerrar la caja', cancelar: 'Volver a contar',
            motivo: { etiqueta: 'Explique la diferencia', ejemplo: 'Por ejemplo: se pagó un domicilio sin registrarlo' },
          });
          if (!res) return;
          if (typeof res === 'object' && res.motivo) obs = res.motivo.trim();
        }
        const conteo = {};
        for (const [d, n] of Object.entries(this.ci.conteo)) if (n) conteo[String(d)] = Number(n);
        if (this.ci.otros) conteo.otros = Number(this.ci.otros);
        this.cerrando = true;
        let resp;
        try {
          resp = await api(`/api/caja/${r.fecha}/cerrar`, { method: 'POST', body: {
            conteo, entrega, cuenta_entrega_id: entrega > 0 && this.ci.destino ? Number(this.ci.destino) : null,
            observaciones: obs || null } });
        } catch (e) {
          this.cerrando = false;
          if (e.sesion) { avisarError(e); return; }
          this.ciError = e.message || Mensajes.inesperado;
          if (e.status === 423 || /ya está cerrado/i.test(e.message || '')) this.recargar(true);
          return;
        }
        this.cerrando = false;
        this.cierreAbierto = false;
        this.aplicar(resp);
        const queda = contado - entrega;
        avisar('Caja cerrada', {
          detalle: (dif === 0 ? 'Cuadró con lo registrado.' : (dif < 0 ? 'Faltaron ' : 'Sobraron ') + pesos(Math.abs(dif)) + '.')
            + ' Quedan ' + pesos(queda) + ' en la caja.',
        });
        if (imprimirDespues) imprimir('/imprimir/caja/' + r.fecha);
        this.enfocarGuia();
      },

      /* ---------------------------------------------------------------- reabrir (solo la administradora) */
      async reabrir({ yCerrar = false } = {}) {
        const r = this.r;
        if (!this.esAdmin || !r || !r.cerrado) return;
        const res = await confirmar({
          titulo: '¿Reabrir la caja del ' + diaSinAnio(r.fecha, this.hoy) + '?',
          mensaje: 'Se podrán volver a registrar y cambiar movimientos de ese día. La entrega del cierre se anula y la caja se debe cerrar de nuevo.',
          detalle: 'El cuadre anterior queda en el historial de cambios.',
          boton: 'Reabrir la caja',
          motivo: { obligatorio: true, etiqueta: 'Motivo', ejemplo: 'Por ejemplo: faltó registrar un gasto' },
        });
        if (!res) return;
        const motivo = typeof res === 'object' ? (res.motivo || '').trim() : '';
        let resp;
        try {
          resp = await api(`/api/caja/${r.fecha}/reabrir`, { method: 'POST', body: { motivo: motivo || null } });
        } catch (e) { avisarError(e); return; }
        this.aplicar(resp);
        avisar('Caja reabierta', { tipo: 'info', detalle: 'Ciérrela de nuevo cuando termine.' });
        if (yCerrar) this.abrirCierre();
        else this.enfocarGuia();
      },
    }));
  });

  /* Hora de ahora como la guarda el programa ('AAAA-MM-DD HH:MM:SS', local), por si la respuesta no la trae */
  function marcaAhora() {
    const d = new Date();
    const dos = n => String(n).padStart(2, '0');
    return `${hoyISO()} ${dos(d.getHours())}:${dos(d.getMinutes())}:${dos(d.getSeconds())}`;
  }
})();
