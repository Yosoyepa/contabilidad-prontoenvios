/* =====================================================================================================================
   Importar Excel (solo administración): libros de caja diaria, libros de ingresos y egresos del mes y reportes de
   Certipostal. Plantilla: templates/importar.html. Estilos: css/paginas/importar.css.

   Tres pasos y, aparte, lo ya importado:
     1 Elegir los archivos  sueltos (clic o arrastrar a cualquier parte de la ventana) o una carpeta con el cuadro de
                            Windows. Cada archivo se reconoce al agregarlo: tipo, si ya se importó y cuándo se guardó.
                            «Importar N archivos» los trae todos, en el orden que conviene, en un diálogo con su avance
                            y «Detener».
     2 Revisar              un archivo a la vez: cifras, avisos, días (fecha que se corrige con un clic, casilla para
                            traerlo o no), ventas descartadas y las opciones poco usadas (días que cambiaron, cuentas,
                            mes del libro).
     3 Resultado            lo que se importó y lo que sigue (movimientos, saldos iniciales, depurar la cartera).
     Importaciones hechas   historial con «Ver movimientos», avisos y «Deshacer» (con lo que se quita).

   Contratos (app/web/importar.py y app/importers/runner.py):
     POST /api/importar/subir (archivo)            ficha {token, nombre, plantilla, ya_importado, importacion_previa,
                                                    libro_modificado, error}
     POST /api/importar/desde-ruta {ruta}          la misma ficha, de un archivo de este computador
     POST /api/importar/carpeta {ruta, subcarpetas} fichas de la carpeta, ya en el orden en que conviene importarlas
     GET  /api/importar/carpetas-sugeridas         [ruta]
     POST /api/importar/vista-previa {token, opciones} · POST /api/importar/confirmar {token, opciones}
     GET  /api/importaciones?limite= · GET /api/importaciones/{id} · POST /api/importaciones/{id}/deshacer
   ===================================================================================================================== */
'use strict';

const IMP_TIPOS = {
  caja_diaria: 'Control de caja diaria',
  mensual: 'Ingresos y egresos del mes',
  reporte_plataforma: 'Reporte de Certipostal',
};
const IMP_PARTES = {
  caja_diaria: 'Hoja del día', mensual_dia: 'Hoja del día', mensual_bancos: 'Control bancos',
  mensual_cartera: 'Cuentas por cobrar', mensual_resumen: 'Resumen del mes',
};
const IMP_CUENTAS = [
  ['efectivo', 'Efectivo'], ['nequi1', 'Nequi 1'], ['nequi2', 'Nequi 2'],
  ['nequi_gastos', 'Gastos pagados por Nequi'], ['bancos', 'Bancos'],
];
const IMP_OMITIDOS = {
  duplicados: ['ya estaba', 'ya estaban'],
  cambiados: ['cambió en el libro y no se tocó', 'cambiaron en el libro y no se tocaron'],
  protegidos: ['cambió pero tiene trabajo hecho en el programa', 'cambiaron pero tienen trabajo hecho en el programa'],
  version_vieja: ['es de una versión anterior del libro', 'son de una versión anterior del libro'],
  revisar: ['quedó para revisar', 'quedaron para revisar'],
  sin_fecha: ['no tiene fecha', 'no tienen fecha'],
  excluidos: ['lo desmarcó', 'los desmarcó'],
  mes_cerrado: ['es de un mes cerrado', 'son de un mes cerrado'],
  cartera_cerrada: ['cambiaría la cartera de un mes cerrado', 'cambiarían la cartera de un mes cerrado'],
};
const IMP_LIBROS = ['caja_diaria', 'mensual'];
const IMP_ESPERA = 700;          // ms tras el último cambio antes de pedir otra vez la vista previa
const IMP_A_LA_VEZ = 2;          // archivos que se leen a la vez al agregarlos
const IMP_CLAVE_CARPETA = 'importar.carpeta';

/* 'AAAA-MM-DDTHH:MM' con la hora de este computador (como las fichas del programa; nunca la hora UTC). */
function impMarcaLocal(ms) {
  const d = new Date(ms);
  const dos = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())}T${dos(d.getHours())}:${dos(d.getMinutes())}`;
}

/* «340 KB», «1,2 MB». */
function impTamano(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024 * 1024) return `${numero(Math.max(1, Math.round(n / 1024)))} KB`;
  return `${(n / 1024 / 1024).toFixed(1).replace('.', ',')} MB`;
}

/* El orden en que conviene importar (el mismo de /api/importar/carpeta): libros del más nuevo al más viejo (la versión
   más nueva de cada día entra primero y las copias viejas quedan como repetidas), reportes del más viejo al más nuevo
   (el dato más reciente de cada guía queda de último) y al final lo que no se reconoce o no se puede leer. */
function impOrdenar(lista) {
  const grupo = x => IMP_LIBROS.includes(x.plantilla) ? 0 : x.plantilla === 'reporte_plataforma' ? 1 : 2;
  const fecha = x => String(x.fecha || x.modificado || '').slice(0, 16);
  const nombre = x => String(x.nombre || '').toLowerCase();
  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
  return [...lista].sort((a, b) => {
    const g = grupo(a) - grupo(b);
    if (g) return g;
    if (grupo(a) === 0) return cmp(fecha(b), fecha(a)) || cmp(nombre(b), nombre(a));
    if (grupo(a) === 1) return cmp(fecha(a), fecha(b)) || cmp(nombre(a), nombre(b));
    return cmp(nombre(a), nombre(b));
  });
}

/* Corre fn(x) para cada elemento, con `n` a la vez. */
async function impEnParalelo(lista, n, fn) {
  let i = 0;
  const trabajador = async () => {
    while (i < lista.length) await fn(lista[i++]);
  };
  await Promise.all(Array.from({ length: Math.min(n, lista.length) }, trabajador));
}

function impNombreCarpeta(ruta) {
  const partes = String(ruta || '').replace(/[\\/]+$/, '').split(/[\\/]/);
  return partes[partes.length - 1] || String(ruta || '');
}

/* Las carpetas de Windows con el nombre que muestra el Explorador: «Descargas» y no «Downloads». Solo las de la
   carpeta de la persona (C:\Users\<persona>\Downloads); una subcarpeta que se llame así conserva su nombre. */
const IMP_CARPETAS_WINDOWS = { downloads: 'Descargas', documents: 'Documentos', desktop: 'Escritorio' };
function impNombreAmigable(ruta) {
  const r = String(ruta || '').replace(/[\\/]+$/, '');
  const m = /^[a-z]:[\\/]users[\\/][^\\/]+[\\/](onedrive[\\/])?([^\\/]+)$/i.exec(r);
  const nombre = impNombreCarpeta(r);
  if (!m) return nombre;
  const propio = IMP_CARPETAS_WINDOWS[m[2].toLowerCase()] || nombre;
  return m[1] ? `${propio} de OneDrive` : propio;
}

function impRango(desde, hasta) {
  if (!desde) return '';
  if (!hasta || hasta === desde) return `El ${fechaCorta(desde)}`;
  return `Del ${fechaCorta(desde)} al ${fechaCorta(hasta)}`;
}

/* Para las notas de las tablas: «del 03/06 al 28/06/2025» (el año una vez, si es el mismo). */
function impRangoCorto(desde, hasta) {
  if (!desde || !hasta || hasta === desde || String(desde).slice(0, 4) !== String(hasta).slice(0, 4)) {
    return impRango(desde, hasta).toLowerCase();
  }
  return `del ${fechaCorta(desde).slice(0, 5)} al ${fechaCorta(hasta)}`;
}

document.addEventListener('alpine:init', () => {
  Alpine.data('importar', () => ({
    paso: 1,                          // 1 elegir · 2 revisar · 3 resultado · 'hechas'
    cuentas: [],

    /* ---- 1. la lista de archivos ---- */
    lote: [], _sec: 0,
    sugeridas: [], ultimaCarpeta: '', subcarpetas: true,
    carpeta: estadoCarga(), carpetaLeyendo: '',
    arrastre: 0, verTipos: false,

    /* ---- 2. revisar un archivo ---- */
    item: null, pv: null, op: null, vista: estadoCarga(), pendiente: false, _reloj: null, _filtroPuesto: false,
    filtro: 'todas', abiertos: {}, verOpciones: false, verAvisos: false, originales: {},
    editor: { clave: null, valor: null },
    importando: false, errorImportar: '',

    /* ---- 3. resultado ---- */
    resultado: null, verAvisosResultado: false,

    /* ---- diálogo para importar la lista ---- */
    corrida: { abierto: false, estado: 'listo', items: [], actual: 0, hechos: 0, detener: false, motivo: '' },

    /* ---- importaciones hechas ---- */
    hist: estadoCarga(), historial: [], filtroHist: 'todas',
    det: { abierto: false, modo: 'deshacer', h: null, d: null, carga: estadoCarga(), enviando: false },

    init() {
      this.ultimaCarpeta = localStorage.getItem(IMP_CLAVE_CARPETA) || '';
      if (new URLSearchParams(location.search).get('ver') === 'hechas') this.paso = 'hechas';
      this.cargarHistorial();
      api('/api/importar/carpetas-sugeridas').then(r => { this.sugeridas = Array.isArray(r) ? r : []; }).catch(() => {});
      api('/api/catalogos').then(r => { this.cuentas = (r && r.cuentas) || []; }).catch(avisarError);
      alRecuperarFoco(() => { if (!this.ocupado()) this.cargarHistorial(); }, 120);
      // Cerrar la ventana a mitad de una importación: el navegador pregunta (lo importado hasta ahí queda guardado)
      window.addEventListener('beforeunload', e => {
        if (!this.ocupado()) return;
        e.preventDefault();
        e.returnValue = '';
      });
    },

    ocupado() { return this.importando || this.corrida.estado === 'corriendo'; },

    /* ================================================================================== pasos */
    pasos() {
      const n = this.lote.length;
      const r = this.resultado;
      return [
        { n: 1, titulo: 'Elegir los archivos', puede: true, hecho: n > 0 && this.paso !== 1,
          nota: n ? `${plural(n, 'archivo', 'archivos')}${this.marcados().length ? ' · ' + numero(this.marcados().length) + ' por importar' : ''}`
            : 'Libros de Excel y reportes' },
        // el nombre puede partirse antes de «.», «_» o «-» (report_0846…|.csv) y no en cualquier letra
        { n: 2, titulo: 'Revisar', puede: !!this.item && !this.corrida.abierto, hecho: !!r && r.tipo === 'uno' && this.paso === 3,
          nota: this.item ? String(this.item.nombre).replace(/([._-])/g, '​$1') : 'Un archivo a la vez, si quiere' },
        { n: 3, titulo: 'Resultado', puede: !!r, hecho: false,
          nota: !r ? 'Lo que se importó' : r.tipo === 'uno' ? this.textoResumen(r.r)
            : `${plural(r.items.filter(x => x.estado === 'importado').length, 'archivo importado', 'archivos importados')}` },
      ];
    },

    irAlPaso(n) {
      if (n === 2 && !this.item) return;
      if (n === 3 && !this.resultado) return;
      if (this.editor.clave) this.editor = { clave: null, valor: null };
      this.paso = n;
      if (n === 2 && !this.pv && !this.vista.cargando) this.vistaPrevia();
      if (n === 'hechas' && !this.hist.cargando) this.cargarHistorial();
      this.$nextTick(() => { const t = document.getElementById('imp-titulo'); if (t) t.focus({ preventScroll: true }); });
    },

    /* ================================================================================== 1. elegir los archivos */
    _nuevo(datos) {
      return {
        id: ++this._sec, nombre: '', ruta: null, archivo: null, firma: '', carpeta: '', tamano: 0, modificado: '',
        fecha: '', plantilla: null, ya_importado: false, importacion_previa: null, libro_modificado: null, error: null,
        token: null, estado: 'leyendo', marcado: false, resultado: null, mensaje: '', sin_nada: false, comprobando: false, ...datos,
      };
    },

    _ficha(x, f) {
      if (f.token) x.token = f.token;
      x.plantilla = f.plantilla || null;
      x.ya_importado = !!f.ya_importado;
      x.importacion_previa = f.importacion_previa || null;
      x.libro_modificado = f.libro_modificado || null;
      x.error = f.error || null;
      x.fecha = f.fecha || x.libro_modificado || x.modificado;
      x.estado = x.error ? 'error' : x.plantilla ? 'listo' : 'no_reconocido';
      x.marcado = x.estado === 'listo' && !x.ya_importado;
    },

    async _leer(x) {
      let r;
      if (x.archivo) {
        const form = new FormData();
        form.append('archivo', x.archivo, x.nombre);
        r = await api('/api/importar/subir', { method: 'POST', form });
      } else {
        r = await api('/api/importar/desde-ruta', { method: 'POST', body: { ruta: x.ruta } });
      }
      return r;
    },

    async _reconocer(x) {
      try {
        this._ficha(x, await this._leer(x));
      } catch (e) {
        x.estado = 'error';
        x.error = e.message;
        x.marcado = false;
        if (e.sesion) avisarError(e);
      }
    },

    /* El archivo guardado en el programa (token) para la vista previa y la importación; si se perdió, otra vez. */
    async _asegurarToken(x, otraVez = false) {
      if (x.token && !otraVez) return x.token;
      x.token = null;
      const f = await this._leer(x);
      x.token = f.token;
      x.ya_importado = !!f.ya_importado;
      x.importacion_previa = f.importacion_previa || null;
      return x.token;
    },

    /* Pide algo con la copia guardada del archivo. Si la copia ya no está (404: el programa la limpió), la vuelve a
       tomar del archivo una vez y repite. */
    async _conArchivo(x, fn) {
      await this._asegurarToken(x);
      try {
        return await fn(x.token);
      } catch (e) {
        if (e.status === 404 && (x.archivo || x.ruta)) {
          await this._asegurarToken(x, true);
          return fn(x.token);
        }
        throw e;
      }
    },

    async agregarArchivos(lista) {
      const archivos = [...(lista || [])];
      if (!archivos.length) return;
      const primero = !this.lote.length;
      const nuevos = [], repetidos = [];
      for (const f of archivos) {
        const firma = `${f.name}|${f.size}|${f.lastModified}`;
        if (this.lote.some(x => x.firma === firma) || nuevos.some(x => x.firma === firma)) { repetidos.push(f.name); continue; }
        nuevos.push(this._nuevo({ nombre: f.name, archivo: f, firma, tamano: f.size, modificado: impMarcaLocal(f.lastModified),
                                  fecha: impMarcaLocal(f.lastModified) }));
      }
      if (repetidos.length) {
        avisar(repetidos.length === 1 ? 'Ese archivo ya está en la lista' : `${plural(repetidos.length, 'archivo ya estaba', 'archivos ya estaban')} en la lista`,
               { tipo: 'info', detalle: repetidos.slice(0, 3).join(' · ') + (repetidos.length > 3 ? ' …' : '') });
      }
      if (!nuevos.length) return;
      this.lote.push(...nuevos);
      const agregados = nuevos.map(n => this.lote.find(x => x.id === n.id));
      if (this.paso !== 1) {
        avisar(`${plural(agregados.length, 'archivo agregado', 'archivos agregados')} a la lista`,
               { tipo: 'info', accion: { texto: 'Ver la lista', fn: () => this.irAlPaso(1) } });
      }
      await impEnParalelo(agregados, IMP_A_LA_VEZ, x => this._reconocer(x));
      this.lote = impOrdenar(this.lote);
      // Un solo libro nuevo en una lista vacía: se revisa de una vez (es lo que se iba a hacer)
      const x = agregados[0];
      if (primero && agregados.length === 1 && this.paso === 1 && x.estado === 'listo' && !x.ya_importado && !this.ocupado()) {
        this.revisar(x);
      }
    },

    elegirArchivos() {
      if (this.$refs.archivos) this.$refs.archivos.click();
    },

    async buscarCarpeta() {
      const ruta = await elegirCarpeta('Elija la carpeta con los libros de Excel', this.ultimaCarpeta || this.sugeridas[0] || '');
      if (ruta) await this.listarCarpeta(ruta);
    },

    async listarCarpeta(ruta) {
      if (!ruta || this.carpeta.cargando || this.ocupado()) return;
      this.carpetaLeyendo = ruta;
      const r = await this.carpeta.correr(() => api('/api/importar/carpeta', { method: 'POST', body: { ruta, subcarpetas: this.subcarpetas } }));
      this.carpetaLeyendo = '';
      if (!r) {
        if (this.carpeta.error) avisar('No se pudo leer la carpeta', { tipo: 'error', detalle: this.carpeta.error });
        return;
      }
      this.ultimaCarpeta = ruta;
      localStorage.setItem(IMP_CLAVE_CARPETA, ruta);
      const base = ruta.replace(/[\\/]+$/, '').toLowerCase();
      const ya = new Set(this.lote.filter(x => x.ruta).map(x => x.ruta.toLowerCase()));
      const nuevos = [];
      for (const f of r) {
        if (ya.has(String(f.ruta).toLowerCase())) continue;
        const carpeta = String(f.carpeta || '');
        const x = this._nuevo({ nombre: f.nombre, ruta: f.ruta, tamano: f.tamano, modificado: f.modificado,
                                carpeta: carpeta.toLowerCase().startsWith(base) ? carpeta.slice(base.length).replace(/^[\\/]+/, '') : '' });
        this._ficha(x, f);
        nuevos.push(x);
      }
      this.lote = impOrdenar([...this.lote, ...nuevos]);
      const nombre = impNombreCarpeta(ruta);
      if (!r.length) {
        avisar(`No hay libros de Excel ni reportes en «${nombre}»`, { tipo: 'atencion', detalle: this.subcarpetas ? 'Tampoco en sus subcarpetas.' : 'Pruebe con sus subcarpetas.' });
        return;
      }
      const por = nuevos.filter(x => x.marcado).length;
      const ya_ = nuevos.filter(x => x.ya_importado).length;
      const no = nuevos.filter(x => x.estado === 'error' || x.estado === 'no_reconocido').length;
      const partes = [por ? `${numero(por)} por importar` : '', ya_ ? `${plural(ya_, 'ya importado', 'ya importados')}` : '',
                      no ? `${numero(no)} no se ${no === 1 ? 'puede' : 'pueden'} importar` : ''].filter(Boolean);
      avisar(nuevos.length ? `${plural(nuevos.length, 'archivo', 'archivos')} de «${nombre}»` : `Los archivos de «${nombre}» ya estaban en la lista`,
             { tipo: 'info', detalle: partes.join(' · ') });
    },

    quitar(x) {
      if (x.estado === 'importando' || x.estado === 'en_espera') return;
      this.lote = this.lote.filter(y => y.id !== x.id);
      if (this.item && this.item.id === x.id) {
        this.item = null;
        this.pv = null;
        if (this.paso === 2) this.irAlPaso(1);
      }
    },

    vaciarLista() {
      if (this.ocupado() || !this.lote.length) return;
      const antes = this.lote;
      const item = this.item;
      this.lote = [];
      this.item = null;
      this.pv = null;
      avisar(`Se quitaron ${plural(antes.length, 'archivo', 'archivos')} de la lista`, {
        tipo: 'info', detalle: 'Los archivos siguen en su carpeta.',
        accion: { texto: 'Deshacer', fn: () => { this.lote = impOrdenar([...antes, ...this.lote]); if (!this.item) this.item = item; } },
      });
    },

    importable(x) { return ['listo', 'fallo'].includes(x.estado) && !!x.plantilla && !x.error; },
    marcados() { return this.lote.filter(x => x.marcado && this.importable(x)); },
    importables() { return this.lote.filter(x => this.importable(x)); },
    todosMarcados() { const l = this.importables(); return l.length > 0 && l.every(x => x.marcado); },
    algunoMarcado() { return this.importables().some(x => x.marcado); },
    marcarTodos() {
      const todos = this.todosMarcados();
      this.importables().forEach(x => { x.marcado = !todos; });
    },

    tipoArchivo(x) {
      if (x.plantilla) return IMP_TIPOS[x.plantilla];
      const ext = (String(x.nombre).match(/\.([a-z0-9]+)$/i) || [])[1];
      return ext ? `Archivo .${ext.toLowerCase()}` : 'Archivo';
    },

    notaArchivo(x) {
      return [this.tipoArchivo(x), x.tamano ? impTamano(x.tamano) : '', x.carpeta ? `en ${x.carpeta}` : ''].filter(Boolean).join(' · ');
    },

    estadoArchivo(x) {
      switch (x.estado) {
        case 'leyendo': return { texto: 'Leyendo…', tipo: 'activo', nota: '' };
        // el mensaje del servidor empieza a veces con «nombre del archivo»: en la fila ya está el nombre
        case 'error': return { texto: 'No se puede leer', tipo: 'error', nota: String(x.error || '').replace(/^«[^»]*»:\s*/, '') };
        case 'no_reconocido': return { texto: 'No se reconoce', tipo: 'alerta', nota: 'No es un libro de caja diaria, un libro del mes ni un reporte de Certipostal.' };
        case 'en_espera': return { texto: 'En espera', tipo: '', nota: '' };
        case 'importando': return { texto: 'Importando…', tipo: 'activo', nota: '' };
        case 'importado': return { texto: 'Importado', tipo: 'bien', nota: this.textoResumen(x.resultado) };
        case 'fallo': return { texto: 'No se importó', tipo: 'error', nota: x.mensaje || '' };
        default:
          if (this.item && this.item.id === x.id && this.paso === 2) return { texto: 'En revisión', tipo: 'activo', nota: '' };
          if (x.ya_importado) return { texto: 'Ya importado', tipo: 'bien', nota: this.notaPrevia(x) };
          if (x.comprobando) return { texto: 'Comprobando…', tipo: 'activo', nota: 'Si trae algo nuevo' };
          if (x.sin_nada) return { texto: 'Sin nada nuevo', tipo: 'bien', nota: 'Todo ya está en el programa' };
          return { texto: 'Por importar', tipo: '', nota: '' };
      }
    },

    notaPrevia(x) {
      const h = this.historial.find(i => i.id === x.importacion_previa);
      return h ? `El ${marcaTiempo(h.creado_en)}` : 'Este mismo archivo';
    },

    claseEstado(tipo) { return tipo ? 'estado-' + tipo : ''; },

    resumenLista() {
      const l = this.lote;
      if (!l.length) return '';
      const leyendo = l.filter(x => x.estado === 'leyendo').length;
      if (leyendo) return `Leyendo ${plural(leyendo, 'archivo', 'archivos')}…`;
      const por = this.marcados().length;
      const imp = l.filter(x => x.estado === 'importado').length;
      return [por ? `${plural(por, 'archivo marcado', 'archivos marcados')} para importar` : 'Ningún archivo marcado',
              imp ? `${plural(imp, 'importado', 'importados')}` : ''].filter(Boolean).join(' · ');
    },
    leyendo() { return this.lote.some(x => x.estado === 'leyendo'); },
    textoImportarLista() {
      const n = this.marcados().length;
      return n ? `Importar ${plural(n, 'archivo', 'archivos')}` : 'Importar';
    },
    revisarPrimero() {
      const x = this.marcados()[0];
      if (x) this.revisar(x);
    },

    /* Atajos a carpetas: la última que se usó y las de siempre de Windows (Descargas, Documentos, Escritorio). */
    carpetasRapidas() {
      const l = [];
      const poner = (ruta, texto) => {
        if (ruta && !l.some(x => x.ruta.toLowerCase() === ruta.toLowerCase())) l.push({ ruta, texto });
      };
      if (this.ultimaCarpeta) poner(this.ultimaCarpeta, `Última: ${impNombreAmigable(this.ultimaCarpeta)}`);
      this.sugeridas.slice(0, 3).forEach(s => poner(s, impNombreAmigable(s)));
      return l;
    },
    nombreCarpeta(ruta) { return impNombreAmigable(ruta); },

    /* ---- arrastrar archivos a la ventana ---- */
    _conArchivos(e) {
      const t = e.dataTransfer && e.dataTransfer.types;
      return !!t && [...t].includes('Files');
    },
    alEntrarArrastre(e) { if (this._conArchivos(e)) this.arrastre++; },
    alArrastrar(e) {
      if (!this._conArchivos(e)) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = Dialogos.abierto() || this.ocupado() ? 'none' : 'copy';
    },
    alSalirArrastre(e) { if (this._conArchivos(e)) this.arrastre = Math.max(0, this.arrastre - 1); },
    arrastrando() { return this.arrastre > 0 && !Dialogos.abierto(); },
    alSoltar(e) {
      if (!this._conArchivos(e)) return;
      e.preventDefault();
      this.arrastre = 0;
      if (Dialogos.abierto() || this.ocupado()) return;
      const archivos = [];
      let carpetas = 0;
      const items = e.dataTransfer.items ? [...e.dataTransfer.items] : [];
      if (items.length) {
        for (const it of items) {
          if (it.kind !== 'file') continue;
          const entrada = typeof it.webkitGetAsEntry === 'function' ? it.webkitGetAsEntry() : null;
          if (entrada && entrada.isDirectory) { carpetas++; continue; }
          const f = it.getAsFile();
          if (f) archivos.push(f);
        }
      } else {
        archivos.push(...e.dataTransfer.files);
      }
      if (carpetas) {
        avisar('Para traer una carpeta completa, use «Elegir carpeta…»', { tipo: 'atencion',
          detalle: 'Al soltar solo se agregan archivos.', accion: { texto: 'Elegir carpeta…', fn: () => this.buscarCarpeta() } });
      }
      this.agregarArchivos(archivos);
    },

    /* ================================================================================== 2. revisar un archivo */
    _opcionesNuevas(x) {
      return { modo_duplicados: 'omitir', cuentas: {}, fechas: {}, excluir: [], incluir: [], incluir_filas: [], nombre_archivo: x.nombre };
    },

    revisar(x) {
      if (!x || this.ocupado() || !(this.importable(x) || x.estado === 'importado')) return;
      if (!this.item || this.item.id !== x.id || !this.op) {
        clearTimeout(this._reloj);
        this.item = x;
        this.pv = null;
        this.op = this._opcionesNuevas(x);
        this.filtro = 'todas';
        this._filtroPuesto = false;
        this.abiertos = {};
        this.originales = {};
        this.verOpciones = false;
        this.verAvisos = false;
        this.errorImportar = '';
        this.pendiente = false;
      }
      this.irAlPaso(2);
    },

    programarVista() {
      this.pendiente = true;
      this.errorImportar = '';
      clearTimeout(this._reloj);
      this._reloj = setTimeout(() => this.vistaPrevia(), IMP_ESPERA);
    },

    async vistaPrevia() {
      clearTimeout(this._reloj);
      const x = this.item;
      if (!x) return;
      this.pendiente = false;
      const op = JSON.parse(JSON.stringify(this.op));
      // estadoCarga descarta la respuesta de un pedido anterior: nunca se ve la vista previa de otro archivo
      const r = await this.vista.correr(() => this._conArchivo(x, token =>
        api('/api/importar/vista-previa', { method: 'POST', body: { token, opciones: op } })));
      if (!r || !this.item || this.item.id !== x.id) return;
      this.pv = r;
      x.plantilla = r.plantilla;
      this._anotarNadaNuevo(x, r);
      if (!this._filtroPuesto) {
        this._filtroPuesto = true;
        this.filtro = this.diasConAvisos().length ? 'avisos' : 'todas';
      }
    },

    esReporte() { return !!this.pv && this.pv.plantilla === 'reporte_plataforma'; },
    esMensual() { return !!this.pv && this.pv.plantilla === 'mensual'; },

    /* «Control de caja diaria · guardado el 28 ago 2025, 11:42 a. m. · en Julio» */
    notaRevision() {
      const x = this.item;
      if (!x) return '';
      return [this.tipoArchivo(x), x.fecha ? `guardado el ${marcaTiempo(x.fecha)}` : '', x.carpeta ? `en ${x.carpeta}` : '']
        .filter(Boolean).join(' · ');
    },
    textoYaImportado() {
      const h = this.pv && this.historial.find(i => i.id === this.pv.importacion_previa);
      // marcaTiempo termina en «p. m.»: sin un segundo punto
      const cuando = h ? ` el ${marcaTiempo(h.creado_en)}`.replace(/\.$/, '') : '';
      return `Este mismo archivo ya se importó${cuando}. Solo entra lo que no esté en el programa: nada se duplica.`;
    },
    /* Los avisos del archivo, sin el de las cuentas (ese va aparte, en rojo, con «Elegir las cuentas»). */
    _avisoCuentas() {
      return this.avisosArchivo().find(a => /^(No hay una cuenta para|La cuenta elegida para)/.test(a)) || '';
    },
    textoCuentas() { return this._avisoCuentas() || 'Falta elegir una cuenta del programa para el libro.'; },
    /* Los días de un mes cerrado no entran, ni los que cambiarían la cartera al cierre de un mes cerrado después (R2-13):
       se dice a la vista, con el candado (los dos avisos vienen aparte en la vista previa). */
    avisosCandado() {
      return this.pv ? [this.pv.aviso_mes_cerrado, this.pv.aviso_cartera_cerrada].filter(Boolean) : [];
    },
    avisosParaVer() {
      const aparte = [this._avisoCuentas(), ...this.avisosCandado()].filter(Boolean);
      return this.avisosArchivo().filter(a => !aparte.includes(a));
    },
    /* Dos cuentas distintas, cada una con su nombre (QA1-administradora-18): los avisos generales del archivo y las
       hojas que piden revisión (la pestaña «Con avisos» cuenta hojas). Sin hojas con avisos no se manda a esa pestaña. */
    textoAvisos() {
      const n = this.avisosParaVer().length, h = this.diasConAvisos().length;
      const generales = n === 1 ? 'un aviso general' : `${numero(n)} avisos generales`;
      const hojas = h ? ` y ${plural(h, 'hoja con avisos', 'hojas con avisos')}, que están en «Con avisos»` : '';
      return `El archivo tiene ${generales}${hojas}. Ninguno impide importar.`;
    },
    /* El resultado guarda los avisos del archivo y los de las hojas que entraron: otra cuenta que la de «Revisar». */
    textoAvisosResultado() {
      const n = this.avisosResultado().length;
      return `${plural(n, 'aviso quedó guardado', 'avisos quedaron guardados')} con la importación, del archivo y de las hojas que entraron. Ninguno impidió importar.`;
    },
    cuentasLibro() {
      if (!this.pv) return [];
      const usadas = new Set([...(this.pv.cuentas_faltantes || []), ...Object.keys(this.op.cuentas || {})]);
      for (const d of this.pv.dias) Object.keys(d.por_cuenta || {}).forEach(k => usadas.add(k));
      const l = IMP_CUENTAS.filter(c => usadas.has(c[0]));
      return l.length ? l : IMP_CUENTAS;
    },
    faltaCuenta(k) { return !!this.pv && (this.pv.cuentas_faltantes || []).includes(k); },
    vacioDias() {
      if (this.filtro === 'avisos') return { titulo: 'Ninguna hoja tiene avisos', texto: 'Todo lo que trae el archivo se leyó sin problemas.' };
      if (this.filtro === 'fuera') return { titulo: 'Todas las hojas se importan', texto: 'Ninguna quedó por fuera.' };
      return { titulo: 'El archivo no tiene hojas de días', texto: 'No hay nada para importar en este libro.' };
    },

    fechaDe(d) { return (this.op && this.op.fechas[d.clave]) || d.fecha; },
    puedeMarcar(d) {
      return !!this.fechaDe(d) && d.n_movimientos > 0 && !d.mes_cerrado && !d.cartera_cerrada && d.estado !== 'duplicado';
    },
    pideIncluir(d) { return !!d.revisar || d.estado === 'diferente'; },
    marcado(d) {
      if (!this.op) return false;
      if (this.op.excluir.includes(d.clave)) return false;
      if (this.op.incluir.includes(d.clave)) return this.puedeMarcar(d);
      return !!d.importar;
    },
    porQueNoSeMarca(d) {
      if (d.mes_cerrado) return 'Es de un mes cerrado: no se importa.';
      if (d.cartera_cerrada) return 'Cambiaría la cartera al cierre de un mes cerrado: no se importa.';
      if (d.estado === 'duplicado') return 'Ya está en el programa, igual.';
      if (!d.n_movimientos) return 'La hoja no tiene movimientos.';
      if (!this.fechaDe(d)) return 'Escriba la fecha para poder importarla.';
      return '';
    },
    alternarDia(d) {
      if (!this.puedeMarcar(d) || this.importando) return;
      const k = d.clave, op = this.op;
      if (this.marcado(d)) {
        op.incluir = op.incluir.filter(c => c !== k);
        if (!op.excluir.includes(k)) op.excluir.push(k);
      } else {
        op.excluir = op.excluir.filter(c => c !== k);
        if (this.pideIncluir(d) && !op.incluir.includes(k)) op.incluir.push(k);
      }
      this.programarVista();
    },

    /* La casilla del encabezado muestra cómo están las hojas a la vista que se pueden marcar. Al hacer clic: si hay
       alguna marcada, las desmarca todas; si no, marca las que se traen solas. Las que piden revisión (cambiaron en el
       libro o son una copia) se marcan una por una: traerlas sin mirar podría duplicar un día. */
    _marcables() { return this.diasVisibles().filter(d => this.puedeMarcar(d)); },
    _elegibles() { return this._marcables().filter(d => !this.pideIncluir(d)); },
    elegiblesVisibles() { return this._marcables().length > 0; },
    todosDiasMarcados() { const l = this._marcables(); return l.length > 0 && l.every(d => this.marcado(d)); },
    algunDiaMarcado() { return this._marcables().some(d => this.marcado(d)); },
    marcarTodosDias() {
      if (!this._marcables().length || this.importando) return;
      const op = this.op;
      if (this.algunDiaMarcado()) {
        const quitar = new Set(this._marcables().map(d => d.clave));
        op.incluir = op.incluir.filter(c => !quitar.has(c));
        this._elegibles().forEach(d => { if (!op.excluir.includes(d.clave)) op.excluir.push(d.clave); });
      } else {
        const poner = new Set(this._elegibles().map(d => d.clave));
        op.excluir = op.excluir.filter(c => !poner.has(c));
      }
      this.programarVista();
    },

    _avisosDia(d) {
      return (d.advertencias || []).filter(a => !a.startsWith('Fecha indicada por el usuario'));
    },
    conAvisos(d) {
      // Una hoja que no trae nada, o que no entra (ya está, toca un mes cerrado o es de un libro viejo), no pide revisión
      if (!d.n_movimientos || d.mes_cerrado || d.cartera_cerrada || d.estado === 'duplicado' || d.version_vieja) return false;
      if (!this.fechaDe(d) && d.n_movimientos > 0) return true;
      const fechaDudosa = !this.op.fechas[d.clave] && ['inferida', 'corregida'].includes(d.confianza);
      return this._avisosDia(d).length > 0 || fechaDudosa || !!d.revisar || d.estado === 'diferente'
        || d.duplicados_guia > 0 || d.pagos_de_credito > 0;
    },
    diasConAvisos() { return this.pv ? this.pv.dias.filter(d => this.conAvisos(d)) : []; },
    diasFuera() { return this.pv ? this.pv.dias.filter(d => !this.marcado(d)) : []; },
    diasVisibles() {
      if (!this.pv) return [];
      if (this.filtro === 'avisos') return this.diasConAvisos();
      if (this.filtro === 'fuera') return this.diasFuera();
      return this.pv.dias;
    },
    ponerFiltro(f) {
      this._filtroPuesto = true;
      this.filtro = f;
    },
    pestanasDias() {
      if (!this.pv) return [];
      const l = [['todas', 'Todas las hojas', this.pv.dias.length], ['avisos', 'Con avisos', this.diasConAvisos().length],
                 ['fuera', 'No se importan', this.diasFuera().length]];
      if (this.pv.descartadas.length || this.op.incluir_filas.length) l.push(['descartadas', 'Ventas descartadas', this.pv.descartadas.length]);
      return l;
    },
    moverPestana(lista, actual, paso, poner) {
      const i = lista.findIndex(p => p[0] === actual);
      const j = (i + paso + lista.length) % lista.length;
      poner(lista[j][0]);
      this.$nextTick(() => { const b = document.getElementById('imp-pestana-' + lista[j][0]); if (b) b.focus(); });
    },

    estadoDia(d) {
      const marcado = this.marcado(d);
      if (d.mes_cerrado) return { texto: 'Mes cerrado', tipo: '', nota: 'Es de un mes cerrado: no se importa.' };
      if (d.cartera_cerrada) return { texto: 'Cambia un mes cerrado', tipo: '', nota: d.cartera_cerrada.frase };
      if (!this.fechaDe(d) && d.n_movimientos > 0) return { texto: 'Falta la fecha', tipo: 'alerta', nota: 'Escriba la fecha para importarla.' };
      if (!d.n_movimientos) return { texto: 'Sin movimientos', tipo: '', nota: 'La hoja no tiene movimientos.' };
      if (d.estado === 'duplicado') return { texto: 'Ya importado', tipo: 'bien', nota: 'Está igual en el programa.' };
      if (d.version_vieja) return { texto: 'Versión anterior', tipo: '', nota: d.motivo || 'Ya se importó de un libro más nuevo.' };
      if (this.op.excluir.includes(d.clave)) return { texto: 'No se importa', tipo: '', nota: 'Usted lo desmarcó.' };
      if (d.estado === 'diferente') {
        return marcado ? { texto: 'Se reemplaza', tipo: 'alerta', nota: 'Lo del programa se cambia por lo del archivo.' }
          : { texto: 'Cambió en el libro', tipo: 'alerta', nota: d.motivo || 'No se toca. Márquelo si quiere traer lo del archivo.' };
      }
      if (d.revisar && !marcado) return { texto: 'Para revisar', tipo: 'alerta', nota: d.motivo || '' };
      if (marcado) return { texto: 'Se importa', tipo: 'activo', nota: '' };
      return { texto: 'No se importa', tipo: '', nota: '' };
    },

    textoFecha(d) {
      const f = this.fechaDe(d);
      return f ? fechaCorta(f) : 'Escribir la fecha';
    },
    notaFecha(d) {
      if (this.op.fechas[d.clave]) return 'cambiada a mano';
      if (!d.fecha) return '';
      return { inferida: 'deducida', corregida: 'corregida' }[d.confianza] || '';
    },

    editarFecha(d) {
      if (d.mes_cerrado || this.importando || !d.n_movimientos) return;
      this.editor = { clave: d.clave, valor: this.fechaDe(d) || null };
      this.$nextTick(() => {
        const el = document.getElementById('imp-editor-fecha');
        if (el) { el.focus(); el.select(); }
      });
    },
    _cerrarEditor(volver) {
      const k = this.editor.clave;
      this.editor = { clave: null, valor: null };
      if (volver && k) {
        this.$nextTick(() => {
          const b = [...document.querySelectorAll('.imp-fecha')].find(el => el.dataset.clave === k);
          if (b) b.focus();
        });
      }
    },
    /* Enter o salir del campo. x-fecha (va antes en el campo, así que escucha primero) ya entregó la fecha al modelo o
       marcó el campo como inválido y avisó qué pasa. */
    aplicarFecha(d, porSalida) {
      if (this.editor.clave !== d.clave) return;
      const el = document.getElementById('imp-editor-fecha');
      if (el && el.getAttribute('aria-invalid') === 'true') {
        if (porSalida) this._cerrarEditor(false);
        return;
      }
      const v = this.editor.valor;
      this._cerrarEditor(!porSalida);
      if (!v || v === this.fechaDe(d)) return;
      const original = this.originales[d.clave] ? this.originales[d.clave].fecha : d.fecha;
      if (!this.originales[d.clave]) this.originales[d.clave] = { fecha: d.fecha, confianza: d.confianza };
      if (v === original && this.originales[d.clave].confianza === 'exacta') delete this.op.fechas[d.clave];
      else this.op.fechas[d.clave] = v;
      // Una hoja sin fecha que ahora la tiene se trae (salvo que la haya desmarcado a mano)
      this.programarVista();
    },
    cancelarFecha() { this._cerrarEditor(true); },
    volverFechaLibro(d) {
      delete this.op.fechas[d.clave];
      this.programarVista();
    },

    alternarDetalle(d) { this.abiertos[d.clave] = !this.abiertos[d.clave]; },

    detalleDia(d) {
      const l = [];
      // Por qué no entra un día que cambiaría la cartera al cierre de un mes cerrado después, y qué hacer
      if (d.cartera_cerrada) l.push(...d.cartera_cerrada.causas, d.cartera_cerrada.frase);
      if (d.motivo) l.push(d.motivo);
      else if (d.estado === 'diferente' && !d.version_vieja && !d.cartera_cerrada) {
        l.push(this.marcado(d) ? 'Este día ya está en el programa con otras cifras: al importar, lo del programa se cambia por lo del archivo.'
          : 'Este día ya está en el programa con otras cifras y no se toca. Márquelo si quiere traer lo del archivo en su lugar.');
      }
      if (!this.fechaDe(d) && d.n_movimientos) l.push('No se pudo saber la fecha de esta hoja. Escríbala en la columna Fecha.');
      if (d.fecha_texto && d.confianza !== 'exacta' && !this.op.fechas[d.clave]) l.push(`En el libro dice: «${d.fecha_texto}».`);
      for (const a of this._avisosDia(d)) if (!l.includes(a)) l.push(a);
      if (d.duplicados_guia) l.push(`${plural(d.duplicados_guia, 'venta no se trae', 'ventas no se traen')} porque su guía ya está registrada con el mismo valor (vea «Ventas descartadas»).`);
      if (d.pagos_de_credito) l.push(`${plural(d.pagos_de_credito, 'venta se importa', 'ventas se importan')} como pago de un crédito anterior.`);
      if (d.entregas) l.push(`Incluye ${pesos(d.entregas)} de entrega a la propietaria (no es un gasto).`);
      if (d.trabajo && d.trabajo.length) l.push(`Trabajo hecho en el programa ese día: ${d.trabajo.join(', ')}.`);
      return l;
    },
    tieneDetalle(d) { return this.detalleDia(d).length > 0 || !!d.antes; },
    /* El mismo día en el programa y en el archivo, con las mismas cifras (gastos con las entregas: así los guarda
       el programa), para ver qué cambió. */
    _textoCifras(n, ingresos, egresos, creditos) {
      return `${plural(n, 'movimiento', 'movimientos')} · recibido ${pesos(ingresos)} · gastos y entregas ${pesos(egresos)}`
        + (creditos ? ` · a crédito ${pesos(creditos)}` : '');
    },
    textoAntes(d) {
      const a = d.antes;
      return a ? this._textoCifras(a.n_movimientos, a.ingresos, a.egresos, a.creditos) : '';
    },
    textoArchivoDia(d) { return this._textoCifras(d.n_movimientos, d.ingresos, d.egresos, d.creditos); },
    parteDia(d) { return IMP_PARTES[d.fuente] || ''; },
    /* Bajo el nombre de la hoja: la parte del libro (si no es la hoja de un día) y cuántos movimientos trae. */
    notaHoja(d) {
      const parte = ['caja_diaria', 'mensual_dia'].includes(d.fuente) ? '' : this.parteDia(d);
      return [parte, d.n_movimientos ? plural(d.n_movimientos, 'movimiento', 'movimientos') : 'sin movimientos'].filter(Boolean).join(' · ');
    },

    /* ---- cifras del archivo ---- */
    totales() { return (this.pv && this.pv.totales) || {}; },
    diasMarcados() {
      if (!this.pv) return [];
      return this.pv.dias.filter(d => d.n_movimientos > 0 && this.puedeMarcar(d) && this.marcado(d));
    },
    fechasMarcadas() { return new Set(this.diasMarcados().map(d => this.fechaDe(d))).size; },
    diasQueReemplaza() { return this.diasMarcados().filter(d => d.estado === 'diferente'); },

    avisosArchivo() { return this.pv ? this.pv.advertencias : []; },
    faltanCuentas() { return !!this.pv && (this.pv.cuentas_faltantes || []).length > 0; },
    nombreCuenta(k) { return (IMP_CUENTAS.find(c => c[0] === k) || [k, k])[1]; },

    puedeImportar() {
      if (!this.pv || this.pendiente || this.vista.cargando || this.editor.clave || this.importando || this.faltanCuentas()) return false;
      return this.esReporte() ? this.pv.guias_plataforma > 0 : this.fechasMarcadas() > 0;
    },
    textoBotonImportar() {
      if (!this.pv) return 'Importar';
      if (this.esReporte()) return this.pv.guias_plataforma ? `Importar ${plural(this.pv.guias_plataforma, 'guía', 'guías')}` : 'Nada para importar';
      const n = this.fechasMarcadas();
      return n ? `Importar ${plural(n, 'día', 'días')}` : 'Nada para importar';
    },
    textoPie() {
      if (!this.pv) return '';
      if (this.pendiente || this.vista.cargando) return 'Actualizando las cifras…';
      if (this.esReporte()) return impRango(this.pv.guias_desde, this.pv.guias_hasta) ? `Guías ${impRango(this.pv.guias_desde, this.pv.guias_hasta).toLowerCase()}` : '';
      const t = this.totales();
      if (!t.movimientos) return this.pv.dias.length ? 'Ninguna hoja marcada trae movimientos nuevos.' : '';
      return `${plural(t.movimientos, 'movimiento', 'movimientos')} · ${impRango(t.desde, t.hasta).toLowerCase()}`;
    },

    /* ---- opciones ---- */
    elegirCuentas() {
      this.verOpciones = true;
      const k = (this.pv && this.pv.cuentas_faltantes || [])[0];
      this.$nextTick(() => {
        const el = document.getElementById('imp-cuenta-' + (k || 'efectivo'));
        if (el) { el.scrollIntoView({ block: 'nearest' }); el.focus(); }
      });
    },
    cuentaElegida(k) {
      const v = this.op.cuentas[k];
      if (v) return Number(v);
      const c = this.pv && this.pv.cuentas && this.pv.cuentas[k];
      return c ? c.id : '';
    },
    cuentasParaElegir(k) {
      const l = [...this.cuentas];
      const c = this.pv && this.pv.cuentas && this.pv.cuentas[k];
      if (c && !l.some(x => x.id === c.id)) l.push({ id: c.id, nombre: c.nombre });
      return l;
    },
    cambiarCuenta(k, v) {
      if (v) this.op.cuentas[k] = Number(v);
      else delete this.op.cuentas[k];
      this.programarVista();
    },
    cambiarModo(v) {
      this.op.modo_duplicados = v;
      this.programarVista();
    },
    periodo() {
      const d = this.pv && this.pv.dias.find(x => x.fuente === 'mensual_dia' && x.fecha && !this.op.fechas[x.clave]);
      return d ? { mes: Number(d.fecha.slice(5, 7)), anio: Number(d.fecha.slice(0, 4)) } : { mes: null, anio: null };
    },
    mesLibro() { return this.op.mes || this.periodo().mes || ''; },
    anioLibro() { return this.op.anio || this.periodo().anio || ''; },
    meses() { return Array.from({ length: 12 }, (_, i) => [i + 1, nombreMes(i + 1)]); },
    cambiarMes(v) {
      const m = Number(v);
      if (!(m >= 1 && m <= 12)) return;
      this.op.mes = m;
      if (!this.op.anio && this.anioLibro()) this.op.anio = Number(this.anioLibro());
      this.op.fechas = {};
      this.originales = {};
      this.programarVista();
    },
    cambiarAnio(v) {
      const a = Number(String(v).trim());
      if (!(a >= 2000 && a <= 2100)) { if (String(v).trim()) avisar('Escriba el año con cuatro cifras, por ejemplo 2025.', { tipo: 'atencion' }); return; }
      if (a === Number(this.anioLibro()) && this.op.anio) return;
      this.op.anio = a;
      if (this.esMensual() && !this.op.mes && this.mesLibro()) this.op.mes = Number(this.mesLibro());
      this.op.fechas = {};
      this.originales = {};
      this.programarVista();
    },
    hayFechasDeducidas() {
      return !!this.pv && !this.esMensual() && ((this.totales().fechas || {}).inferida > 0 || !!this.op.anio);
    },
    traerDescartada(x) {
      if (!this.op.incluir_filas.includes(x.ref)) this.op.incluir_filas.push(x.ref);
      this.programarVista();
    },
    noTraerDescartadas() {
      this.op.incluir_filas = [];
      this.programarVista();
    },

    async importarRevisado() {
      const x = this.item;
      if (!x || !this.puedeImportar()) return;
      const reemplaza = this.diasQueReemplaza();
      if (reemplaza.length) {
        const fechas = [...new Set(reemplaza.map(d => fechaCorta(this.fechaDe(d))))];
        const ok = await confirmar({
          titulo: `¿Reemplazar ${plural(fechas.length, 'día', 'días')} que ya estaban en el programa?`,
          mensaje: 'Lo que hay en el programa de esos días se cambia por lo del archivo. Lo hecho en el programa (anulaciones, pagos de créditos, categorías) pasa a los movimientos iguales.',
          detalle: fechas.slice(0, 8).join(', ') + (fechas.length > 8 ? ` y ${fechas.length - 8} más` : ''),
          boton: 'Importar y reemplazar', peligro: true, icono: 'alerta',
        });
        if (!ok) return;
      }
      this.importando = true;
      this.errorImportar = '';
      const antes = x.estado;
      x.estado = 'importando';
      try {
        const op = JSON.parse(JSON.stringify(this.op));
        const r = await this._conArchivo(x, token => api('/api/importar/confirmar', { method: 'POST', body: { token, opciones: op } }));
        x.estado = 'importado';
        x.resultado = r;
        x.marcado = false;
        x.ya_importado = true;
        x.importacion_previa = r.importacion_id;
        this.resultado = { tipo: 'uno', id: x.id, nombre: x.nombre, r };
        this.verAvisosResultado = false;
        this.pv = null;
        this.irAlPaso(3);
        avisar('Importación terminada', { detalle: `${x.nombre} · ${this.textoResumen(r)}` });
        this.cargarHistorial();
        window.dispatchEvent(new Event('pendientes-cambiados'));
        this._comprobarLosQueSiguen();
      } catch (e) {
        x.estado = antes === 'importado' ? 'importado' : 'listo';
        if ([400, 409, 422, 423].includes(e.status)) this.errorImportar = e.message;
        else avisarError(e);
      } finally {
        this.importando = false;
      }
    },

    /* ================================================================================== importar la lista */
    abrirCorrida() {
      const lista = impOrdenar(this.marcados());
      if (!lista.length || this.ocupado()) return;
      this.corrida = { abierto: true, estado: 'listo', items: lista, actual: 0, hechos: 0, detener: false, motivo: '' };
    },
    cerrarCorrida() {
      if (this.corrida.estado === 'corriendo') return;     // se detiene con «Detener», no cerrando el cuadro
      this.corrida.abierto = false;
    },
    async correrLote() {
      const c = this.corrida;
      if (c.estado !== 'listo') return;
      c.estado = 'corriendo';
      c.motivo = '';
      c.items.forEach(x => { x.estado = 'en_espera'; });
      this._enfocarCorrida('[data-foco-inicial]');
      const hechos = [];
      for (let i = 0; i < c.items.length; i++) {
        if (c.detener) break;
        const x = c.items[i];
        c.actual = i;
        x.estado = 'importando';
        x.mensaje = '';
        this.$nextTick(() => {               // el que se está importando, siempre a la vista en la lista
          const li = document.querySelector('.imp-cola .es-actual');
          if (li) li.scrollIntoView({ block: 'nearest' });
        });
        try {
          const r = await this._conArchivo(x, token => api('/api/importar/confirmar', { method: 'POST',
            body: { token, opciones: { modo_duplicados: 'omitir', nombre_archivo: x.nombre } } }));
          x.estado = 'importado';
          x.resultado = r;
          x.marcado = false;
          x.ya_importado = true;
          x.importacion_previa = r.importacion_id;
        } catch (e) {
          x.estado = 'fallo';
          x.mensaje = e.message;
          // Sin conexión con el programa o sin sesión, los que siguen fallarían igual: se detiene aquí
          if (e.sinConexion || e.sesion) {
            c.detener = true;
            c.motivo = e.message;
          }
        }
        hechos.push(x);
        c.hechos = i + 1;
      }
      c.items.forEach(x => { if (x.estado === 'en_espera') x.estado = 'listo'; });
      c.estado = c.hechos < c.items.length ? 'detenido' : 'terminado';
      if (this.item && hechos.some(x => x.id === this.item.id)) this.pv = null;
      this.resultado = {
        tipo: 'lote', detenido: c.estado === 'detenido', faltan: c.items.length - c.hechos,
        items: hechos.map(x => ({ id: x.id, nombre: x.nombre, plantilla: x.plantilla, estado: x.estado, r: x.resultado, mensaje: x.mensaje })),
      };
      this.verAvisosResultado = false;
      this._enfocarCorrida('[data-principal]');
      this.cargarHistorial();
      window.dispatchEvent(new Event('pendientes-cambiados'));
      this._comprobarLosQueSiguen();
    },
    /* El botón que se usa en cada momento del diálogo (los de antes desaparecen y el foco no puede quedar en el aire). */
    _enfocarCorrida(selector) {
      this.$nextTick(() => {
        const b = document.querySelector(`.imp-corrida ${selector}`);
        if (b) b.focus();
      });
    },
    detenerLote() { if (this.corrida.estado === 'corriendo') this.corrida.detener = true; },
    verResultadoLote() {
      this.corrida.abierto = false;
      this.irAlPaso(3);
    },
    tituloCorrida() {
      const c = this.corrida;
      if (c.estado === 'listo') return `Importar ${plural(c.items.length, 'archivo', 'archivos')}`;
      if (c.estado === 'corriendo') return c.detener ? 'Deteniendo la importación…' : 'Importando…';
      return c.estado === 'detenido' ? 'Importación detenida' : 'Importación terminada';
    },
    notaCorrida() {
      const l = this.corrida.items;
      const libros = l.filter(x => IMP_LIBROS.includes(x.plantilla)).length;
      const reportes = l.filter(x => x.plantilla === 'reporte_plataforma').length;
      return [libros ? plural(libros, 'libro de Excel', 'libros de Excel') : '',
              reportes ? plural(reportes, 'reporte de Certipostal', 'reportes de Certipostal') : ''].filter(Boolean).join(' y ');
    },
    textoAvance() {
      const c = this.corrida;
      const x = c.items[c.actual];
      if (c.estado === 'corriendo') {
        const nombre = x ? `«${x.nombre}»` : '';
        return c.detener ? `Se detiene al terminar ${nombre}.` : `Importando ${numero(c.actual + 1)} de ${numero(c.items.length)}: ${nombre}`;
      }
      const bien = c.items.filter(i => i.estado === 'importado').length;
      const mal = c.items.filter(i => i.estado === 'fallo').length;
      const base = `${plural(bien, 'archivo importado', 'archivos importados')}${mal ? ` · ${plural(mal, 'no se importó', 'no se importaron')}` : ''}`;
      if (c.estado !== 'detenido') return `${base}.`;
      const faltan = `${plural(c.items.length - c.hechos, 'quedó', 'quedaron')} en la lista, sin importar`;
      return c.motivo ? `Se detuvo: ${c.motivo} ${base}; ${faltan}.` : `Se detuvo: ${base}; ${faltan}.`;
    },

    /* ================================================================================== 3. resultado */
    tipoDe(plantilla) { return IMP_TIPOS[plantilla] || ''; },
    tituloResultado() {
      const r = this.resultado;
      if (!r) return '';
      if (r.tipo === 'uno') return r.r.movimientos || r.r.guias_plataforma ? 'Importación terminada' : 'No había nada nuevo para importar';
      const bien = r.items.filter(x => x.estado === 'importado').length;
      const total = r.items.length + (r.faltan || 0);         // detenida: también los que quedaron sin importar
      if (!bien) return 'No se importó ningún archivo';
      if (bien < total) return `Se ${bien === 1 ? 'importó' : 'importaron'} ${numero(bien)} de ${plural(total, 'archivo', 'archivos')}`;
      return bien === 1 ? 'Se importó el archivo' : `Se importaron los ${numero(bien)} archivos`;
    },
    notaResultado() {
      const r = this.resultado;
      if (!r) return '';
      if (r.tipo === 'uno') {
        const rango = r.r.movimientos ? impRango(r.r.desde, r.r.hasta).toLowerCase() : '';
        return [r.nombre, rango].filter(Boolean).join(' · ');
      }
      const l = r.items.filter(x => x.estado === 'importado');
      const libros = l.filter(x => IMP_LIBROS.includes(x.plantilla)).length;
      const reportes = l.filter(x => x.plantilla === 'reporte_plataforma').length;
      const rango = this.rangoResultado();
      return [[libros ? plural(libros, 'libro de Excel', 'libros de Excel') : '',
               reportes ? plural(reportes, 'reporte de Certipostal', 'reportes de Certipostal') : ''].filter(Boolean).join(' y '),
              rango ? `días ${impRango(rango.desde, rango.hasta).toLowerCase()}` : ''].filter(Boolean).join(' · ');
    },
    diasDe(r) { return r ? (r.dias_distintos ?? r.dias_importados ?? 0) : 0; },
    textoResumen(r) {
      if (!r) return '';
      if (r.plantilla === 'reporte_plataforma') {
        return `${plural(r.guias_plataforma || 0, 'guía', 'guías')} · ${numero(r.guias_nuevas || 0)} ${r.guias_nuevas === 1 ? 'nueva' : 'nuevas'}`;
      }
      if (!r.movimientos) return 'No había nada nuevo';
      return `${plural(this.diasDe(r), 'día', 'días')} · ${plural(r.movimientos, 'movimiento', 'movimientos')}`;
    },
    textoOmitidos(r) {
      const o = (r && r.omitidos) || {};
      const partes = [];
      for (const [k, [uno, varios]] of Object.entries(IMP_OMITIDOS)) {
        const n = o[k] || 0;
        if (n) partes.push(`${plural(n, 'día', 'días')} ${n === 1 ? uno : varios}`);
      }
      return partes.length ? `No se importaron: ${partes.join(' · ')}.` : '';
    },
    /* Lo demás que hizo la importación, para verificarlo: cierres, días reemplazados, créditos unidos con su pago,
       ventas que no se trajeron porque su guía ya estaba y pagos de Cartera anulados. */
    textoAdemas() {
      const partes = [
        ['cierres', 'cierre de caja', 'cierres de caja'],
        ['dias_reemplazados', 'día reemplazado', 'días reemplazados'],
        ['creditos_enlazados', 'crédito unido con su pago', 'créditos unidos con su pago'],
        ['duplicados_guia', 'venta no se trajo porque su guía ya estaba', 'ventas no se trajeron porque su guía ya estaba'],
        ['pagos_anulados', 'pago de Cartera anulado', 'pagos de Cartera anulados'],
        ['movidos_conservados', 'movimiento cambiado de día se quedó en su día nuevo', 'movimientos cambiados de día se quedaron en su día nuevo'],
      ].map(([campo, uno, varios]) => [this.sumaResultado(campo), uno, varios])
        .filter(([n]) => n > 0).map(([n, uno, varios]) => plural(n, uno, varios));
      return partes.length ? `También: ${partes.join(' · ')}.` : '';
    },
    resultados() {
      const r = this.resultado;
      if (!r) return [];
      return r.tipo === 'uno' ? [r.r] : r.items.filter(x => x.r).map(x => x.r);
    },
    sumaResultado(campo) { return this.resultados().reduce((s, r) => s + (Number(r[campo]) || 0), 0); },
    diasResultado() { return this.resultados().reduce((s, r) => s + this.diasDe(r), 0); },
    rangoResultado() {
      const l = this.resultados().filter(r => r.desde && r.movimientos);
      if (!l.length) return null;
      return { desde: l.map(r => r.desde).sort()[0], hasta: l.map(r => r.hasta || r.desde).sort().reverse()[0] };
    },
    avisosResultado() {
      const r = this.resultado;
      if (!r) return [];
      if (r.tipo === 'uno') return r.r.advertencias || [];
      return r.items.flatMap(x => (x.r && x.r.advertencias || []).map(a => `${x.nombre}: ${a}`));
    },
    /* La franja del resultado: la de los libros si alguno trajo movimientos (con las guías al lado, si también hubo
       reportes); la de las guías si solo los reportes trajeron algo; ninguna si no había nada nuevo. */
    hayLibroEnResultado() { return this.resultados().some(r => IMP_LIBROS.includes(r.plantilla) && r.movimientos > 0); },
    hayReporteEnResultado() { return this.resultados().some(r => r.plantilla === 'reporte_plataforma' && r.guias_plataforma > 0); },
    textoGuiasNuevas() {
      const n = this.sumaResultado('guias_nuevas');
      return `${numero(n)} ${n === 1 ? 'nueva' : 'nuevas'}`;
    },
    /* «Qué trajo» de cada archivo de la lista: las fechas o, si no trajo nada, por qué (días que ya estaban o que
       cambiaron en el libro y quedaron para revisarlos con «Revisar»). */
    notaTrajo(x) {
      const r = x.r;
      if (!r) return '';
      if (r.plantilla === 'reporte_plataforma') return impRango(r.guias_desde, r.guias_hasta);
      if (r.movimientos) return impRango(r.desde, r.hasta);
      return this.textoOmitidos(r).replace(/^No se importaron: /, '').replace(/\.$/, '').replace(/^\w/, l => l.toUpperCase());
    },
    /* Los que quedaron marcados en la lista tras detener la importación: se siguen con el mismo diálogo. */
    faltanDeLaLista() { return this.resultado && this.resultado.tipo === 'lote' ? this.marcados().length : 0; },
    siguientes() {
      const l = [];
      const rango = this.rangoResultado();
      if (rango) {
        /* Con un archivo, solo lo que trajo (filtro importacion de Movimientos, PE-52): con el rango salían también
           los movimientos de esos días que no vinieron de él. Con varios no hay un solo id: sigue el rango de todos. */
        const archivos = this.resultados().filter(r => r.desde && r.movimientos && r.importacion_id);
        l.push({ titulo: 'Revisar los movimientos importados', nota: impRango(rango.desde, rango.hasta) + '.',
                 url: archivos.length === 1 ? `/movimientos?importacion=${archivos[0].importacion_id}`
                   : `/movimientos?desde=${rango.desde}&hasta=${rango.hasta}`,
                 boton: 'Ver movimientos' });
      }
      if (this.hayLibroEnResultado()) {
        l.push({ titulo: 'Fijar los saldos iniciales', nota: 'Con cuánto empezó cada cuenta: así los saldos de Bancos y Nequi cuadran con lo importado.',
                 url: '/cuentas?saldos=partida', boton: 'Fijar saldos' });
      }
      const n = this.sumaResultado('n_creditos');
      const porUnir = this.sumaResultado('creditos_por_unir');
      if (n > 0) {
        const nota = porUnir
          ? `${plural(porUnir, 'crédito tiene', 'créditos tienen')} una venta posterior de la misma guía y el mismo valor: únalos con su pago y póngales el cliente.`
          : `${n === 1 ? 'Llegó' : 'Llegaron'} ${plural(n, 'crédito', 'créditos')} del Excel: una los pagos que ya aparecen y póngales el cliente.`;
        l.push({ titulo: 'Depurar la cartera', nota, url: '/cartera/depurar', boton: 'Depurar' });
      }
      if (rango && this.hayLibroEnResultado()) {
        const [a1, m1] = rango.desde.split('-').map(Number);
        const [a2, m2] = rango.hasta.split('-').map(Number);
        const unMes = a1 === a2 && m1 === m2;
        l.push({ titulo: 'Comparar los totales con el Excel',
                 nota: unMes ? 'El informe del mes: lo recibido, los gastos y las entregas.' : `Mes por mes en Informes (año ${a2}).`,
                 url: unMes ? `/informes?vista=mes&anio=${a2}&mes=${m2}` : `/informes?vista=anio&anio=${a2}`, boton: 'Ver informes' });
      }
      if (!this.hayLibroEnResultado() && this.hayReporteEnResultado()) {
        l.push({ titulo: 'Buscar una guía', nota: 'Las guías del reporte ya traen destino, remitente y destinatario.', url: '/guias', boton: 'Buscar guía' });
      }
      return l;
    },
    siguienteArchivo() {
      return this.lote.find(x => x.marcado && !x.comprobando && this.importable(x) && !(this.item && this.item.id === x.id)) || null;
    },

    /* Un libro cuyas hojas ya están todas en el programa (otra copia del mismo libro, por ejemplo) no tiene nada que
       importar: queda «Sin nada nuevo», sin marcar, fuera de «por importar» y de «Revisar el siguiente archivo»
       (QA1-administradora-19). Se sabe con la vista previa: al revisarlo o, después de cada importación, con los
       libros que siguen marcados en la lista. Si con otras opciones sí trae algo, vuelve a quedar marcado. */
    _nadaNuevo(pv) {
      return !!pv && IMP_LIBROS.includes(pv.plantilla) && Array.isArray(pv.dias) && pv.dias.some(d => d.n_movimientos > 0)
        && pv.dias.every(d => !d.n_movimientos || d.estado === 'duplicado');
    },
    _anotarNadaNuevo(x, pv) {
      if (this._nadaNuevo(pv)) {
        x.sin_nada = true;
        x.marcado = false;
      } else if (x.sin_nada) {
        x.sin_nada = false;
        x.marcado = true;
      }
    },
    async _comprobarLosQueSiguen() {
      const lista = this.lote.filter(x => x.marcado && this.importable(x) && IMP_LIBROS.includes(x.plantilla)
                                          && x.estado === 'listo' && !x.ya_importado);
      lista.forEach(x => { x.comprobando = true; });
      for (const x of lista) {
        try {
          const pv = await this._conArchivo(x, token => api('/api/importar/vista-previa', { method: 'POST',
            body: { token, opciones: this._opcionesNuevas(x) } }));
          this._anotarNadaNuevo(x, pv);
        } catch (e) {
          /* si no se pudo comprobar, sigue como estaba: al revisarlo se ve */
        } finally {
          x.comprobando = false;
        }
      }
    },
    importarOtros() { this.irAlPaso(1); },
    revisarSiguiente() {
      const x = this.siguienteArchivo();
      if (x) this.revisar(x);
    },
    deshacerResultado() {
      const r = this.resultado;
      if (!r || r.tipo !== 'uno') return;
      const h = this.historial.find(i => i.id === r.r.importacion_id) || { id: r.r.importacion_id, archivo: r.nombre, plantilla: r.r.plantilla };
      this.abrirDetalle(h, 'deshacer');
    },

    /* ================================================================================== importaciones hechas */
    async cargarHistorial() {
      const r = await this.hist.correr(() => api('/api/importaciones?limite=2000', { unico: 'importaciones' }),
                                       { vacio: r => !r.length });
      if (r) this.historial = r;
    },
    historialVisible() {
      if (this.filtroHist === 'libros') return this.historial.filter(h => h.plantilla !== 'reporte_plataforma');
      if (this.filtroHist === 'reportes') return this.historial.filter(h => h.plantilla === 'reporte_plataforma');
      return this.historial;
    },
    pestanasHist() {
      const reportes = this.historial.filter(h => h.plantilla === 'reporte_plataforma').length;
      return [['todas', 'Todas', this.historial.length], ['libros', 'Libros', this.historial.length - reportes],
              ['reportes', 'Reportes de Certipostal', reportes]];
    },
    ponerFiltroHist(f) { this.filtroHist = f; },
    notaNavHechas() {
      if (!this.historial.length) return this.hist.listo ? 'Todavía ninguna' : '';
      return plural(this.historial.length, 'importación', 'importaciones');
    },
    notaHechas() {
      const n = this.historial.length;
      if (!n) return 'Cada archivo importado, con lo que trajo y su «Deshacer».';
      const deshechas = this.historial.filter(h => h.deshecha).length;
      return `${plural(n, 'importación', 'importaciones')}${deshechas ? `, ${numero(deshechas)} ${deshechas === 1 ? 'deshecha' : 'deshechas'}` : ''}. «Deshacer» quita lo que trajo ese archivo.`;
    },
    /* Primero cuándo (lo que distingue dos importaciones del mismo archivo) y luego el tipo; quién, en el título. */
    notaHist(h) {
      return [marcaTiempo(h.creado_en), this.tipoDe(h.plantilla)].filter(Boolean).join(' · ');
    },
    tituloHist(h) {
      return [h.archivo, this.notaHist(h), h.usuario ? `Importó: ${h.usuario}` : ''].filter(Boolean).join('\n');
    },
    queTrajo(h) {
      const r = h.resumen || {};
      if (h.plantilla === 'reporte_plataforma') {
        const nuevas = r.guias_nuevas || 0;
        return { texto: plural(r.guias_plataforma || 0, 'guía', 'guías'),
                 nota: [`${numero(nuevas)} ${nuevas === 1 ? 'nueva' : 'nuevas'}`, impRangoCorto(r.guias_desde, r.guias_hasta)].filter(Boolean).join(' · ') };
      }
      const movs = h.deshecha ? (r.movimientos || 0) : h.movimientos;
      if (!r.movimientos && !movs) {
        return { texto: 'Nada nuevo', nota: this.textoOmitidos(r).replace(/^No se importaron: /, '').replace(/\.$/, '').replace(/^\w/, l => l.toUpperCase()) };
      }
      return { texto: `${plural(this.diasDe(r), 'día', 'días')} · ${plural(movs, 'movimiento', 'movimientos')}`,
               nota: impRangoCorto(r.desde, r.hasta).replace(/^\w/, l => l.toUpperCase()) };
    },
    puedeVerMovimientos(h) {
      return !h.deshecha && h.plantilla !== 'reporte_plataforma' && h.movimientos > 0 && !!(h.resumen && h.resumen.desde);
    },
    /* Solo lo que trajo ese archivo (filtro importacion de Movimientos, sin fechas: PE-52); con el rango salían
       también los movimientos de esos días que no vinieron de él. */
    urlMovimientos(h) {
      return `/movimientos?importacion=${h.id}`;
    },
    ultima() { return this.historial[0] || null; },

    async abrirDetalle(h, modo) {
      this.det.h = h;
      this.det.d = null;
      this.det.modo = modo;
      this.det.enviando = false;
      this.det.abierto = true;
      const r = await this.det.carga.correr(() => api(`/api/importaciones/${h.id}`));
      if (r && this.det.h && this.det.h.id === h.id) this.det.d = r;
    },
    reintentarDetalle() { if (this.det.h) this.abrirDetalle(this.det.h, this.det.modo); },
    tituloDetalle() {
      if (!this.det.h) return '';
      return this.det.modo === 'avisos' ? 'Avisos de la importación' : '¿Deshacer esta importación?';
    },
    trajoAlgo(d) { return !!d && (d.movimientos > 0 || d.cierres > 0 || d.dias > 0); },
    textoDeshacer() {
      const d = this.det.d;
      if (!d) return '';
      if (d.plantilla === 'reporte_plataforma') {
        return 'Se quita el registro de esta importación. Las guías se conservan en el catálogo: otro reporte o la caja las pueden necesitar.';
      }
      if (!this.trajoAlgo(d)) {
        return 'Esta importación no trajo movimientos ni cierres de caja: al deshacerla, el archivo vuelve a quedar como no importado.';
      }
      return 'Se quitan del programa los movimientos, los días y los cierres de caja que trajo este archivo. El archivo no se borra: lo puede importar de nuevo.';
    },
    async deshacerImportacion() {
      const h = this.det.h, d = this.det.d;
      if (!h || !d || !d.puede_deshacer || this.det.enviando) return;
      this.det.enviando = true;
      try {
        const r = await api(`/api/importaciones/${h.id}/deshacer`, { method: 'POST' });
        this.det.abierto = false;
        const partes = d.plantilla === 'reporte_plataforma' ? ['las guías siguen en el catálogo']
          : [r.movimientos ? plural(r.movimientos, 'movimiento quitado', 'movimientos quitados') : 'no había traído movimientos',
             r.cierres ? plural(r.cierres, 'cierre de caja quitado', 'cierres de caja quitados') : '',
             r.pagos_anulados ? plural(r.pagos_anulados, 'pago anulado', 'pagos anulados') : ''];
        avisar('Importación deshecha', { detalle: [h.archivo, ...partes].filter(Boolean).join(' · ') });
        // Lo que quedó para revisar (un cierre rehecho en Caja que se conserva, un pago de Cartera con parte de sus
        // créditos): aparte y sin cerrarse solo, para que alcance a leerse
        if (r.advertencias && r.advertencias.length) avisar(r.advertencias.join(' '), { tipo: 'atencion', ms: 0 });
        for (const x of this.lote) {
          if (x.importacion_previa === h.id) {
            x.ya_importado = false;
            x.importacion_previa = null;
            if (x.estado === 'importado') { x.estado = 'listo'; x.resultado = null; }
            if (this.item && this.item.id === x.id) this.pv = null;
          }
        }
        if (this.resultado && this.resultado.tipo === 'uno' && this.resultado.r.importacion_id === h.id) {
          this.resultado = null;
          if (this.paso === 3) this.irAlPaso(1);
        }
        window.dispatchEvent(new Event('pendientes-cambiados'));
        await this.cargarHistorial();
        // El cuadro devolvió el foco al «Deshacer» de la fila, que se oculta porque la fila quedó «Deshecha» (Alpine
        // la oculta en el siguiente cuadro de pantalla): el foco no se pierde, va al título.
        this.$nextTick(() => {
          const a = document.activeElement;
          if (!a || a === document.body || !a.isConnected || !a.offsetParent || a.closest('.imp-c-hacciones')) {
            const t = document.getElementById('imp-titulo');
            if (t) t.focus();
          }
        });
      } catch (e) {
        if (e.status === 423) this.abrirDetalle(h, 'deshacer');
        avisarError(e);
      } finally {
        this.det.enviando = false;
      }
    },
  }));
});
