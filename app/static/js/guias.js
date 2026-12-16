/* =====================================================================================================================
   Buscar guía (GU1–GU6). Plantilla: templates/guias.html. Se carga en el bloque «scripts», antes de Alpine: registra el
   componente buscarGuia en alpine:init.

   Qué busca:
     - un número de guía o un código de impresión (letras y números sin espacios, con al menos una cifra):
       GET /api/guias/{codigo}. Si no existe, las guías parecidas (GET /api/guias?q=).
     - un texto de tres letras o más (remitente, destinatario o cliente): GET /api/guias?q=.
   La pistola lee con el cursor en el campo (Enter envía el formulario) o fuera de él (LectorCodigo). Después de cada
   búsqueda el foco vuelve al campo con el texto seleccionado: la siguiente lectura lo reemplaza (FRO-01). Suena
   Sonido.ok() si la guía está y Sonido.error() si no.
   La dirección lleva ?g=<lo buscado> (urlEstado), sin llenar el historial.

   Escucha movimiento-guardado, soportes-cambiados y sesion-renovada: vuelve a pedir la guía a la vista, sin sonido ni
   mover el foco. Teclas: F2 vuelve al campo; Escape en el campo lo vacía y muestra las últimas guías.
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  /* ¿Es un número de guía o un código de impresión? (y no un nombre) */
  const esCodigo = t => /^[0-9A-Za-z-]+$/.test(t) && /\d/.test(t);
  const LIMITE = 30;               // web/guias.py: LIMITE

  Alpine.data('buscarGuia', () => ({
    texto: '',
    buscado: '',
    modo: 'inicio',                // inicio | guia | no_existe | texto
    r: null,                       // respuesta de /api/guias/{codigo}
    lista: [],                     // guías parecidas o resultado de la búsqueda por texto
    carga: estadoCarga(),
    hoy: '',
    _ultima: null,                 // [función, argumento] de la última búsqueda (Reintentar)

    init() {
      this.hoy = this.$el.dataset.dia || hoyISO();
      cambioDeDia(hoy => { this.hoy = hoy; });
      LectorCodigo.escuchar(codigo => { this.texto = codigo; return this.consultar(codigo); });
      Atajos.registrar({ tecla: 'F2', descripcion: 'Escribir otra guía', accion: () => this._enfocar() });
      const g = urlEstado.leer({ g: '' }).g.trim();
      if (g) { this.texto = g; this.buscar(); } else this._enfocar();
    },

    // ----------------------------------------------------------------------------------------------- buscar
    /* Enter o «Buscar»: un código va a la guía; un texto, a la búsqueda por nombre */
    buscar() {
      const t = this.texto.trim();
      if (!t) { this.limpiar(); return; }
      if (esCodigo(t)) return this.consultar(t);
      if (t.length < 3) {
        avisar('Escriba al menos tres letras para buscar por nombre', { tipo: 'info' });
        this._enfocar();
        return;
      }
      return this.buscarTexto(t);
    },

    async consultar(codigo) {
      const c = String(codigo || '').trim();
      if (!c) return;
      this.texto = c;
      this._ultima = ['consultar', c];
      const r = await this.carga.correr(() => api('/api/guias/' + encodeURIComponent(c), { unico: 'buscar-guia' }));
      if (!r) { this._enfocar(); return; }
      this.buscado = c;
      urlEstado.escribir({ g: c });
      if (r.estado.clave === 'no_existe') {
        Sonido.error();
        this.r = null;
        this.lista = [];
        this.modo = 'no_existe';
        this._enfocar();
        this.lista = await this._parecidas(c);
        return;
      }
      Sonido.ok();
      this.r = r;
      this.lista = [];
      this.modo = 'guia';
      this._enfocar();
    },

    async buscarTexto(t) {
      this._ultima = ['buscarTexto', t];
      const r = await this.carga.correr(() => api('/api/guias?q=' + encodeURIComponent(t), { unico: 'buscar-guia' }));
      if (!r) { this._enfocar(); return; }
      this.buscado = t;
      urlEstado.escribir({ g: t });
      this.r = null;
      this.lista = Array.isArray(r) ? r : [];
      this.modo = 'texto';
      if (!this.lista.length) Sonido.error();
      this._enfocar();
    },

    async _parecidas(c) {
      try {
        const r = await api('/api/guias?q=' + encodeURIComponent(c), { unico: 'guias-parecidas' });
        return Array.isArray(r) ? r : [];
      } catch (e) {
        return [];       // dato de apoyo: si no llegan, se dice que no hay parecidas
      }
    },

    /* «Reintentar» del error */
    repetir() {
      if (!this._ultima) return this.buscar();
      const [fn, arg] = this._ultima;
      return this[fn](arg);
    },

    /* Después de guardar, anular o cambiar soportes: la misma guía otra vez, sin sonido ni mover el foco */
    async refrescar() {
      if (this.modo !== 'guia' || !this.buscado) return;
      try {
        const r = await api('/api/guias/' + encodeURIComponent(this.buscado), { unico: 'buscar-guia', sesion: false });
        if (r && r.estado.clave !== 'no_existe') this.r = r;
      } catch (e) {
        if (!e.viejo) avisarError(e);
      }
    },

    limpiar() {
      this.texto = '';
      this.buscado = '';
      this.r = null;
      this.lista = [];
      this.modo = 'inicio';
      this.carga.error = '';
      urlEstado.escribir({ g: '' });
      this._enfocar();
    },

    alEscape(e) {
      if (!this.texto && this.modo === 'inicio') return;
      e.preventDefault();
      this.limpiar();
    },

    _enfocar() {
      this.$nextTick(() => {
        const el = this.$refs.texto;
        if (!el) return;
        el.focus();
        el.select();
      });
    },

    async copiar() {
      const g = this.r ? this.r.guia : '';
      if (!g) return;
      let ok = false;
      try {
        if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(g); ok = true; }
      } catch (e) { ok = false; }
      if (!ok) {
        // Fuera de https (otro equipo de la oficina) no hay portapapeles moderno: se copia con una selección
        const t = document.createElement('textarea');
        t.value = g;
        t.setAttribute('readonly', '');
        t.className = 'oculto-visual';
        document.body.appendChild(t);
        t.select();
        try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
        t.remove();
      }
      if (ok) avisar('Número de guía copiado', { detalle: g });
      else avisar('No se pudo copiar el número', { tipo: 'atencion', detalle: 'Selecciónelo y cópielo con Ctrl+C.' });
    },

    // ------------------------------------------------------------------------------------------- la guía
    _ventas() {
      return this.r ? this.r.movimientos.filter(m => !m.anulado && m.tipo === 'ingreso' && m.categoria_clave !== 'recaudo') : [];
    },

    /* El registro sobre el que actúan «Soportes» y «Editar» de la cabeza */
    principal() {
      const r = this.r;
      if (!r || !r.movimientos.length) return null;
      const ventas = this._ventas();
      const credito = ventas.find(m => m.es_credito);
      if (credito) return credito;
      if (ventas.length) return ventas[0];
      const vigentes = r.movimientos.filter(m => !m.anulado);
      return vigentes[0] || r.movimientos[r.movimientos.length - 1];
    },

    _dias(desde) {
      const a = Date.parse(desde), b = Date.parse(this.hoy);
      return Number.isFinite(a) && Number.isFinite(b) ? Math.round((b - a) / 86400000) : 0;
    },

    /* Una frase con lo que pasó con la guía (GU2) */
    resumen() {
      const r = this.r;
      if (!r) return '';
      const m = this.principal();
      const p = r.plataforma;
      switch (r.estado.clave) {
        case 'credito_pendiente': {
          const dias = this._dias(m.fecha);
          // con abonos ya no está «sin pagar»: dice lo que le falta (el saldo, como la línea de abajo)
          const espera = r.estado.abonado ? ` Le faltan ${pesos(r.estado.saldo)} por pagar.`
            : dias > 0 ? ` Lleva ${plural(dias, 'día', 'días')} sin pagar.` : ' Sigue sin pagar.';
          return `Venta a crédito${m.tercero ? ' de ' + m.tercero : ''} por ${pesos(m.valor)}, registrada el ${fechaLarga(m.fecha)}.${espera}`;
        }
        case 'credito_pagado':
          return `Venta a crédito${m.tercero ? ' de ' + m.tercero : ''} por ${pesos(m.valor)}, registrada el `
            + `${fechaLarga(m.fecha)}. Se pagó el ${fechaLarga(m.cobrado_en)}.`;
        case 'registrada':
          if (m.tipo === 'ingreso' && m.categoria_clave !== 'recaudo') {
            return `Venta registrada el ${fechaLarga(m.fecha)} por ${pesos(m.valor)}${m.cuenta ? ', pagada en ' + m.cuenta : ''}.`;
          }
          return `${etiquetaTipo(m)} ${etiquetaTipo(m) === 'Entrega' ? 'registrada' : 'registrado'} el ${fechaLarga(m.fecha)} por ${pesos(m.valor)}.`;
        case 'anulada':
          return `Se registró el ${fechaLarga(m.fecha)} por ${pesos(m.valor)} y después se anuló.`
            + (m.motivo_anulacion ? ` Motivo: ${m.motivo_anulacion}.` : '');
        case 'solo_reporte':
          return `Está en el reporte de Certipostal${p && p.fecha ? ' del ' + fechaLarga(p.fecha) : ''}`
            + `${p && p.valor ? ' por ' + pesos(p.valor) : ''}, pero no se ha registrado en ninguna caja.`;
        default:
          return '';
      }
    },

    /* Segunda línea: de quién, para quién y a dónde */
    resumenEnvio() {
      const r = this.r;
      if (!r) return '';
      const p = r.plataforma || {};
      const m = this.principal() || {};
      const remitente = p.remitente || '';
      const destinatario = p.destinatario || m.destinatario || '';
      const destino = p.destino || m.destino || '';
      let t = '';
      if (remitente) t = 'De ' + remitente;
      if (destinatario) t += (t ? ' para ' : 'Para ') + destinatario;
      if (destino) t += (t ? ' · ' : 'Destino: ') + destino;
      return t;
    },

    urlRegistrar() { return '/caja?guia=' + encodeURIComponent(this.r ? this.r.guia : ''); },
    /* «Registrar el pago»: Cartera abre al cliente con esta guía ya marcada (?guia=, como la pistola en Cartera) */
    urlCobrar() {
      const r = this.r;
      return '/cartera?cliente=' + encodeURIComponent((r && r.estado.cliente_id) || 0)
        + '&guia=' + encodeURIComponent(r ? r.guia : '');
    },

    adjuntosDe(id) { return this.r ? this.r.adjuntos.filter(a => a.movimiento_id === id) : []; },

    detalle(m) {
      const partes = [];
      if (m.es_credito) {
        // con abonos (m.abonado, de /api/guias), lo que debe de lo que vale, como la línea de la caja
        partes.push(`Crédito de ${m.tercero || 'un cliente sin nombre'}`
          + (m.cobrado_en ? `, pagado el ${fechaCorta(m.cobrado_en)}`
            : m.abonado > 0 && !m.anulado ? `, debe ${pesos(m.valor - m.abonado)} de ${pesos(m.valor)}` : ', sin pagar'));
      } else {
        if (m.cuenta) partes.push(m.cuenta);
        if (m.tercero) partes.push(m.tercero);
      }
      if (m.categoria && m.categoria_clave !== 'envios') partes.push(m.categoria);
      for (const x of [m.destino, m.destinatario, m.descripcion]) if (x) partes.push(x);
      if (m.orden) partes.push('Orden ' + m.orden);
      if (m.comprobante) partes.push('Recibo ' + m.comprobante);
      return partes.join(' · ');
    },

    datosReporte() {
      const p = this.r && this.r.plataforma;
      if (!p) return [];
      const fila = (rotulo, valor, clase) => (valor ? { rotulo, valor: String(valor), clase } : null);
      return [
        fila('Fecha', p.fecha ? fechaCorta(p.fecha) + (p.hora ? ' · ' + String(p.hora).slice(0, 5) : '') : '', 'num'),
        fila('Origen', p.origen),
        fila('Destino', p.destino),
        fila('Remitente', p.remitente),
        fila('Documento del remitente', p.remitente_doc, 'num'),
        fila('Teléfono del remitente', p.remitente_tel, 'num'),
        fila('Destinatario', p.destinatario),
        fila('Dirección', p.direccion),
        fila('Servicio', p.tipo_servicio),
        fila('Forma de pago', p.forma_pago),
        fila('Orden', p.orden, 'num'),
        fila('Código de impresión', p.codigo_impresion, 'num'),
      ].filter(Boolean);
    },

    verSoportes(m) {
      if (!m) return;
      abrirSoportes({ movimiento_id: m.id, titulo: 'Soportes de la guía ' + (m.guia || (this.r ? this.r.guia : '')) });
    },
    verSoporte(movimientoId, i) { abrirVisor({ lista: this.adjuntosDe(movimientoId), indice: i }); },
    editar(m) { if (m) editarMovimiento(m); },

    // ------------------------------------------------------------------------------------------- la lista
    tituloLista() { return this.modo === 'texto' ? `Guías de «${this.buscado}»` : 'Guías parecidas'; },
    notaLista() {
      const n = this.lista.length;
      if (!n) return '';
      return plural(n, 'guía', 'guías') + (n >= LIMITE ? ' · las más recientes' : '');
    },
    resaltarNumero() { return esCodigo(this.buscado) ? this.buscado : ''; },
    resaltarTexto() { return this.modo === 'texto' ? this.buscado : ''; },
    destinatarioOCliente(g) { return [g.destinatario, g.cliente].filter(Boolean).join(' · ') || '—'; },
  }));
});
