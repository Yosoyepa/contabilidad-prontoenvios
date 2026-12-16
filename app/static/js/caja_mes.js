/* =====================================================================================================================
   Caja · mes (F07): la vista Mes de la caja. Plantilla: templates/caja_mes.html. Se carga en el bloque «scripts»,
   antes de Alpine: registra los componentes cajaMes (la página) y cajaMesBarra (las flechas y «Ir a este mes» de la
   barra, que está en base.html, fuera del x-data de la página) en alpine:init.

   Datos: GET /api/calendario?anio=&mes= (el mes día por día y sus totales) y GET /api/calendario/diferencias (los
   cuadres con diferencia del mes, con el acumulado y por cajero). Ver app/web/calendario.py.

   Teclado en la cuadrícula (un solo día entra en el orden de Tab; las flechas mueven entre días):
     ← → ↑ ↓     día anterior, siguiente, misma columna de la semana anterior o siguiente (cambia de mes en el borde)
     Inicio Fin  primer y último día del mes (hasta hoy)
     Re Pág      mes anterior · Av Pág  mes siguiente
     Enter       abre la caja de ese día (también el clic)
     C           compara la caja de ese día con el reporte de Certipostal (abrirComparacionReporte, caja_reporte.js)
   F1 abre la ayuda (en la caja del día F1 es una forma de pago; aquí no). La pistola busca la guía leída.

   Eventos en window:
     escucha  ir-mes {mes}          (las flechas de la barra), cambiar-vista {vista} (Día | Mes), reporte-aplicado,
                                    movimiento-guardado, soportes-cambiados y sesion-renovada (vuelve a pedir el mes)
     dispara  mes-pedido {clave, nombre}   apenas se pide otro mes (la barra y el título cambian sin esperar)
              mes-cargado (detail: el mes)  cuando llega (la banda de mes cerrado)
   ===================================================================================================================== */
'use strict';

document.addEventListener('alpine:init', () => {
  const COLUMNAS = [
    { corto: 'lun', largo: 'lunes' }, { corto: 'mar', largo: 'martes' }, { corto: 'mié', largo: 'miércoles' },
    { corto: 'jue', largo: 'jueves' }, { corto: 'vie', largo: 'viernes' }, { corto: 'sáb', largo: 'sábado' },
    { corto: 'dom', largo: 'domingo' },
  ];
  const ESTADOS = { cerrada: 'Cerrada', abierta: 'Abierta', importada: 'Importada' };
  const NBSP = ' ';
  const ANIO_MINIMO = 2000, ANIO_MAXIMO = 2099;        // los de util.py: fuera de ahí el programa no acepta fechas

  /* «martes 10 de marzo» (sin el año) */
  const diaLargo = iso => fechaLarga(iso).replace(/ de \d{4}$/, '');
  /* «Martes 10 de marzo» */
  const diaTitulo = iso => { const t = diaLargo(iso); return t.charAt(0).toUpperCase() + t.slice(1); };
  /* «2, 3 y 9 de marzo» (todos del mismo mes) */
  const listaDias = dias => {
    const nums = dias.map(d => String(d.dia));
    const texto = nums.length > 1 ? nums.slice(0, -1).join(', ') + ' y ' + nums[nums.length - 1] : nums[0];
    return `${texto} de ${nombreMes(Number(dias[0].fecha.slice(5, 7)))}`;
  };
  /* La observación de un cuadre sin lo que el Excel agrega solo (importers/runner.py): «Importado de Excel: archivo
     (hoja …)» y «efectivo entregado según la planilla: N», que es el contado. Queda lo que anotó la planilla. */
  const notaDeCuadre = (obs, importado) => {
    const o = String(obs || '').trim();
    if (!importado || !o.startsWith('Importado de Excel')) return o;
    const resto = o.split(';').slice(1).map(s => s.trim())
      .filter(s => s && !/^efectivo entregado según la planilla:/i.test(s)).join('; ');
    return resto.charAt(0).toUpperCase() + resto.slice(1);
  };
  /* Dinero con signo: «+ $ 3.000», «− $ 2.000» */
  const conSigno = v => (v > 0 ? '+' + NBSP : '') + pesos(v);
  /* La frase con su punto final, sin repetirlo: un nombre («cerró Cajera N.») o una observación ya pueden traerlo
     (como util.con_punto; QA1-administradora-15) */
  const conPunto = t => (/[.…?!]$/.test(t) ? t : t + '.');
  /* Lo que cambió en una caja después de cerrarla (cambios_tras_cierre de /api/calendario), con las palabras de la
     banda de la caja del día y del pendiente de Inicio (calendario.frase_cambio): «al cerrar debía haber $ 54.000;
     con los cambios, $ 74.000». Si solo cambió la entrega del cierre, eso; al cajero sin «Informes y utilidad» no le
     llega la entrega: '' (la frase queda sin cifras). */
  const fraseCambio = c => {
    if (!c) return '';
    if (c.esperado_al_cerrar !== c.esperado_ahora) {
      return `al cerrar debía haber ${pesos(c.esperado_al_cerrar)}; con los cambios, ${pesos(c.esperado_ahora)}`;
    }
    const hay = v => v !== null && v !== undefined;
    return hay(c.entrega_al_cerrar) && hay(c.entrega_ahora)
      ? `la entrega del cierre era de ${pesos(c.entrega_al_cerrar)}; ahora es de ${pesos(c.entrega_ahora)}` : '';
  };
  /* La base cambió después del cierre (base_tras_cierre, QA1-cifras-02), con las palabras de la banda de la caja del
     día (calendario.frase_base): «la base se cerró con $ 50.000 y ahora es $ 70.000; con ella, cuadra» */
  const fraseBase = b => {
    if (!b) return '';
    const dif = b.diferencia_ahora;
    const queda = dif ? `${dif < 0 ? 'faltan' : 'sobran'} ${pesos(Math.abs(dif))}` : 'cuadra';
    return `la base se cerró con ${pesos(b.base_al_cerrar)} y ahora es ${pesos(b.base_ahora)}; con ella, ${queda}`;
  };
  /* Todo lo que cambió en una caja después de cerrarla: el día, su base o las dos cosas */
  const fraseDia = x => [fraseCambio(x.cambios_tras_cierre), fraseBase(x.base_tras_cierre)].filter(Boolean).join('; ');
  /* La caja se cerró y después cambió ella o su base (la caja del día dice «Cambió tras el cierre») */
  const cambioTrasCierre = x => x.estado === 'cerrada' && !!(x.cambios_tras_cierre || x.base_tras_cierre);
  /* El mes de hoy: 'AAAA-MM' */
  const mesDeHoy = () => hoyISO().slice(0, 7);
  /* El mes vecino de 'AAAA-MM' (paso -1 o 1); null si se sale de los años del programa */
  const vecino = (clave, paso) => {
    if (!/^\d{4}-\d{2}$/.test(String(clave || ''))) return null;
    const n = Number(clave.slice(0, 4)) * 12 + Number(clave.slice(5, 7)) - 1 + paso;
    const anio = Math.floor(n / 12);
    return anio >= ANIO_MINIMO && anio <= ANIO_MAXIMO ? `${anio}-${String(n % 12 + 1).padStart(2, '0')}` : null;
  };
  /* «febrero de 2026» */
  const nombreDe = clave => (clave ? `${nombreMes(Number(clave.slice(5, 7)))} de ${clave.slice(0, 4)}` : '');
  /* «Febrero de 2026» (como periodos.nombre_mes) */
  const nombreTitulo = clave => { const t = nombreDe(clave); return t.charAt(0).toUpperCase() + t.slice(1); };
  /* El mes que sigue, si ya llegó: los meses futuros no tienen nada que ver */
  const siguienteDe = clave => { const s = vecino(clave, 1); return s && s <= mesDeHoy() ? s : null; };

  /* ------------------------------------------------------------------------------------------------- la barra */
  Alpine.data('cajaMesBarra', () => ({
    clave: '',                 // el mes que se ve o se está pidiendo (lo cambia el evento mes-pedido)

    init() { this.clave = this.$el.dataset.mes || mesDeHoy(); },

    get anterior() { return vecino(this.clave, -1); },
    get siguiente() { return siguienteDe(this.clave); },
    get mesDeHoy() { return mesDeHoy(); },
    get esMesActual() { return this.clave === mesDeHoy(); },

    nombreDe(clave) { return nombreDe(clave); },

    ir(clave) {
      if (clave) window.dispatchEvent(new CustomEvent('ir-mes', { detail: { mes: clave } }));
    },
  }));

  /* ------------------------------------------------------------------------------------------------- la página */
  Alpine.data('cajaMes', () => ({
    clave: '',                 // mes que se muestra (o que se está pidiendo): 'AAAA-MM'
    datos: null,               // respuesta de /api/calendario
    carga: estadoCarga(),
    dif: null,                 // respuesta de /api/calendario/diferencias
    cargaDif: estadoCarga(),
    foco: '',                  // día que entra en el orden de Tab (roving tabindex)
    _pedido: '',               // día que se quiere elegir cuando llegue el mes
    _enfocar: false,           // poner el foco en el día al llegar el mes (se cambió de mes con el teclado)

    init() {
      const ds = this.$el.dataset;
      this.clave = ds.mes;
      this._pedido = ds.dia || '';
      this._enfocar = !!ds.dia && !ds.comparar;  // ?dia=: al volver de la caja de ese día, el foco sigue en él
      this.cargar().then(() => {
        if (ds.comparar) {               // ?comparar=AAAA-MM-DD (lo usa el pendiente «Comparar la caja…»)
          this._quitarDeLaDireccion('comparar');
          this.comparar(ds.comparar);
        }
      });
      alRecuperarFoco(() => this.recargar(), 60);
      cambioDeDia(() => this.recargar());
      Atajos.registrar({ tecla: 'F1', descripcion: 'Ayuda de esta pantalla', accion: () => abrirAyuda('caja') });
      // Aquí no se registran ventas: la pistola busca la guía leída, como en las demás pantallas
      LectorCodigo.escuchar(codigo => { Buscador.enfocar(codigo); });
    },

    // ------------------------------------------------------------------------------------------------- cargar
    async cargar() {
      const clave = this.clave;
      const [anio, mes] = clave.split('-').map(Number);
      const r = await this.carga.correr(() => api(`/api/calendario?anio=${anio}&mes=${mes}`, { unico: 'caja-mes' }));
      if (!r || r.clave !== this.clave) return;
      const otroMes = !this.datos || this.datos.clave !== r.clave;
      this.datos = r;
      document.title = `Caja del día · ${r.nombre} · ${document.title.split(' · ').pop()}`;
      if (otroMes || !this._dia(this.foco) || this._pedido) this._elegirFoco();
      window.dispatchEvent(new CustomEvent('mes-cargado', { detail: r }));
      if (this._enfocar) {
        this._enfocar = false;
        this.$nextTick(() => this._enfocarDia(this.foco));
      }
      if (otroMes) this.dif = null;
      if (r.ve_otros_dias) this.cargarDiferencias();
    },

    recargar() { return this.cargar(); },

    async cargarDiferencias() {
      const d = this.datos;
      if (!d) return;
      const hasta = d.hasta < d.hoy ? d.hasta : d.hoy;
      if (d.desde > hasta) {
        this.dif = { desde: d.desde, filas: [], por_cajero: [],
          totales: { cuadres: 0, con_diferencia: 0, faltantes: 0, sobrantes: 0, neto: 0 } };
        return;
      }
      const r = await this.cargaDif.correr(
        () => api(`/api/calendario/diferencias?desde=${d.desde}&hasta=${hasta}`, { unico: 'caja-mes-diferencias' }));
      if (r && this.datos && r.desde === this.datos.desde) this.dif = r;
    },

    /* Se ve el mes: el que se pidió, o el anterior mientras llega el nuevo (si no falló) */
    hayMes() { return !!this.datos && (this.datos.clave === this.clave || !this.carga.error); },

    // ------------------------------------------------------------------------------------------------ el mes
    get anterior() { return vecino(this.clave, -1); },
    get siguiente() { return siguienteDe(this.clave); },

    /* Un total del mes (null si no le corresponde verlo a esta persona) */
    t(campo) { return this.datos ? this.datos.totales[campo] : null; },

    nombreCorto() {
      if (!this.datos) return 'el mes';
      const nombre = nombreMes(this.datos.mes);
      return this.datos.anio === Number(hoyISO().slice(0, 4)) ? nombre : `${nombre} de ${this.datos.anio}`;
    },

    /* «1.234 guías en 26 días» */
    notaVendido() {
      const d = this.datos;
      if (!d) return '';
      const n = d.totales.dias_con_movimiento;
      if (!n) return 'Sin movimientos';
      return `${plural(d.totales.n_guias || 0, 'guía', 'guías')} en ${plural(n, 'día', 'días')}`;
    },

    notaCuadre() {
      const c = this.t('cuadres'), n = this.t('con_diferencia'), k = this.t('cambiadas') || 0;
      // Un día del Excel al que luego se le agregó una venta sale «Cerrada» sin cuadre: no decir «Sin cajas cerradas»
      if (!c) return this.t('cerradas') ? 'Ninguna caja se contó al cerrar' : 'Sin cajas cerradas';
      const cuantas = n ? `${n} de ${plural(c, 'caja', 'cajas')} con diferencia` : plural(c, 'caja cerrada', 'cajas cerradas');
      // Una caja que cambió después del cierre: no decir «sin diferencias» sin advertirlo (QA1-cajero-04)
      if (k) return `${cuantas}; ${k === 1 ? (c === 1 ? 'cambió' : '1 cambió') : `${numero(k)} cambiaron`} después del cierre`;
      return n ? cuantas : `${cuantas}, sin diferencias`;
    },

    irMes(clave) {
      if (!clave) return;
      if (clave === this.clave) {                       // ya se ve o ya se está pidiendo
        if (this.carga.error) this.cargar();
        return;
      }
      this.clave = clave;
      history.replaceState(history.state, '', `/caja/mes/${clave}`);
      window.dispatchEvent(new CustomEvent('mes-pedido', { detail: { clave, nombre: nombreTitulo(clave) } }));
      this.cargar();
    },

    cambiarVista(vista) {
      if (vista !== 'dia') return;
      const d = this._dia(this.foco);
      if (d && !d.es_futuro && this.puedeAbrir(d)) this.abrirDia(d);
      else location.href = '/caja';
    },

    // ------------------------------------------------------------------------------------------ la cuadrícula
    columnas() {
      return this.datos && this.datos.con_domingo ? COLUMNAS : COLUMNAS.slice(0, 6);
    },

    /* Semanas de lunes a sábado (o a domingo): [[día | null, …], …] */
    semanas() {
      const d = this.datos;
      if (!d) return [];
      const n = d.con_domingo ? 7 : 6;
      const filas = [];
      let fila = null;
      for (const x of d.dias) {
        if (x.dia_semana >= n) continue;                   // domingo sin movimientos en el mes: fuera
        if (!fila || x.dia_semana === 0 && fila.some(Boolean)) {
          if (fila) filas.push(fila);
          fila = new Array(n).fill(null);
        }
        fila[x.dia_semana] = x;
      }
      if (fila) filas.push(fila);
      return filas;
    },

    _dia(fecha) { return this.datos && fecha ? this.datos.dias.find(x => x.fecha === fecha) || null : null; },

    _visible(x) { return !!x && !x.es_futuro && (this.datos.con_domingo || x.dia_semana !== 6); },

    /* El día que entra en el orden de Tab: el pedido (?dia=), hoy, el último con movimiento o el primero */
    _elegirFoco() {
      const d = this.datos;
      const pedido = this._pedido;
      this._pedido = '';
      let f = pedido && pedido.slice(0, 7) === d.clave ? pedido : '';
      if (!f && this._dia(this.foco)) f = this.foco;
      if (!f && d.es_mes_actual) f = d.hoy;
      if (!f) {
        const con = d.dias.filter(x => x.estado);
        f = con.length ? con[con.length - 1].fecha : d.dias[0].fecha;
      }
      this.foco = this._cercano(f);
    },

    /* El día visible más cercano a `fecha` (los futuros y los domingos ocultos no reciben el foco) */
    _cercano(fecha) {
      const visibles = this.datos.dias.filter(x => this._visible(x));
      if (!visibles.length) return this.datos.dias[0].fecha;
      if (visibles.some(x => x.fecha === fecha)) return fecha;
      const antes = visibles.filter(x => x.fecha < fecha);
      return (antes.length ? antes[antes.length - 1] : visibles[0]).fecha;
    },

    /* El foco pasa al día en el acto si ya está pintado (una flecha tras otra, sin esperar a Alpine); si es de un
       mes que todavía se está pintando, apenas aparezca */
    _enfocarDia(fecha) {
      this.foco = fecha;
      const boton = () => this.$refs.tabla && this.$refs.tabla.querySelector(`button[data-fecha="${fecha}"]`);
      const b = boton();
      if (b) { b.focus(); return; }
      this.$nextTick(() => { const x = boton(); if (x) x.focus(); });
    },

    tecla(e) {
      const b = e.target.closest && e.target.closest('button[data-fecha]');
      if (!b || e.altKey || e.metaKey) return;
      const f = b.dataset.fecha;
      const pasos = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
      if (e.key in pasos && !e.ctrlKey && !e.shiftKey) {
        e.preventDefault();
        this._mover(f, pasos[e.key]);
      } else if ((e.key === 'Home' || e.key === 'End') && !e.shiftKey) {
        e.preventDefault();
        const visibles = this.datos.dias.filter(x => this._visible(x));
        if (visibles.length) this._enfocarDia((e.key === 'Home' ? visibles[0] : visibles[visibles.length - 1]).fecha);
      } else if ((e.key === 'PageUp' || e.key === 'PageDown') && !e.ctrlKey && !e.shiftKey) {
        e.preventDefault();
        const destino = e.key === 'PageUp' ? this.anterior : this.siguiente;
        if (!destino) return;
        const dia = Math.min(Number(f.slice(8, 10)), new Date(Number(destino.slice(0, 4)), Number(destino.slice(5, 7)), 0).getDate());
        this._pedido = `${destino}-${String(dia).padStart(2, '0')}`;
        this._enfocar = true;
        this.irMes(destino);
      } else if ((e.key === 'c' || e.key === 'C') && !e.ctrlKey && !e.shiftKey) {
        e.preventDefault();
        this.comparar(f);
      }
    },

    _mover(desde, paso) {
      let f = sumarDias(desde, paso);
      const domingoOculto = x => !this.datos.con_domingo && new Date(x + 'T12:00:00').getDay() === 0;
      if (Math.abs(paso) === 1 && domingoOculto(f)) f = sumarDias(f, paso);
      if (f.slice(0, 7) !== this.datos.clave) {          // al borde: el mes de al lado, en ese día
        const destino = f < this.datos.desde ? this.anterior : this.siguiente;
        if (!destino || f > hoyISO()) return;
        this._pedido = f;
        this._enfocar = true;
        this.irMes(destino);
        return;
      }
      const x = this._dia(f);
      if (!this._visible(x)) return;                       // un día que no ha llegado
      this._enfocarDia(f);
    },

    // ----------------------------------------------------------------------------------------------- un día
    urlDia(fecha) { return fecha === hoyISO() ? '/caja' : `/caja/${fecha}`; },

    /* F15, la misma regla que la caja del día (puede_ver_dia): el cajero sin «Movimientos de otros días» abre hoy y
       los días anteriores que siguen abiertos en un mes abierto */
    puedeAbrir(x) {
      const d = this.datos;
      return !!d && (d.ve_otros_dias || x.es_hoy || (!x.cerrado && !d.mes_cerrado));
    },

    _sinPermiso() {
      avisar('No tiene permiso para ver los movimientos de otros días', {
        tipo: 'info', detalle: 'Si lo necesita, pídale a la administradora que se lo habilite en Configuración.' });
    },

    abrirDia(x) {
      if (!x || x.es_futuro) return;
      if (!this.puedeAbrir(x)) { this._sinPermiso(); return; }
      // Con «Atrás» se vuelve a este mes con el foco en ese día
      history.replaceState(history.state, '', `/caja/mes/${this.clave}?dia=${x.fecha}`);
      location.href = this.urlDia(x.fecha);
    },

    comparar(fecha) {
      const x = this._dia(fecha);
      if (x && x.es_futuro) {
        avisar('Ese día todavía no llega', { tipo: 'info', detalle: 'Compare la caja de hoy o de un día anterior.' });
        return;
      }
      if (x && !this.puedeAbrir(x)) { this._sinPermiso(); return; }
      abrirComparacionReporte(fecha);
    },

    /* La palabra de la celda. «Cambió»: se cerró y después cambió (en la celda no cabe «Cambió tras el cierre» de la
       caja del día; lo dicen entero la leyenda y el texto del día) */
    textoEstado(x) {
      if (cambioTrasCierre(x)) return 'Cambió';
      return ESTADOS[x.estado] || '';
    },

    claseEstado(x) {
      if (cambioTrasCierre(x)) return 'alerta';                  // x.cambios_tras_cierre: como la caja del día
      if (x.estado === 'cerrada') return 'bien';
      if (x.estado === 'abierta') return x.es_hoy ? 'activo' : 'alerta';
      return 'neutro';
    },

    claseDia(x) {
      return { 'es-hoy': x.es_hoy, 'es-futuro': x.es_futuro, 'es-vacio': !x.estado && !x.es_futuro,
               'es-bloqueado': !x.es_futuro && !this.puedeAbrir(x) };
    },

    /* Marca «cerrada y sin comparar» (y el pendiente «Comparar…»): solo si la oficina ya compara, la caja se cerró en
       el programa y el mes sigue abierto. Los días que vinieron del Excel no se piden: son la historia de antes. */
    pideComparar(x) {
      const d = this.datos;
      return !!d && d.usa_comparacion && !d.mes_cerrado && x.comparacion === 'sin_comparar' && x.estado === 'cerrada';
    },

    /* «Cambió tras el cierre» en la leyenda solo si algún día del mes lo dice */
    hayCambios() { return !!this.datos && this.datos.dias.some(cambioTrasCierre); },

    /* La segunda línea de la leyenda (el reporte) solo si algún día del mes lleva una de esas marcas */
    hayMarcasDeReporte() {
      return !!this.datos && this.datos.dias.some(x => (x.comparacion && x.comparacion !== 'sin_comparar')
        || this.pideComparar(x));
    },

    _umbral() { return Math.max((this.datos && this.datos.aviso_diferencia) || 0, 1); },

    /* Color de una diferencia: faltante en rojo, sobrante en ámbar, menos que el aviso de Configuración en gris.
       `neto`: totales y acumulados (el color no depende del aviso). */
    claseDif(v, neto = false) {
      if (v === null || v === undefined || v === 0) return 'es-cero';
      if (!neto && Math.abs(v) < this._umbral()) return 'es-menor';
      return v < 0 ? 'es-faltante' : 'es-sobrante';
    },

    /* La diferencia del cuadre en la cuadrícula: solo si la hubo (el día que cuadró no lleva nada) */
    textoDif(x) { return x.diferencia ? conSigno(x.diferencia) : ''; },

    /* Lo que dice un día, completo: para el lector de pantalla (frases) y para el cursor (renglones) */
    descripcion(x, renglones = false) {
      const p = [diaTitulo(x.fecha) + (x.es_hoy ? ', hoy' : '')];
      if (x.es_futuro) {
        p.push('Todavía no llega');
      } else {
        if (x.estado === 'cerrada') {
          p.push('Caja cerrada' + (x.cerrado_por ? ` por ${x.cerrado_por}` : x.cuadre_importado ? ', cuadre importado de Excel' : ''));
          if (cambioTrasCierre(x)) {
            const f = fraseDia(x);
            p.push('Cambió después del cierre' + (f ? ': ' + f : ''));
          }
        } else if (x.estado === 'abierta') {
          p.push(x.es_hoy ? 'Caja abierta' : 'Caja abierta: falta cerrarla');
        } else if (x.estado === 'importada') {
          p.push('Importada de Excel');
        } else {
          p.push('Sin movimientos');
        }
        if (x.vendido) p.push(`Vendido ${pesos(x.vendido)}` + (x.n_guias ? ` en ${plural(x.n_guias, 'guía', 'guías')}` : ''));
        if (x.creditos) p.push(`A crédito ${pesos(x.creditos)}`);
        if (x.pagos_credito) p.push(`Pagos de créditos ${pesos(x.pagos_credito)}`);
        if (x.gastos) p.push(`Gastos ${pesos(x.gastos)}`);
        if (x.entregas) p.push(`Entregas ${pesos(x.entregas)}`);
        // El cuadre es el de cuando se cerró: si después cambió el día, se dice «Al cerrar» (QA1-cajero-04). Si cambió
        // la base, la diferencia ya es la de ahora y la frase de arriba la dice («con ella, cuadra»; QA1-cifras-02)
        const alCerrar = cambioTrasCierre(x);
        if (!x.base_tras_cierre) {
          if (x.diferencia === 0) p.push(alCerrar ? 'Al cerrar, el cuadre cuadró' : 'El cuadre cuadró');
          else if (x.diferencia < 0) p.push(`${alCerrar ? 'Al cerrar faltaron' : 'Faltaron'} ${pesos(-x.diferencia)} en el cuadre`);
          else if (x.diferencia > 0) p.push(`${alCerrar ? 'Al cerrar sobraron' : 'Sobraron'} ${pesos(x.diferencia)} en el cuadre`);
        }
        const nota = notaDeCuadre(x.observaciones, x.cuadre_importado);
        if (nota) p.push(`Observación: ${nota}`);
        if (x.n_soportes) p.push(plural(x.n_soportes, 'soporte del día', 'soportes del día'));
        if (x.comparacion === 'coincide') p.push('Coincide con el reporte de Certipostal');
        else if (x.comparacion === 'diferencias') {
          p.push(`${plural(x.diferencias_reporte, 'diferencia', 'diferencias')} con el reporte de Certipostal`);
        } else if (this.pideComparar(x)) p.push('Sin comparar con el reporte de Certipostal');
        if (!this.puedeAbrir(x)) p.push('No tiene permiso para abrir esta caja');
      }
      return renglones ? p.join('\n') : p.map(conPunto).join(' ');
    },

    // ------------------------------------------------------------------------------------ por hacer en el mes
    porHacer() {
      const d = this.datos;
      // Mes cerrado: nada se puede corregir (423) y «Por hacer» dice «No hay nada por revisar». Antes quedaban
      // «Revisar la comparación…» y «Revisar N cuadres…», que abrían cuadros donde no se puede cambiar nada.
      if (!d || d.mes_cerrado) return [];
      const dias = d.dias.filter(x => !x.es_futuro && this.puedeAbrir(x));
      const items = [];

      const abiertas = dias.filter(x => x.estado === 'abierta' && !x.es_hoy);
      if (abiertas.length === 1) {
        const x = abiertas[0];
        items.push({ clave: 'abiertas', punto: 'punto-alerta', titulo: `Cerrar la caja del ${diaLargo(x.fecha)}`,
          nota: `Quedó abierta con ${plural(x.n_movimientos, 'registro', 'registros')}` +
                (x.vendido ? ` y ${pesos(x.vendido)} vendido.` : '.'),
          boton: 'Abrir', accion: () => this.abrirDia(x) });
      } else if (abiertas.length) {
        items.push({ clave: 'abiertas', punto: 'punto-alerta', titulo: `Cerrar ${abiertas.length} cajas`,
          nota: `Quedaron abiertas: ${listaDias(abiertas)}. Empiece por la del ${diaLargo(abiertas[0].fecha)}.`,
          boton: 'Abrir', accion: () => this.abrirDia(abiertas[0]) });
      }

      // Cajas que cambiaron después del cierre: su caja lo explica y la administradora la reabre y la cierra de nuevo
      // (QA1-cajero-04; el mismo texto del pendiente de Inicio, pendientes_caja.caja_cambio_tras_cierre)
      const cambiadas = dias.filter(cambioTrasCierre);
      if (cambiadas.length === 1) {
        const x = cambiadas[0], f = fraseDia(x);
        items.push({ clave: 'cambios', punto: 'punto-alerta', titulo: `Revisar la caja del ${diaLargo(x.fecha)}`,
          nota: `Cambió después del cierre${f ? ': ' + f : ''}.`, boton: 'Abrir', accion: () => this.abrirDia(x) });
      } else if (cambiadas.length) {
        items.push({ clave: 'cambios', punto: 'punto-alerta',
          titulo: `Revisar ${cambiadas.length} cajas que cambiaron después del cierre`,
          nota: `Cambiaron: ${listaDias(cambiadas)}. Empiece por la del ${diaLargo(cambiadas[0].fecha)}.`,
          boton: 'Abrir', accion: () => this.abrirDia(cambiadas[0]) });
      }

      const umbral = this._umbral();
      const conDif = dias.filter(x => x.diferencia !== null && Math.abs(x.diferencia) >= umbral);
      if (conDif.length === 1) {
        const x = conDif[0];
        items.push({ clave: 'cuadre', punto: 'punto-error', titulo: `Revisar el cuadre del ${diaLargo(x.fecha)}`,
          nota: conPunto(`${x.diferencia < 0 ? 'Faltaron' : 'Sobraron'} ${pesos(Math.abs(x.diferencia))}` +
                         (x.cerrado_por ? `; cerró ${x.cerrado_por}` : '')),
          boton: 'Ver cuadre', accion: () => this.abrirDia(x) });
      } else if (conDif.length) {
        const falto = conDif.filter(x => x.diferencia < 0).reduce((s, x) => s - x.diferencia, 0);
        const sobro = conDif.filter(x => x.diferencia > 0).reduce((s, x) => s + x.diferencia, 0);
        const partes = [falto ? `faltaron ${pesos(falto)}` : '', sobro ? `sobraron ${pesos(sobro)}` : ''].filter(Boolean);
        const texto = partes.join(' y ');
        items.push({ clave: 'cuadres', punto: 'punto-error', titulo: `Revisar ${conDif.length} cuadres con diferencia`,
          nota: `${texto.charAt(0).toUpperCase() + texto.slice(1)}; el más reciente, el ${diaLargo(conDif[conDif.length - 1].fecha)}.`,
          boton: d.ve_otros_dias ? 'Ver la lista' : 'Ver cuadre',
          accion: () => (d.ve_otros_dias ? this.verDiferencias() : this.abrirDia(conDif[conDif.length - 1])) });
      }

      const conDifRep = dias.filter(x => x.comparacion === 'diferencias');
      if (conDifRep.length === 1) {
        const x = conDifRep[0];
        items.push({ clave: 'reporte', punto: 'punto-alerta', titulo: `Revisar la comparación del ${diaLargo(x.fecha)}`,
          nota: `${plural(x.diferencias_reporte, 'diferencia', 'diferencias')} con el reporte de Certipostal.`,
          boton: 'Revisar', accion: () => this.comparar(x.fecha) });
      } else if (conDifRep.length) {
        items.push({ clave: 'reporte', punto: 'punto-alerta',
          titulo: `Revisar ${conDifRep.length} comparaciones con el reporte`,
          nota: `Con diferencias: ${listaDias(conDifRep)}. Empiece por la del ${diaLargo(conDifRep[0].fecha)}.`,
          boton: 'Revisar', accion: () => this.comparar(conDifRep[0].fecha) });
      }

      if (d.usa_comparacion) {
        const sin = dias.filter(x => this.pideComparar(x));
        if (sin.length === 1) {
          const x = sin[0];
          items.push({ clave: 'comparar', punto: '', titulo: `Comparar la caja del ${diaLargo(x.fecha)} con el reporte`,
            nota: `Se cerró con ${plural(x.n_guias, 'guía', 'guías')} por ${pesos(x.vendido)}.`,
            boton: 'Comparar', accion: () => this.comparar(x.fecha) });
        } else if (sin.length) {
          items.push({ clave: 'comparar', punto: '', titulo: `Comparar ${sin.length} cajas con el reporte de Certipostal`,
            nota: `Sin comparar: ${listaDias(sin)}. Empiece por la del ${diaLargo(sin[0].fecha)}.`,
            boton: 'Comparar', accion: () => this.comparar(sin[0].fecha) });
        }
      }
      return items;
    },

    alDia() {
      const d = this.datos;
      if (!d) return { titulo: '', nota: '' };
      const t = d.totales;
      if (!t.dias_con_movimiento) {
        return { titulo: 'Este mes no tiene movimientos',
                 nota: d.es_mes_actual ? 'Lo que se registre en la caja aparece aquí, día por día.' : 'No hay nada por revisar.' };
      }
      const nombre = this.nombreCorto();
      const Nombre = nombre.charAt(0).toUpperCase() + nombre.slice(1);
      if (d.mes_cerrado) return { titulo: `${Nombre} está cerrado`, nota: 'No hay nada por revisar.' };
      if (t.importadas === t.dias_con_movimiento) {
        const n = t.dias_con_movimiento;
        return { titulo: `${Nombre} se importó de Excel`,
                 nota: (n === 1 ? 'El día con movimiento viene' : `Los ${numero(n)} días con movimiento vienen`)
                       + ' del Excel; no hay nada por revisar.' };
      }
      if (d.es_mes_actual && !t.cerradas) {
        return { titulo: 'Nada pendiente por ahora', nota: 'Las cajas de este mes aparecen aquí cuando se cierran.' };
      }
      // El cajero sin «Movimientos de otros días» no ve las cajas cerradas: no se le dice que cuadraron (la franja
      // puede decir «6 de 10 cajas con diferencia»)
      if (d.dias.some(x => !x.es_futuro && x.estado && !this.puedeAbrir(x))) {
        return { titulo: 'Nada pendiente en sus cajas',
                 nota: 'Las cajas cerradas de días anteriores las revisa la administradora.' };
      }
      // «coinciden con el reporte» solo si de verdad se compararon todas las que se piden (el cajero no ve todas)
      const todoComparado = d.usa_comparacion && t.comparadas > 0 && !t.con_diferencias_reporte
        && !d.dias.some(x => this.pideComparar(x));
      return { titulo: `${Nombre} está al día`,
               nota: todoComparado ? 'Las cajas cerradas cuadraron y coinciden con el reporte de Certipostal.'
                                   : 'Las cajas cerradas cuadraron: no hay diferencias por revisar.' };
    },

    verDiferencias() {
      const zona = this.$root.querySelector('.mes-hoja-cuadres');
      if (!zona) return;
      zona.scrollIntoView({ behavior: 'smooth', block: 'start' });
      const tabla = zona.querySelector('.mes-diferencias-tabla');
      if (tabla) setTimeout(() => tabla.focus({ preventScroll: true }), 350);
    },

    // ------------------------------------------------------------------------------------ diferencias de cuadre
    notaDiferencias() {
      if (!this.dif || !this.datos) return '';
      const n = this.dif.totales.cuadres;
      return n ? `${plural(n, 'caja cerrada', 'cajas cerradas')} en ${this.nombreCorto()}` : this.datos.nombre;
    },

    vacioDiferencias() {
      const n = this.dif ? this.dif.totales.cuadres : 0;
      // «Todavía» solo en el mes que corre: un mes pasado sin cuadres ya no los va a tener
      if (!n && this.datos && !this.datos.es_mes_actual) {
        return { titulo: 'Este mes no tuvo cuadres', nota: 'Ninguna caja de este mes se cerró con conteo.' };
      }
      if (!n) return { titulo: 'Todavía no hay cuadres este mes', nota: 'Aquí aparecen las cajas que se cierran con faltante o sobrante.' };
      // Cuadraron al cerrar, pero alguna cambió después: no decir «cuadraron» a secas (QA1-cajero-04)
      const k = this.t('cambiadas') || 0;
      if (k) {
        return { titulo: 'Ningún cuadre con diferencia',
                 nota: n === 1 ? 'La caja cerrada cuadró al cerrar, pero cambió después del cierre.'
                   : `Las ${numero(n)} cajas cerradas cuadraron al cerrar; ${k === 1 ? '1 cambió' : `${numero(k)} cambiaron`} después del cierre.` };
      }
      return { titulo: 'Ningún cuadre con diferencia',
               nota: n === 1 ? 'La caja cerrada cuadró.' : `Las ${numero(n)} cajas cerradas cuadraron.` };
    },

    notaFaltoSobro() {
      if (!this.dif) return '';
      const t = this.dif.totales;
      return `Faltó ${pesos(t.faltantes)} · sobró ${pesos(t.sobrantes)}`;
    },

    notaCajero(p) {
      return plural(p.cuadres, 'cuadre', 'cuadres')
        + (p.con_diferencia ? ` · ${p.con_diferencia} con diferencia` : ' · sin diferencias');
    },

    /* El resumen «Reporte de Certipostal» de la columna derecha: si la oficina compara o el mes tiene comparaciones */
    hayResumenReporte() { return !!this.datos && !!(this.datos.usa_comparacion || this.t('comparadas')); },

    /* La columna derecha de las diferencias, solo si tiene algo (sin cuadres ni comparaciones quedaba en blanco) */
    hayLado() { return !!(this.dif && this.dif.por_cajero.length) || this.hayResumenReporte(); },

    /* «Miércoles 13»: la tabla es de un solo mes, que ya dice la nota del encabezado */
    fechaTabla(fecha) {
      const t = diaLargo(fecha).replace(/ de \S+$/, '');
      return t.charAt(0).toUpperCase() + t.slice(1);
    },

    /* «Nota» de la tabla: en un cuadre del Excel, solo lo que anotó la planilla («Cerró» dice «Excel» y lleva la
       observación completa en el título) */
    observacionTabla(f) { return notaDeCuadre(f.observaciones, f.importado); },

    _quitarDeLaDireccion(clave) {
      const p = new URLSearchParams(location.search);
      if (!p.has(clave)) return;
      p.delete(clave);
      const q = p.toString();
      history.replaceState(history.state, '', location.pathname + (q ? '?' + q : '') + location.hash);
    },
  }));
});
