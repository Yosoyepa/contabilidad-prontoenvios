/* =====================================================================================================================
   Dos diálogos que abren varias pantallas desde JavaScript, con su marcado en _modales.html:

     soportes()          fotos, escaneos y PDF de un movimiento, un día o un cliente
                         abrirSoportes({movimiento_id | fecha | tercero_id, titulo}) o el evento window 'abrir-soportes'
                         Avisa cada cambio con el evento window 'soportes-cambiados' ({...destino, total}).
     editorMovimiento()  ver, cambiar, anular o restaurar un movimiento que ya existe
                         editarMovimiento(movimiento) o el evento window 'editar-movimiento' (basta {id}: el editor
                         pide el movimiento completo y sus límites a GET /api/movimientos/{id})
                         Al guardar, anular o restaurar dispara 'movimiento-guardado' con el movimiento como quedó.

   Y unas ayudas que usan también las pantallas que registran movimientos (Movimientos, la Caja):

     revisarSoportes(archivos)              {buenos, problema}: solo fotos o PDF, no vacíos, hasta 30 MB y 20 a la vez
     reciboDe(archivo) / soltarRecibo(r)    el recibo elegido antes de guardar (CJ21): nombre, peso y miniatura
     guardarRecibos(movimiento_id, recibos, token)
                                            lo sube apenas se crea el movimiento; token = el token_envio del movimiento:
                                            un reintento no duplica el movimiento ni el recibo
     guiaRepetida(e)                        el 409 de una guía ya registrada: {guia, fecha, valor} o null (los datos
                                            vienen al lado de `detail`, no dentro: no use e.detalle.guia)
     confirmarGuiaRepetida(datos, boton)    ¿guardar de todas formas?
     enfocarAlVerse(objetivo)               pone el foco en un elemento que x-show apenas va a mostrar (Alpine lo
                                            muestra en el cuadro siguiente: $nextTick llega antes y el foco se pierde)

   Los dos son diálogos de la pila de app.js (x-dialogo en _modales.html): Escape cierra solo el de arriba (el editor
   pregunta si tiene cambios; si se está anulando, Escape vuelve al editor), el clic en el velo cierra solo si se
   presionó y soltó ahí, el foco entra y vuelve a su sitio. Lo que confirman usa confirmar() o va dentro del mismo
   diálogo (el motivo de la anulación), nunca los cuadros propios del navegador, y los archivos se ven en el visor (abrirVisor),
   nunca en otra ventana.
   Lo que crea un soporte (subir, pegar, escanear, traer de la carpeta) manda token_envio = tokenEnvio(), uno por cada
   vez que la persona lo pide; si api() reintenta ese envío (después de «Su sesión terminó») va el mismo. El editor no
   crea movimientos: solo cambia uno que ya existe (PUT, que no duplica) y no envía una fecha imposible (FRO-09).
   MV9: lo que el servidor rechazaría (día o mes cerrado, la entrega del cierre, el pago de créditos, un crédito ya
   cobrado) llega en `limites`; el editor deshabilita esos campos y dice por qué antes de que la persona lo intente.
   ===================================================================================================================== */
'use strict';

/* ---------- foco ---------- */
/** Enfoca `objetivo` (un elemento, un id o una función que lo devuelve) cuando ya se ve. x-show muestra en el cuadro
    siguiente (requestAnimationFrame) y un foco antes de eso no queda: se vuelve a intentar cada 16 ms, hasta 20 veces.
    Devuelve una promesa con el elemento enfocado (o null). */
function enfocarAlVerse(objetivo, { seleccionar = false } = {}) {
  const buscar = () => {
    if (typeof objetivo === 'function') return objetivo();
    if (typeof objetivo === 'string') return document.getElementById(objetivo);
    return objetivo;
  };
  return new Promise(listo => {
    let intentos = 0;
    const probar = () => {
      const el = buscar();
      if (el && el.getClientRects().length && !el.matches(':disabled')) {
        el.focus();
        if (seleccionar && typeof el.select === 'function') el.select();
        if (document.activeElement === el) { listo(el); return; }
      }
      if (++intentos >= 20) { listo(null); return; }
      setTimeout(probar, 16);
    };
    probar();
  });
}

/* ---------- archivos de soportes ---------- */
const SOPORTES_EXTENSIONES = /\.(jpe?g|png|gif|webp|bmp|tiff?|heic|heif|pdf)$/i;
const SOPORTES_MB = 30;              // los mismos límites del programa (web/subidas.py)
const SOPORTES_POR_ENVIO = 20;

/** {buenos: [File], problema: 'frase' | ''}: lo que se puede guardar y, si algo quedó afuera, por qué. */
function revisarSoportes(elegidos) {
  const archivos = Array.from(elegidos || []);
  const buenos = [], fuera = [];
  for (const a of archivos) {
    const nombre = a.name || 'archivo';
    if (!SOPORTES_EXTENSIONES.test(nombre)) fuera.push(`«${nombre}» no es una foto ni un PDF.`);
    else if (!a.size) fuera.push(`«${nombre}» está vacío.`);
    else if (a.size > SOPORTES_MB * 1024 * 1024) fuera.push(`«${nombre}» pesa más de ${SOPORTES_MB} MB.`);
    else buenos.push(a);
  }
  let problema = '';
  if (fuera.length === 1) problema = fuera[0];
  else if (fuera.length > 1) problema = `${numero(fuera.length)} archivos no se agregaron: solo fotos o PDF de hasta ${SOPORTES_MB} MB.`;
  if (buenos.length > SOPORTES_POR_ENVIO) {
    problema = `Se agregan ${SOPORTES_POR_ENVIO} archivos a la vez: elija los demás en otra tanda.`;
    buenos.length = SOPORTES_POR_ENVIO;
  }
  return { buenos, problema };
}

/** «PDF», «JPG», «HEIC»…: lo que se ve en la miniatura de un archivo que el navegador no muestra como foto. */
function extensionDe(nombre) {
  const m = /\.([a-z0-9]{2,5})$/i.exec(String(nombre || ''));
  return m ? m[1].toUpperCase() : 'Archivo';
}

/** «245 KB», «1,4 MB» */
function pesoArchivo(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024 * 1024) return `${numero(Math.max(1, Math.round(n / 1024)))} KB`;
  return `${(n / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
}

/* ---------- recibo de un movimiento que todavía no se guarda (CJ21) ---------- */
/** El recibo que la persona eligió en el formulario: {archivo, nombre, peso, esImagen, url}. Las fotos traen una
    miniatura (url blob:, que soltarRecibo libera). null si el archivo no sirve (avisa por qué). */
function reciboDe(archivo) {
  if (!archivo) return null;
  const { buenos, problema } = revisarSoportes([archivo]);
  if (!buenos.length) { avisar(problema || 'Ese archivo no se puede agregar.', { tipo: 'atencion' }); return null; }
  const esImagen = /\.(jpe?g|png|gif|webp|bmp)$/i.test(archivo.name || '');
  return {
    archivo, nombre: archivo.name || 'recibo', peso: pesoArchivo(archivo.size), esImagen,
    url: esImagen && window.URL ? URL.createObjectURL(archivo) : '',
  };
}

function soltarRecibo(recibo) {
  if (recibo && recibo.url && window.URL) URL.revokeObjectURL(recibo.url);
}

/** Sube los recibos de un movimiento que se acaba de crear. `token` es el token_envio con que se creó: el de los
    recibos se arma con él, así que repetir el mismo envío no guarda dos veces ni el movimiento ni el recibo. */
async function guardarRecibos(movimientoId, recibos, token) {
  const lista = (recibos || []).filter(r => r && r.archivo);
  if (!movimientoId || !lista.length) return [];
  const form = new FormData();
  for (const r of lista) form.append('archivos', r.archivo);
  form.append('movimiento_id', movimientoId);
  form.append('token_envio', (token || tokenEnvio()) + ':recibo');
  const guardados = await api('/api/adjuntos', { method: 'POST', form });
  window.dispatchEvent(new CustomEvent('soportes-cambiados', {
    detail: { movimiento_id: movimientoId, fecha: null, tercero_id: null, total: (guardados || []).length },
  }));
  return guardados || [];
}

/** Los datos del 409 de una guía ya registrada ({guia, fecha, valor, movimiento_id}) o null si el error es otro.
    El programa los manda AL LADO de `detail` (web/errores.py: {"detail": frase, "mensaje": frase, guia, fecha, ...});
    api() los deja en e.datos (el cuerpo de la respuesta); también se miran en e.detalle, por si vinieron como objeto.
    La frase («La guía 123 ya se registró el sábado 6 de diciembre por $ 12.000.») no se lee: no trae el año. */
function guiaRepetida(e) {
  if (!e || e.status !== 409) return null;
  for (const d of [e.datos, e.detalle]) {
    if (d && typeof d === 'object' && d.guia) return d;
  }
  return null;
}

/** El 409 de una guía ya registrada (lo que devuelve guiaRepetida): pregunta si se guarda de todas formas.
    true / false. Como pregunta de peligro (botón rojo, foco en «No, revisar»): un Enter de más no deja la misma venta
    dos veces. El día, como lo dice la oficina (la frase del programa): «hoy» o «el sábado 6 de diciembre» (con el año
    solo si no es el de hoy). */
function confirmarGuiaRepetida(d, boton = 'Sí, guardar de todas formas', mensaje = '') {
  const valor = d && d.valor ? ` por ${pesos(d.valor)}` : '';
  const larga = fechaLarga(d.fecha);
  const esteAnio = String(d.fecha || '').slice(0, 4) === hoyISO().slice(0, 4);
  const cuando = d.fecha === hoyISO() ? 'hoy'
    : larga ? 'el ' + (esteAnio ? larga.replace(/ de \d{4}$/, '') : larga) : 'antes';
  return confirmar({
    titulo: `La guía ${d.guia} ya se registró ${cuando}${valor}`,
    mensaje: mensaje || 'Si la guarda otra vez, la misma venta queda dos veces en la caja y en los informes.',
    boton, cancelar: 'No, revisar', peligro: true, icono: 'alerta',
  });
}

/* ---------- soportes (fotos, escaneos y PDF) ---------- */
function soportes() {
  return {
    abierto: false, destino: {}, titulo: 'Soportes', lista: [], cargando: false, error: '',
    subiendo: false, escaneando: false, adjuntando: false, arrastrando: false,
    verCarpeta: false, cargandoCarpeta: false, carpeta: '', archivosCarpeta: [], _pedido: 0,
    // «Tomar foto» solo en una pantalla táctil (tableta o celular de la oficina); con ratón no hace falta (CJ22)
    tactil: !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches),

    abrir(d = {}) {
      this.destino = { movimiento_id: d.movimiento_id || null, fecha: d.fecha || null, tercero_id: d.tercero_id || null };
      this.titulo = d.titulo || 'Soportes';
      Object.assign(this, { lista: [], error: '', arrastrando: false, verCarpeta: false, archivosCarpeta: [], carpeta: '' });
      this.abierto = true;
      return this.cargar();
    },
    /* x-dialogo lo cierra (Escape, «Cerrar», clic en el velo) y avisa con dialogo-cerrado */
    alCerrar() {
      Object.assign(this, { arrastrando: false, verCarpeta: false, archivosCarpeta: [] });
    },
    /* Bajo el título: «3 soportes» (nada mientras carga la primera vez) */
    cuenta() {
      const n = this.lista.length;
      if (!n) return this.cargando || this.error ? '' : 'Sin soportes todavía';
      return plural(n, 'soporte', 'soportes');
    },
    /* Lo que dice el cuadro vacío: los soportes de un cliente son sus papeles, no recibos ni facturas (R2-05) */
    textoSinSoportes() {
      return this.destino.tercero_id
        ? 'Agregue el RUT, la cédula, los contratos o cualquier papel del cliente.'
        : 'Agregue la foto del recibo, la factura o el comprobante para tenerlo a la mano.';
    },
    ocupado() { return this.subiendo || this.escaneando || this.adjuntando; },
    textoZona() {
      if (this.arrastrando) return 'Suelte aquí para guardar.';
      return 'Arrastre aquí fotos o PDF, o elija cómo agregarlos. También puede pegar una imagen copiada con Ctrl+V.';
    },
    _consulta() {
      const d = this.destino;
      if (d.movimiento_id) return 'movimiento_id=' + encodeURIComponent(d.movimiento_id);
      if (d.fecha) return 'fecha=' + encodeURIComponent(d.fecha);
      return 'tercero_id=' + encodeURIComponent(d.tercero_id);
    },
    async cargar() {
      const n = ++this._pedido;
      this.cargando = true;
      this.error = '';
      try {
        const r = await api('/api/adjuntos?' + this._consulta(), { unico: 'soportes' });
        if (n === this._pedido) this.lista = Array.isArray(r) ? r : [];
      } catch (e) {
        if (e.viejo || n !== this._pedido) return;
        this.error = e.message || Mensajes.inesperado;
        if (e.sesion) avisarError(e);
      } finally {
        if (n === this._pedido) this.cargando = false;
      }
    },
    _avisarCambio() {
      window.dispatchEvent(new CustomEvent('soportes-cambiados', { detail: { ...this.destino, total: this.lista.length } }));
    },
    tipoArchivo(a) { return extensionDe(a && a.nombre); },

    /* Arrastrar y soltar en cualquier parte del diálogo (soltar afuera de la zona no abre el archivo en la ventana) */
    dejar(e) {
      const panel = e.currentTarget;
      if (!e.relatedTarget || !panel.contains(e.relatedTarget)) this.arrastrando = false;
    },
    soltar(e) {
      this.arrastrando = false;
      const archivos = e.dataTransfer ? e.dataTransfer.files : null;
      if (archivos && archivos.length) this.subir(archivos);
    },
    /* Ctrl+V con una imagen copiada (una captura de pantalla, la foto de un chat) la guarda como soporte */
    pegar(e) {
      const archivos = Array.from((e.clipboardData && e.clipboardData.files) || []);
      if (!archivos.length || _esEditable(e.target)) return;
      e.preventDefault();
      this.subir(archivos);
    },
    async subir(elegidos) {
      // Copia: el campo de archivo se vacía apenas se llama (para poder elegir el mismo archivo otra vez)
      const { buenos, problema } = revisarSoportes(elegidos);
      if (problema) avisar(problema, { tipo: 'atencion' });
      if (!buenos.length || this.ocupado()) return;
      const form = new FormData();
      for (const a of buenos) form.append('archivos', a);
      for (const [k, v] of Object.entries(this.destino)) if (v) form.append(k, v);
      form.append('token_envio', tokenEnvio());
      this.subiendo = true;
      try {
        await api('/api/adjuntos', { method: 'POST', form });
        avisar(buenos.length === 1 ? 'Soporte guardado' : plural(buenos.length, 'soporte guardado', 'soportes guardados'),
          buenos.length === 1 ? { detalle: buenos[0].name } : {});
        await this.cargar();
        this._avisarCambio();
      } catch (e) {
        avisarError(e);
      } finally {
        this.subiendo = false;
      }
    },
    async escanear() {
      if (this.ocupado()) return;
      // En una caja o un celular el escáner no está: se dice de una vez, sin intentarlo (data-escaner-aqui de
      // _modales.html; el servidor lo rechaza con la misma frase, admin.MENSAJE_ESCANER_OTRO_EQUIPO)
      if (this.$root.dataset.escanerAqui === 'no') {
        avisar('El escáner de documentos se usa en el computador principal', {
          tipo: 'info', detalle: 'Desde este equipo, tome una foto del documento o elija el archivo.',
        });
        return;
      }
      this.escaneando = true;
      const espera = avisar('Se abrió la ventana del escáner en el computador principal', {
        tipo: 'info', detalle: 'Ponga el documento en el escáner y siga los pasos de esa ventana.', ms: 0,
      });
      try {
        await api('/api/escaner/escanear', { method: 'POST', body: { ...this.destino, token_envio: tokenEnvio() } });
        espera.cerrar();
        avisar('Documento escaneado');
        await this.cargar();
        this._avisarCambio();
      } catch (e) {
        espera.cerrar();
        avisarError(e);
      } finally {
        this.escaneando = false;
      }
    },
    /* «Traer de la carpeta de escaneos»: muestra u oculta los archivos recientes de esa carpeta */
    async abrirCarpeta() {
      if (this.verCarpeta) { this.verCarpeta = false; return; }
      this.verCarpeta = true;
      this.cargandoCarpeta = true;
      try {
        const r = await api('/api/escaner/carpeta');
        this.carpeta = (r && r.carpeta) || '';
        this.archivosCarpeta = (r && r.archivos) || [];
      } catch (e) {
        avisarError(e);
        this.verCarpeta = false;
      } finally {
        this.cargandoCarpeta = false;
      }
    },
    verDeCarpeta(a) {
      abrirVisor({ url: '/escaner/carpeta/' + encodeURIComponent(a.nombre), nombre: a.nombre });
    },
    async adjuntarDeCarpeta(nombre) {
      if (this.ocupado()) return;
      this.adjuntando = true;
      try {
        await api('/api/escaner/carpeta/adjuntar', { method: 'POST', body: { ...this.destino, nombre, token_envio: tokenEnvio() } });
        avisar('Soporte agregado', { detalle: nombre });
        this.verCarpeta = false;
        await this.cargar();
        this._avisarCambio();
      } catch (e) {
        avisarError(e);
      } finally {
        this.adjuntando = false;
      }
    },
    /* Ver uno en el visor, con ← → para pasar a los demás */
    ver(i) { abrirVisor({ lista: this.lista, indice: i }); },
    async borrar(a) {
      const si = await confirmar({
        titulo: `¿Quitar el soporte «${a.nombre}»?`,
        mensaje: 'Deja de verse en el programa. El archivo no se pierde: queda en la papelera de la carpeta de datos.',
        boton: 'Sí, quitar el soporte', peligro: true, icono: 'papelera',
      });
      if (!si) return;
      try {
        await api('/api/adjuntos/' + a.id, { method: 'DELETE' });
        avisar('Soporte quitado', { detalle: 'El archivo quedó en la papelera de la carpeta de datos.' });
        await this.cargar();
        this._avisarCambio();
      } catch (e) {
        avisarError(e);
      }
    },
  };
}

/* ---------- editor de movimiento ---------- */
const _ARTICULO_TIPO = { 'Venta': 'la', 'Entrega': 'la' };
// Campo del formulario → id del control (para llevar el foco al que tiene el error)
const _CAMPO_EDITOR = {
  fecha: 'dlg-mov-fecha', valor: 'dlg-mov-valor', cuenta_id: 'dlg-mov-cuenta', cuenta_destino_id: 'dlg-mov-destino-cuenta',
  categoria_id: 'dlg-mov-categoria', tercero: 'dlg-mov-tercero', guia: 'dlg-mov-guia', motivo: 'dlg-mov-motivo',
};

/* Del mensaje del programa al campo que lo causó (la frase es la misma de services/movimientos.py) */
function _campoDelMensaje(texto) {
  const t = String(texto || '');
  if (/fecha|caja del|mes de/i.test(t)) return 'fecha';
  if (/valor/i.test(t)) return 'valor';
  if (/destino/i.test(t) && /cuenta/i.test(t)) return 'cuenta_destino_id';
  if (/cuenta|forma de pago/i.test(t)) return 'cuenta_id';
  if (/categor/i.test(t)) return 'categoria_id';
  if (/cliente|nombre/i.test(t)) return 'tercero';
  if (/gu[ií]a/i.test(t)) return 'guia';
  return '';
}

function editorMovimiento() {
  return {
    abierto: false, id: null, m: {}, base: {}, lim: {}, listo: false, carga: estadoCarga(),
    cuentas: [], categorias: [], _catalogos: null, terceros: [], _reloj: null,
    guardando: false, anulando: false, motivo: '', error: { campo: '', texto: '' },
    historia: [], verHistoria: false, _original: '',

    /* mov: el movimiento de la pantalla (basta {id}); lo que se ve sale de GET /api/movimientos/{id} */
    async abrir(mov) {
      if (!mov || !mov.id) return;
      Object.assign(this, {
        id: mov.id, base: mov, m: {}, lim: {}, listo: false, guardando: false, anulando: false, motivo: '',
        historia: [], verHistoria: false, terceros: [], _original: '',
      });
      this._limpiarError();
      this.abierto = true;
      await this.cargar();
    },
    alCerrar() {
      clearTimeout(this._reloj);
      Object.assign(this, { anulando: false, motivo: '', terceros: [] });
      this._limpiarError();
    },
    /* Escape mientras se anula vuelve al editor (no lo cierra todo) */
    opciones() {
      return {
        cerrar: como => {
          if (como === 'escape' && this.anulando) { this.cancelarAnular(); return; }
          this.abierto = false;
        },
      };
    },
    async cargar() {
      const id = this.id;
      this.listo = false;
      const r = await this.carga.correr(async () => {
        const [mov] = await Promise.all([api('/api/movimientos/' + id, { unico: 'editor-movimiento' }), this._cargarCatalogos()]);
        return mov;
      });
      if (!r || id !== this.id || !this.abierto) return;
      this._poner(r);
      this.listo = true;
      this._cargarHistoria(id);
      this.$nextTick(() => this._enfocar());
    },
    /* Los catálogos se piden la primera vez que se abre (no en cada pantalla que carga) */
    async _cargarCatalogos() {
      if (this._catalogos) return;
      const c = await api('/api/catalogos');
      this._catalogos = c || {};
      this.cuentas = this._catalogos.cuentas || [];
      this.categorias = this._catalogos.categorias || [];
    },
    async _cargarHistoria(id) {
      try {
        const r = await api(`/api/movimientos/${id}/historia`, { unico: 'editor-historia', sesion: false });
        if (id === this.id) this.historia = (r && r.items) || [];
      } catch (e) {
        if (id === this.id) this.historia = [];      // sin historia no se muestra la sección
      }
    },
    _poner(r) {
      this.base = r;
      this.lim = r.limites || {};
      this.m = {
        fecha: r.fecha, tipo: r.tipo, valor: r.valor,
        cuenta_id: r.cuenta_id || '', cuenta_destino_id: r.cuenta_destino_id || '', categoria_id: r.categoria_id || '',
        es_credito: !!r.es_credito, guia: r.guia || '', orden: r.orden || '', comprobante: r.comprobante || '',
        tercero_nombre: r.tercero || '', destino: r.destino || '', destinatario: r.destinatario || '',
        descripcion: r.descripcion || '',
      };
      this._original = JSON.stringify(this.m);
    },
    _enfocar() {
      const panel = this.$root.querySelector('.dialogo');
      if (!panel) return;
      // El formulario aparece en el cuadro siguiente (x-show): se espera a que se vea. Si la persona ya está en un
      // campo, se queda ahí.
      enfocarAlVerse(() => {
        const activo = document.activeElement;
        if (panel.contains(activo) && activo.matches('input, select, textarea')) return activo;
        return [...panel.querySelectorAll('.formulario input, .formulario select')]
          .find(c => !c.matches(':disabled') && c.type !== 'checkbox' && c.getClientRects().length);
      });
    },

    /* ---- lo que se muestra ---- */
    titulo() {
      if (!this.listo) return 'Movimiento';
      if (this.anulando) return 'Anular movimiento';
      if (this.base.anulado) return 'Movimiento anulado';
      return this.editable() ? 'Editar movimiento' : 'Ver movimiento';
    },
    /* Bajo el título, lo que era antes de cambiarlo: «N.º 4812 · 28/05/2025 · Venta · guía 2936955101165» */
    subtitulo() {
      const b = this.base || {};
      if (!b.id) return '';
      return ['N.º ' + b.id, b.fecha ? fechaCorta(b.fecha) : '', etiquetaTipo(b), b.guia ? 'guía ' + b.guia : '']
        .filter(Boolean).join(' · ');
    },
    editable() { return this.listo && this.lim.editable !== false && !this.base.anulado; },
    fijo(campo) { return (this.lim.campos_fijos || {})[campo] || null; },
    bloqueado(campo) { return !this.editable() || !!this.fijo(campo); },
    /* Por qué no se puede cambiar (todo o una parte), sin repetir la misma frase */
    razones() {
      if (!this.listo || this.base.anulado) return [];
      const lista = [];
      if (this.lim.editable === false && this.lim.motivo) lista.push(this.lim.motivo);
      else for (const r of Object.values(this.lim.campos_fijos || {})) if (!lista.includes(r)) lista.push(r);
      if (this.lim.anulable === false && this.lim.motivo_anular && !lista.includes(this.lim.motivo_anular)
          && this.lim.editable !== false) lista.push(this.lim.motivo_anular);
      return lista;
    },
    notaAnulado() {
      if (this.lim.restaurable) return 'No cuenta en la caja, en las cuentas ni en los informes. Para cambiarlo, restáurelo primero.';
      return this.lim.motivo_restaurar || 'No cuenta en la caja, en las cuentas ni en los informes.';
    },
    textoPagado() {
      const p = this.lim.pagado_con;
      if (!p) return '';
      const cuando = this.base.cobrado_en || p.fecha;
      return `Se pagó el ${fechaCorta(cuando)} con el pago N.º ${p.id} de ${pesos(p.valor)}.`
        + (p.anulado ? ' Ese pago está anulado.' : '');
    },
    tituloCreditos() {
      const n = (this.lim.creditos || []).length;
      return n === 1 ? 'Crédito que paga' : `Créditos que paga (${numero(n)})`;
    },
    textoCredito(c) {
      return [c.guia ? 'Guía ' + c.guia : 'N.º ' + c.id, c.tercero].filter(Boolean).join(' · ');
    },
    urlCartera() { return '/cartera?cliente=' + encodeURIComponent(this.base.tercero_id || 0); },
    quienCuando(h) { return [h.usuario || 'El programa', h.cuando].filter(Boolean).join(' · '); },
    ultimoCambio() {
      const h = this.historia[this.historia.length - 1];
      return h ? 'Lo último: ' + this.quienCuando(h) : '';
    },
    origen() {
      const b = this.base, partes = [];
      if (b.creado_por_nombre) partes.push(`Lo registró ${b.creado_por_nombre}.`);
      if (b.importacion_id) partes.push('Vino de un Excel importado' + (b.ref_origen ? ` (${b.ref_origen})` : '') + '.');
      if (b.origen === 'cierre') partes.push('Se registró al cerrar la caja.');
      // «cobro» lo guardan los pagos de Cartera y los de la caja del día (cobrarPendiente): la frase vale para los dos
      if (b.origen === 'cobro') partes.push('Se registró como pago de créditos, en Cartera o en la caja del día.');
      return partes.join(' ');
    },
    etiquetaCuenta() {
      if (this.m.tipo === 'transferencia') return 'Sale de';
      return this.m.tipo === 'egreso' ? 'Pagado con' : 'Recibido en';
    },
    etiquetaTercero() {
      if (this.m.tipo === 'egreso') return 'Pagado a';
      return this.m.tipo === 'ingreso' ? 'Cliente' : 'Tercero';
    },
    terceroObligatorio() { return this.m.tipo === 'ingreso' && !!this.m.es_credito; },
    verCampo(campo) { return this.m.tipo === 'ingreso' || !!this.base[campo]; },
    /* En el gasto, las filas 2 y 3 llevan dos campos (Cuenta y Categoría; «Pagado a» y Comprobante): Categoría y
       «Pagado a» ocupan dos de las tres columnas (.doble de sistema.css) para que no quede vacía la tercera (PE-39) */
    categoriaDoble() { return this.m.tipo === 'egreso'; },
    /* «Pagado a» solo si su fila queda con dos campos: guía, orden, destino o destinatario (si el gasto los trae) van
       en esa misma fila */
    terceroDoble() {
      if (this.m.tipo !== 'egreso') return false;
      return (2 + ['guia', 'orden', 'destino', 'destinatario'].filter(c => this.verCampo(c)).length) % 3 === 2;
    },
    /* Las cuentas activas y, si el movimiento está en una que se desactivó, también esa (no se pierde al guardar) */
    opcionesCuenta(campo) {
      const lista = this.cuentas.slice();
      const id = this.base[campo];
      if (id && !lista.some(c => c.id === id)) {
        const nombre = campo === 'cuenta_id' ? this.base.cuenta : this.base.cuenta_destino;
        lista.push({ id, nombre: (nombre || 'Cuenta N.º ' + id) + ' (desactivada)' });
      }
      return lista;
    },
    /* Las categorías del tipo (un ingreso no queda en una de gastos: SER-13), con la actual aunque esté desactivada */
    opcionesCategoria() {
      const lista = this.categorias.filter(c => c.tipo === this.m.tipo);
      const id = this.base.categoria_id;
      if (id && this.base.tipo === this.m.tipo && !lista.some(c => c.id === id)) {
        lista.push({ id, nombre: (this.base.categoria || 'Categoría N.º ' + id) + ' (desactivada)' });
      }
      return lista;
    },
    /* FRO-08: al cambiar el tipo se quita lo que ya no aplica (crédito, cuenta de destino, categoría del otro tipo) */
    cambiarTipo(tipo) {
      const m = this.m;
      if (!tipo || tipo === m.tipo) return;
      m.tipo = tipo;
      if (tipo !== 'ingreso') m.es_credito = false;
      if (tipo !== 'transferencia') m.cuenta_destino_id = '';
      if (tipo === 'transferencia') m.categoria_id = '';
      else if (m.categoria_id && !this.opcionesCategoria().some(c => c.id === Number(m.categoria_id))) m.categoria_id = '';
      this._limpiarError();
    },
    buscarTerceros() {
      clearTimeout(this._reloj);
      const q = String(this.m.tercero_nombre || '').trim();
      if (q.length < 2) { this.terceros = []; return; }
      this._reloj = setTimeout(async () => {
        try {
          const r = await api('/api/terceros/buscar?q=' + encodeURIComponent(q), { unico: 'editor-terceros', sesion: false });
          this.terceros = (Array.isArray(r) ? r : []).slice(0, 12);
        } catch (e) { /* sin sugerencias: se escribe el nombre completo */ }
      }, 250);
    },
    hayCambios() {
      if (!this.abierto || !this.listo || this.guardando) return false;
      return JSON.stringify(this.m) !== this._original || (this.anulando && !!this.motivo.trim());
    },
    alCambiarSoportes(d) {
      if (d && this.id && Number(d.movimiento_id) === Number(this.id)) this.base.n_adjuntos = d.total;
    },
    verSoportes() {
      abrirSoportes({ movimiento_id: this.id, titulo: 'Soportes del movimiento N.º ' + this.id });
    },
    /* «Ver el pago» de un crédito cobrado, o uno de los créditos de un pago: el editor pasa a ese movimiento */
    async _irA(id) {
      if (this.hayCambios()) {
        const si = await confirmar({
          titulo: '¿Descartar los cambios?', mensaje: 'Lo que cambió en este movimiento no se ha guardado.',
          boton: 'Descartar', cancelar: 'Seguir editando', peligro: true,
        });
        if (!si) return;
      }
      await this.abrir({ id });
    },
    verPago() { if (this.lim.pagado_con) this._irA(this.lim.pagado_con.id); },
    verCredito(c) { this._irA(c.id); },

    /* ---- errores ---- */
    _limpiarError() { this.error = { campo: '', texto: '' }; },
    errorEn(campo) { return this.error.campo === campo ? 'true' : false; },
    _mostrarError(campo, texto) {
      this.error = { campo, texto };
      const id = _CAMPO_EDITOR[campo];
      if (id) enfocarAlVerse(id);
    },
    _errorDelServidor(e, campo = null) {
      if (!e || e.viejo) return;
      if (e.sesion || e.sinConexion || e.status >= 500) { avisarError(e); return; }
      // 423: el mes o la caja de ese día están cerrados; lo decide la fecha (como en «Nuevo movimiento»)
      if (e.status === 423) campo = 'fecha';
      this._mostrarError(campo === null ? _campoDelMensaje(e.message) : campo, e.message || Mensajes.inesperado);
    },
    /* Lo mismo que revisa el programa (services/movimientos.py), antes de enviar */
    _revisar() {
      const m = this.m;
      const fecha = revisarFecha(m.fecha);
      if (fecha) return ['fecha', fecha];
      if (!(aEntero(m.valor) > 0)) return ['valor', 'Escriba un valor mayor que cero.'];
      if (m.tipo === 'transferencia') {
        if (!m.cuenta_id) return ['cuenta_id', 'Elija la cuenta de donde sale el dinero.'];
        if (!m.cuenta_destino_id) return ['cuenta_destino_id', 'Elija la cuenta a la que entra el dinero.'];
        if (Number(m.cuenta_id) === Number(m.cuenta_destino_id)) {
          return ['cuenta_destino_id', 'La cuenta de donde sale y la cuenta a la que entra deben ser diferentes.'];
        }
      } else if (!(m.tipo === 'ingreso' && m.es_credito) && !m.cuenta_id) {
        return ['cuenta_id', m.tipo === 'egreso' ? 'Elija con qué se pagó.' : 'Elija en qué cuenta se recibió.'];
      }
      if (this.terceroObligatorio() && !String(m.tercero_nombre || '').trim()) {
        return ['tercero', 'Para una venta a crédito escriba el nombre del cliente.'];
      }
      return null;
    },
    _datos(permitir) {
      const m = this.m, b = this.base;
      const nombre = String(m.tercero_nombre || '').trim();
      const credito = m.tipo === 'ingreso' && !!m.es_credito;
      return {
        fecha: m.fecha, tipo: m.tipo, valor: aEntero(m.valor),
        cuenta_id: credito ? null : (Number(m.cuenta_id) || null),
        cuenta_destino_id: m.tipo === 'transferencia' ? (Number(m.cuenta_destino_id) || null) : null,
        categoria_id: m.tipo === 'transferencia' ? null : (Number(m.categoria_id) || null),
        es_credito: credito, guia: m.guia, orden: m.orden, comprobante: m.comprobante,
        tercero_id: nombre && b.tercero && nombre === b.tercero ? b.tercero_id : null,
        tercero_nombre: nombre || null,
        destino: m.destino, destinatario: m.destinatario, descripcion: m.descripcion,
        permitir_duplicado: !!permitir,
      };
    },
    _avisarGuardado(r) {
      window.dispatchEvent(new CustomEvent('movimiento-guardado', { detail: r }));
    },

    /* ---- guardar ---- */
    async guardar(permitir = false) {
      if (this.guardando || !this.editable() || this.anulando) return;
      if (!this.hayCambios() && !permitir) { this.abierto = false; return; }
      const problema = this._revisar();
      if (problema) { this._mostrarError(...problema); return; }
      this._limpiarError();
      this.guardando = true;
      let r;
      try {
        r = await api('/api/movimientos/' + this.id, { method: 'PUT', body: this._datos(permitir) });
      } catch (e) {
        this.guardando = false;
        const repetida = guiaRepetida(e);
        if (repetida) {
          if (await confirmarGuiaRepetida(repetida)) return this.guardar(true);
          this._mostrarError('guia', e.message);
          return;
        }
        this._errorDelServidor(e);
        return;
      }
      this.guardando = false;
      this.abierto = false;
      avisar('Cambios guardados', { detalle: [etiquetaTipo(r), fechaCorta(r.fecha), pesos(r.valor)].join(' · ') });
      this._avisarGuardado(r);
    },

    /* ---- anular (el motivo se escribe aquí mismo; los botones quedan en el pie) ---- */
    _objeto() {
      const b = this.base;
      if (b.guia && b.tipo === 'ingreso') return `la guía ${b.guia}`;
      const tipo = etiquetaTipo(b) || 'Movimiento';
      return `${_ARTICULO_TIPO[tipo] || 'el'} ${tipo.toLowerCase()} de ${pesos(b.valor)}`;
    },
    preguntaAnular() { return `¿Anular ${this._objeto()}?`; },
    /* El pago de créditos se reconoce por los créditos que paga (lim.creditos), venga de Cartera, de «Depurar la
       cartera» o de la importación: al anularlo, sus créditos vuelven a quedar pendientes y ya no se restaura (PE-31) */
    consecuenciaAnular() {
      const n = (this.lim.creditos || []).length;
      if (n) {
        const vuelven = n === 1 ? 'El crédito que paga vuelve a quedar pendiente'
          : `Los ${n} créditos que paga vuelven a quedar pendientes`;
        return `${vuelven} en Cartera. Un pago anulado no se restaura: si hace falta, se registra de nuevo desde Cartera.`;
      }
      return 'Deja de contar en la caja, en las cuentas y en los informes. Queda registrado quién lo anuló y por qué, '
        + 'y se puede restaurar.';
    },
    botonAnular() {
      const b = this.base;
      if (b.guia && b.tipo === 'ingreso') return 'Sí, anular la guía';
      const tipo = etiquetaTipo(b) || 'Movimiento';
      return `Sí, anular ${_ARTICULO_TIPO[tipo] || 'el'} ${tipo.toLowerCase()}`;
    },
    pedirAnular() {
      if (!this.lim.anulable || this.guardando) return;
      this.anulando = true;
      this.motivo = '';
      this._limpiarError();
      enfocarAlVerse('dlg-mov-motivo');
    },
    cancelarAnular() {
      this.anulando = false;
      this.motivo = '';
      this._limpiarError();
      enfocarAlVerse(() => this.$refs.anular);
    },
    async anular() {
      if (this.guardando || !this.anulando) return;
      const n = (this.lim.creditos || []).length;
      this.guardando = true;
      this._limpiarError();
      let r;
      try {
        r = await api(`/api/movimientos/${this.id}/anular`, { method: 'POST', body: { motivo: this.motivo.trim() || null } });
      } catch (e) {
        this.guardando = false;
        this._errorDelServidor(e, 'motivo');
        return;
      }
      // Sin «Deshacer» lo que no se restaura: el pago que soltó sus créditos y la entrega del cierre
      const restaurable = !n && !r.creditos_soltados && r.origen !== 'cobro' && r.origen !== 'cierre';
      const soltados = n === 1 ? ' El crédito que pagaba volvió a quedar pendiente.'
        : n > 1 ? ` Los ${n} créditos que pagaba volvieron a quedar pendientes.` : '';
      Object.assign(this, { guardando: false, anulando: false, motivo: '', abierto: false });
      avisar('Movimiento anulado', {
        tipo: 'atencion', detalle: 'Ya no cuenta en la caja ni en los informes.' + soltados,
        accion: restaurable ? { texto: 'Deshacer', fn: () => restaurarMovimiento(r.id) } : null,
      });
      this._avisarGuardado(r);
    },
    async restaurar(permitir = false) {
      if (this.guardando || !this.lim.restaurable) return;
      this.guardando = true;
      this._limpiarError();
      let r;
      try {
        r = await api(`/api/movimientos/${this.id}/restaurar`, { method: 'POST', body: { permitir_duplicado: !!permitir } });
      } catch (e) {
        this.guardando = false;
        const repetida = guiaRepetida(e);
        if (repetida) {
          const si = await confirmarGuiaRepetida(repetida, 'Sí, restaurar de todas formas',
            'Mientras este estaba anulado se registró otra venta con esa guía. Si lo restaura, quedan las dos.');
          if (si) return this.restaurar(true);
          return;
        }
        this._errorDelServidor(e, '');
        return;
      }
      this.guardando = false;
      this.abierto = false;
      avisar('Movimiento restaurado', { detalle: 'Vuelve a contar en la caja y en los informes.' });
      this._avisarGuardado(r);
    },
  };
}

/** «Deshacer» de una anulación (el aviso que queda al anular): lo restaura y avisa a la pantalla. */
async function restaurarMovimiento(id, permitir = false) {
  try {
    const r = await api(`/api/movimientos/${id}/restaurar`, { method: 'POST', body: { permitir_duplicado: !!permitir } });
    avisar('Se deshizo la anulación', { detalle: 'El movimiento vuelve a contar en la caja y en los informes.' });
    window.dispatchEvent(new CustomEvent('movimiento-guardado', { detail: r }));
  } catch (e) {
    const repetida = guiaRepetida(e);
    if (repetida) {
      if (await confirmarGuiaRepetida(repetida, 'Sí, restaurar de todas formas')) return restaurarMovimiento(id, true);
      return;
    }
    avisarError(e);
  }
}
