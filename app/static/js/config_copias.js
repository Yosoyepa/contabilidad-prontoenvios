/* Configuración · Copias de seguridad (F02; SER-08, API-10, API-11, CF9). Componente copiasConfig de
   config/_copias.html. Todo llega de GET /api/copias (app/web/copias.py):

   - Arriba, cómo están las copias: «Última copia: hoy, 8:02 a. m.» y «Última copia fuera de este computador: hace 3
     días, en E:\Copias», con «Copiar ahora» (POST /api/copias: copia aquí y, si hay carpeta, también la segunda copia).
   - Segunda copia: elegir la carpeta con el cuadro de Windows (elegirCarpeta) y confirmar la advertencia (esa memoria
     lleva toda la contabilidad); el programa la prueba escribiendo un archivo (PUT /api/copias/carpeta-externa).
     «Guardar ahora» (POST /api/copias/externa), «Abrir la carpeta», «Cambiar…» y «Dejar de guardarla» (DELETE).
     Mientras se guarda en segundo plano, la pantalla pregunta cada segundo y medio cómo va.
   - Copia automática (PUT /api/config respaldo_automatico): al abrir el programa y al cerrar la caja.
   - Copias de este computador: «Descargar» y «Recuperar…». Recuperar revisa la copia, la compara con hoy («se
     perderían 7»), pide la contraseña y antes guarda cómo están los datos; después se puede deshacer.
   - Recuperar desde un archivo (.db o el .zip de «Descargar todo», con elegirArchivo) y «Descargar todo».
   Los enlaces de Pendientes: ?copiar=1 hace la copia al abrir; ?copiar=externa guarda la segunda copia (o, si no hay
   carpeta, lleva a elegirla). */
'use strict';

document.addEventListener('alpine:init', () => {
  const NBSP = '\u00a0';
  const MOSTRAR = 8;               // copias a la vista antes de «Ver todas»

  /* 1234567 bytes → «1,2 MB» (coma decimal, como en la oficina). */
  function tamano(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n}${NBSP}bytes`;
    const unidades = ['KB', 'MB', 'GB', 'TB'];
    let v = n / 1024, i = 0;
    while (v >= 1024 && i < unidades.length - 1) { v /= 1024; i++; }
    const texto = v >= 100 ? String(Math.round(v)) : v.toFixed(1).replace('.', ',').replace(/,0$/, '');
    return `${texto}${NBSP}${unidades[i]}`;
  }

  /* Días entre una marca 'AAAA-MM-DD HH:MM:SS' y hoy (en este computador). */
  function diasDesde(fh) {
    const iso = String(fh || '').slice(0, 10);
    if (!iso) return null;
    const a = new Date(`${iso}T12:00:00`), b = new Date(`${hoyISO()}T12:00:00`);
    if (isNaN(a) || isNaN(b)) return null;
    return Math.round((b - a) / 86400000);
  }


  /* 'E:\Copias\contabilidad_x.db' → 'contabilidad_x.db'; la carpeta, 'E:\Copias'. */
  function nombreDeRuta(ruta) { return String(ruta || '').split(/[\\/]/).pop(); }
  function carpetaDeRuta(ruta) {
    const t = String(ruta || '');
    const i = Math.max(t.lastIndexOf('\\'), t.lastIndexOf('/'));
    return i > 0 ? t.slice(0, i) : '';
  }

  /* El pie de la barra lateral («Copia de seguridad · Hoy, 10:29 a. m.») lo arma el servidor al abrir la página: después
     de copiar o recuperar aquí se quedaba con la hora vieja (revisión RCO-08). Se avisa con el evento copias-cambiadas
     y base.html pone la copia nueva, al día, aunque antes estuviera en alerta o dijera «Sin copia de seguridad». */
  let ultimaEnBarra;                           // undefined: todavía no llegó el estado
  function barraAlDia(estado) {
    const u = estado && estado.ultima;
    const fh = u ? u.fecha_hora : null;
    if (ultimaEnBarra === undefined) { ultimaEnBarra = fh; return; }      // al abrir, el pie ya viene al día
    if (!u || fh === ultimaEnBarra) return;
    ultimaEnBarra = fh;
    if (!/^hoy\b/.test(u.cuando || '')) return;
    window.dispatchEvent(new CustomEvent('copias-cambiadas', { detail: { fecha_hora: u.fecha_hora, cuando: u.cuando } }));
  }

  const RECUPERAR_VACIO = () => ({
    origen: 'copia', nombre: '', ruta: '', fecha: '', titulo: '', detalle: '',
    cargando: false, error: '', resumen: null, clave: '', errorClave: '', enviando: false, listo: null,
  });

  Alpine.data('copiasConfig', () => ({
    carga: estadoCarga(),
    e: null,                 // GET /api/copias
    ocupado: '',             // 'copiar' | 'externa' | 'carpeta' | 'quitar' | 'automatica' | 'deshacer' | 'archivo'
    errorExterna: '',
    todas: false,
    dlg: false,
    r: RECUPERAR_VACIO(),
    _reloj: null,
    _trabajoAntes: null,
    _quitarFoco: null,

    init() {
      this.cargar().then(() => this.alAbrir());
      this._quitarFoco = alRecuperarFoco(() => this.cargar(true), 30);
    },

    destroy() {
      clearTimeout(this._reloj);
      if (this._quitarFoco) this._quitarFoco();
    },

    /* ------------------------------------------------------------------ datos */
    async cargar(silencio = false) {
      let r;
      if (silencio && this.e) {
        try { r = await api('/api/copias', { unico: 'copias-estado', sesion: false }); } catch (e) { return; }
      } else {
        r = await this.carga.correr(() => api('/api/copias', { unico: 'copias-estado' }));
      }
      if (r) this.poner(r);
    },

    poner(estado) {
      const antes = this._trabajoAntes;
      this.e = estado;
      barraAlDia(estado);
      const t = estado.trabajo;
      // Terminó la segunda copia que se estaba guardando: se dice cómo le fue
      if (antes === 'en_curso' && t && t.estado !== 'en_curso') {
        if (t.estado === 'listo') {
          avisar('Segunda copia guardada', { detalle: t.soportes
            ? `${plural(t.soportes, 'soporte nuevo', 'soportes nuevos')} en ${estado.externa ? estado.externa.copias : 'la carpeta'}.`
            : `En ${estado.externa ? estado.externa.copias : 'la carpeta elegida'}.` });
        } else {
          avisar('No se pudo guardar la segunda copia', { tipo: 'error', detalle: t.mensaje || '' });
        }
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      }
      this._trabajoAntes = t ? t.estado : null;
      clearTimeout(this._reloj);
      if (t && t.estado === 'en_curso') this._reloj = setTimeout(() => this.cargar(true), 1500);
    },

    /* Lo que piden los enlaces de Pendientes (?copiar=1, ?copiar=externa). */
    alAbrir() {
      const { copiar } = urlEstado.leer({ copiar: '' });
      if (!copiar || !this.e) return;
      urlEstado.escribir({ copiar: '' });
      if (copiar === 'externa') {
        if (this.e.externa) this.guardarExterna();
        else this.$nextTick(() => {
          const zona = document.getElementById('segunda-copia');
          if (zona) zona.scrollIntoView({ block: 'start' });
          const b = this.$refs.elegir;
          if (b) b.focus();
        });
      } else {
        this.copiarAhora();
      }
    },

    /* ------------------------------------------------------------------ textos del estado */
    tipoLocal() {
      if (!this.e) return '';
      if (this.e.fallo) return 'error';
      if (!this.e.ultima) return 'alerta';
      const d = diasDesde(this.e.ultima.fecha_hora);
      return d !== null && d <= 1 ? 'bien' : 'alerta';
    },
    notaLocal() {
      if (!this.e) return '';
      if (!this.e.ultima) return 'Haga clic en «Copiar ahora» para hacer la primera.';
      const n = this.e.copias.filter(c => c.valida).length;
      return `${this.e.ultima.motivo_texto}.${NBSP}${plural(n, 'copia guardada', 'copias guardadas')} en este computador.`;
    },
    tipoExterna() {
      const x = this.e && this.e.externa;
      if (!this.e) return '';
      if (!x) return 'alerta';
      if (x.fallo) return 'error';
      if (!x.ultima || !x.conectada) return 'alerta';
      const aviso = Number(this.e.aviso_dias) || 0;
      return aviso > 0 && x.dias !== null && x.dias >= aviso ? 'alerta' : 'bien';
    },
    notaExterna() {
      const x = this.e && this.e.externa;
      if (!this.e) return '';
      if (!x) return 'Si el computador se daña o se pierde, se pierden también las copias que tiene adentro.';
      if (this.trabajando()) return 'Guardando ahora mismo…';
      if (!x.conectada) return `No se encuentra «${x.carpeta}». Conecte la memoria o el disco.`;
      if (!x.ultima) return 'Todavía no se ha guardado ninguna allí.';
      const aviso = Number(this.e.aviso_dias) || 0;
      if (aviso > 0) return `Pendientes avisa si pasan ${plural(aviso, 'día', 'días')} sin guardarla.`;
      return 'Se guarda cada vez que se hace una copia, si la memoria está conectada.';
    },
    /* «hoy, 7:54 a. m.»; si fue hace días, también la fecha: «hace 3 días (4 dic 2026, 7:54 a. m.)». */
    textoUltimaExterna() {
      const x = this.e && this.e.externa;
      if (!x || !x.ultima) return 'Todavía no se ha guardado';
      return /^(hoy|ayer)\b/.test(x.cuando || '') ? x.cuando : `${x.cuando} (${marcaTiempo(x.ultima)})`;
    },
    trabajando() { return !!(this.e && this.e.trabajo && this.e.trabajo.estado === 'en_curso'); },
    textoTrabajo() {
      const t = this.e && this.e.trabajo;
      if (!t) return '';
      if (t.total) return `Revisando los soportes: ${numero(t.hechos)} de ${numero(t.total)}.`;
      return 'Copiando los datos…';
    },
    errorTrabajo() {
      const t = this.e && this.e.trabajo;
      // el error que no queda en la bitácora (memoria desconectada): si quedó, ya lo dice externa.fallo
      return t && t.estado === 'error' && !(this.e.externa && this.e.externa.fallo) ? t.mensaje : '';
    },
    hastaDeshacer() { return this.e && this.e.deshacer ? hora(this.e.deshacer.hasta) : ''; },

    /* ------------------------------------------------------------------ lista de copias */
    copiasVisibles() {
      const c = (this.e && this.e.copias) || [];
      return this.todas ? c : c.slice(0, MOSTRAR);
    },
    sobran() { return Math.max(0, ((this.e && this.e.copias) || []).length - MOSTRAR); },
    pesoTotal() { return tamano(((this.e && this.e.copias) || []).reduce((s, c) => s + (Number(c.tamano) || 0), 0)); },
    resumenLista() {
      const c = (this.e && this.e.copias) || [];
      return c.length ? `${plural(c.length, 'copia', 'copias')}${NBSP}· ${this.pesoTotal()}` : '';
    },
    tamano,
    carpetaDeRuta,
    fechaCopia(c) { return marcaTiempo(c.fecha_hora); },
    textoPaquete() {
      const p = this.e && this.e.paquete;
      if (!p) return '';
      return `Unos ${tamano(p.tamano)}` + (p.soportes ? `, con ${plural(p.soportes, 'soporte', 'soportes')}.` : ', sin soportes.');
    },

    /* ------------------------------------------------------------------ acciones */
    async copiarAhora() {
      if (this.ocupado || !this.e) return;
      this.ocupado = 'copiar';
      try {
        const r = await api('/api/copias', { method: 'POST' });
        this.poner(r.estado);
        const extra = r.estado.externa && r.estado.externa.conectada
          ? ' También se está guardando la segunda copia.' : '';
        avisar('Copia de seguridad hecha', { detalle: `Ya quedó guardada en este computador.${extra}` });
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      } catch (e) {
        avisarError(e);
        this.cargar(true);
      } finally {
        this.ocupado = '';
      }
    },

    async guardarExterna() {
      if (this.ocupado || !this.e || !this.e.externa) return;
      this.ocupado = 'externa';
      this.errorExterna = '';
      try {
        const r = await api('/api/copias/externa', { method: 'POST' });
        this.poner(r.estado);
      } catch (e) {
        this.errorExterna = e.message || '';
        avisarError(e);
      } finally {
        this.ocupado = '';
      }
    },

    async elegirExterna() {
      if (this.ocupado || !this.e) return;
      const x = this.e.externa;
      const ruta = await elegirCarpeta('Elija la memoria USB, el disco externo o la carpeta de OneDrive o Google Drive',
        x ? x.carpeta : '');
      if (!ruta) return;
      const ok = await confirmar({
        titulo: `¿Guardar la segunda copia en «${ruta}»?`,
        mensaje: 'Allí va a quedar toda la contabilidad: movimientos, clientes, cartera y las fotos de los soportes. '
          + 'Guarde esa memoria en un lugar seguro y no la preste.',
        detalle: 'El programa crea adentro la carpeta «Copias de contabilidad». Antes prueba que se pueda escribir allí.',
        boton: 'Sí, guardar allí',
      });
      if (!ok) return;
      this.ocupado = 'carpeta';
      this.errorExterna = '';
      try {
        const r = await api('/api/copias/carpeta-externa', { method: 'PUT', body: { ruta } });
        this.poner(r.estado);
        avisar('Carpeta de la segunda copia elegida', { detalle: 'La primera segunda copia se está guardando ahora.' });
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      } catch (e) {
        this.errorExterna = e.message || '';
        if (e.sesion) avisarError(e);
      } finally {
        this.ocupado = '';
      }
    },

    async quitarExterna() {
      if (this.ocupado || !this.e || !this.e.externa) return;
      const ok = await confirmar({
        titulo: '¿Dejar de guardar la segunda copia?',
        mensaje: 'Desde ahora las copias quedan solo en este computador. Si se daña o se pierde, se pierden con él.',
        detalle: `Lo que ya está en «${this.e.externa.copias}» no se borra.`,
        boton: 'Sí, dejar de guardarla', peligro: true,
      });
      if (!ok) return;
      this.ocupado = 'quitar';
      try {
        const r = await api('/api/copias/carpeta-externa', { method: 'DELETE' });
        this.poner(r.estado);
        this.errorExterna = '';
        avisar('Ya no se guarda la segunda copia');
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      } catch (e) {
        avisarError(e);
      } finally {
        this.ocupado = '';
      }
    },

    async cambiarAutomatica(ev) {
      const encender = ev.target.checked;
      if (!this.e || this.ocupado) { ev.target.checked = !encender; return; }
      if (!encender) {
        const ok = await confirmar({
          titulo: '¿Apagar la copia automática?',
          mensaje: 'Sin ella, solo habrá copias cuando alguien haga clic en «Copiar ahora». '
            + 'Si el computador falla, se puede perder lo de varios días.',
          boton: 'Sí, apagarla', peligro: true,
        });
        if (!ok) { ev.target.checked = true; return; }
      }
      this.ocupado = 'automatica';
      try {
        await api('/api/config', { method: 'PUT', body: { respaldo_automatico: encender ? 'si' : 'no' } });
        this.e.automatica = encender;
        avisar(encender ? 'Copia automática encendida' : 'Copia automática apagada', {
          detalle: encender ? 'Se copia al abrir el programa y al cerrar la caja.' : 'Recuerde copiar a mano.' });
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      } catch (e) {
        ev.target.checked = !encender;
        avisarError(e);
      } finally {
        this.ocupado = '';
      }
    },

    abrirCarpeta(cual) { mostrarCarpeta(cual); },

    descargarCopia(c) { descargar(`/api/copias/${encodeURIComponent(c.nombre)}/descargar`, c.nombre); },

    descargarTodo() { descargar('/api/copias/paquete'); },

    /* ------------------------------------------------------------------ recuperar */
    recuperarCopia(c) {
      if (!c.valida) return;
      this.r = {
        ...RECUPERAR_VACIO(), origen: 'copia', nombre: c.nombre, fecha: c.fecha_hora,
        titulo: `Recuperar la copia del ${marcaTiempo(c.fecha_hora)}`, detalle: c.motivo_texto,
      };
      this.dlg = true;
      this.revisar();
    },

    async recuperarArchivo() {
      if (this.ocupado || !this.e) return;
      const inicial = this.e.externa && this.e.externa.conectada ? this.e.externa.copias : '';
      this.ocupado = 'archivo';
      let ruta = null;
      try {
        ruta = await elegirArchivo('Elija la copia de seguridad',
          [{ nombre: 'Copia de la contabilidad (.db o .zip)', patron: '*.db;*.zip' }], inicial);
      } finally {
        this.ocupado = '';
      }
      if (!ruta) return;
      this.r = { ...RECUPERAR_VACIO(), origen: 'archivo', ruta, titulo: 'Recuperar desde un archivo',
                 detalle: nombreDeRuta(ruta) };
      this.dlg = true;
      this.revisar();
    },

    async revisar() {
      const r = this.r;
      r.cargando = true;
      r.error = '';
      r.resumen = null;
      try {
        const datos = r.origen === 'archivo'
          ? await api('/api/copias/desde-archivo/resumen', { method: 'POST', body: { ruta: r.ruta } })
          : await api(`/api/copias/${encodeURIComponent(r.nombre)}/resumen`);
        if (this.r !== r) return;
        r.resumen = datos;
        // El foco va a la contraseña sin mover la vista: primero se lee la comparación de arriba
        this.$nextTick(() => { if (this.$refs.clave) this.$refs.clave.focus({ preventScroll: true }); });
      } catch (e) {
        if (this.r !== r) return;
        r.error = e.message || Mensajes.inesperado;
        if (e.sesion) avisarError(e);
      } finally {
        if (this.r === r) r.cargando = false;
      }
    },

    /* Lo que la copia dice de sí misma, para el diálogo. */
    copiaR() { return (this.r.resumen && this.r.resumen.comparacion && this.r.resumen.comparacion.copia) || {}; },
    comparacion() { return (this.r.resumen && this.r.resumen.comparacion) || {}; },
    usuarioFuera() {
      const yo = Sesion.usuario();
      const usuarios = this.copiaR().usuarios || [];
      return !!(yo && usuarios.length && !usuarios.includes(yo.usuario));
    },
    textoUsuarios() {
      const u = this.copiaR().usuarios || [];
      return u.length ? u.map(x => `«${x}»`).join(', ') : '';
    },
    otroNegocio() {
      const n = this.copiaR().negocio || '';
      return n && n !== (document.querySelector('.superior-negocio strong') || {}).textContent ? n : '';
    },

    async recuperar() {
      const r = this.r;
      if (r.enviando || !r.resumen) return;
      if (!r.clave) {
        r.errorClave = 'Escriba su contraseña para confirmar.';
        if (this.$refs.clave) this.$refs.clave.focus();
        return;
      }
      r.enviando = true;
      r.errorClave = '';
      try {
        const resp = r.origen === 'archivo'
          ? await api('/api/copias/desde-archivo/recuperar', { method: 'POST', body: { ruta: r.ruta, clave: r.clave } })
          : await api(`/api/copias/${encodeURIComponent(r.nombre)}/recuperar`, { method: 'POST', body: { clave: r.clave } });
        r.clave = '';
        this.despuesDeRecuperar(resp, 'Copia recuperada');
      } catch (e) {
        if (e.status === 400 || e.status === 429) {
          r.errorClave = e.message;
          r.clave = '';
          this.$nextTick(() => { if (this.$refs.clave) this.$refs.clave.focus(); });
        } else {
          r.error = e.message || Mensajes.inesperado;
          if (e.sesion) avisarError(e);
        }
      } finally {
        r.enviando = false;
      }
    },

    despuesDeRecuperar(resp, titulo) {
      const c = resp.copia || {};
      const detalle = c.movimientos
        ? `Ahora los datos llegan hasta el ${fechaLarga(c.hasta).replace(/^\S+ /, '')} con ${plural(c.movimientos, 'movimiento', 'movimientos')}.`
        : 'La copia no tenía movimientos.';
      window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
      if (!resp.sesion) {
        // Su usuario no está en la copia: tiene que volver a entrar
        this.r.listo = { titulo, detalle };
        return;
      }
      this.dlg = false;
      avisar(titulo, { detalle, ms: 12000,
        accion: resp.deshacer ? { texto: 'Deshacer', fn: () => this.deshacer(resp.deshacer.nombre) } : null });
      this.cargar(true);
    },

    async deshacer(nombre) {
      const n = nombre || (this.e && this.e.deshacer && this.e.deshacer.nombre);
      if (!n || this.ocupado) return;
      this.ocupado = 'deshacer';
      try {
        const resp = await api('/api/copias/deshacer', { method: 'POST', body: { nombre: n } });
        if (!resp.sesion) { location.href = '/login'; return; }
        avisar('Recuperación deshecha', { detalle: 'Los datos volvieron a como estaban antes de recuperar la copia.' });
        window.dispatchEvent(new CustomEvent('pendientes-cambiados'));
        this.cargar(true);
      } catch (e) {
        avisarError(e);
        this.cargar(true);
      } finally {
        this.ocupado = '';
      }
    },

    irAlIngreso() { location.href = '/login'; },

    cambiosDialogo() { return !!this.r.clave && !this.r.listo; },
  }));
});
