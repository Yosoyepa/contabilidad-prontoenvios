/* =====================================================================================================================
   Informes: Alpine.store('informe') y Alpine.data('informes') de app/templates/informes.html (guía: docs/INTERFAZ.md).

   Cinco vistas sobre el mismo periodo: Mes, Año, Comparar, Pagos por persona y Comprobantes. El store guarda la vista,
   el año, el mes, el alcance de «Pagos por persona» (del mes o del año) y los meses cerrados (GET /api/meses-cerrados).
   El encabezado y la banda de la plantilla están fuera del componente: leen el store y avisan con eventos
   (informe-excel, informe-imprimir, informe-documento, informe-entregas, informe-cerrar, informe-reabrir,
   informe-carpeta). Vista, año y mes van en la dirección (G15): /informes?vista=comparar&anio=2026&mes=3.

   Datos de cada vista. Lo ya traído se guarda (volver a una pestaña no lo pide otra vez) y una respuesta vieja no pisa
   una nueva (estadoCarga y pedidos únicos, FRO-07):
     Mes            GET /api/informes/mensual, y GET /api/gastos-fijos/mes (de Configuración: si no responde, el bloque
                    de gastos fijos no aparece)
     Año            GET /api/informes/anual
     Comparar       GET /api/informes/comparativo
     Pagos          GET /api/informes/beneficiarios (sin mes: el año)
     Comprobantes   GET /api/informes/comprobantes
   Se vuelven a pedir al volver a la ventana (alRecuperarFoco), al cambiar el día, cuando otra parte avisa
   movimiento-guardado y con «Reintentar».

   Cerrar el mes (F14, la administradora): la revisión de GET /api/informes/mensual/revision y
   POST /api/meses/{a}/{m}/cerrar {observaciones}. Reabrir: confirmar() con motivo obligatorio y
   POST /api/meses/{a}/{m}/reabrir {motivo}. Los dos disparan pendientes-cambiados. «Guardar la carpeta del mes»:
   descargar(/api/meses/{a}/{m}/paquete). El Excel del mes y el del año con descargar(); el informe del mes con
   imprimir() o verDocumento(); la relación de entregas con verDocumento().

   Gráficas (día por día del mes y mes a mes del año): SVG armado con createElementNS (x-for no sirve dentro de un SVG;
   nada de innerHTML ni de estilos en línea: las medidas van en atributos y el alto en informes.css). Una sola parada
   de Tab por gráfica: ← → recorren los puntos (Inicio, Fin, Re Pág y Av Pág también), la lectura de arriba dice las
   cifras y Enter o clic abre la caja de ese día o el informe de ese mes.
   ===================================================================================================================== */
'use strict';

(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const NBSP = ' ';
  const MENOS = '−';
  const SEP = NBSP + '· ';                  // « · » pegado a lo anterior: un renglón nunca empieza con «·»
  const GRACIA_DOBLE_CLIC = 600;            // ms después de abrir un diálogo en que un clic en el velo no lo cierra
  const VISTAS = ['mes', 'anio', 'comparar', 'personas', 'comprobantes'];
  const ANIO_MINIMO = 2000;
  const MESES_CORTOS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'];
  // Gráficas (px, como la de Inicio): barras de ARRIBA a BASE; marcas y rótulos debajo de BASE. El alto del <svg>
  // (262 px) está en informes.css.
  const ARRIBA = 18, ALTO = 216, BASE = ARRIBA + ALTO;

  /* ------------------------------------------------------------------------------------------- textos */
  function capital(s) {
    const t = String(s ?? '');
    return t ? t[0].toUpperCase() + t.slice(1) : '';
  }

  const dos = n => String(n).padStart(2, '0');
  const isoDe = (anio, mes, dia) => `${anio}-${dos(mes)}-${dos(dia)}`;
  const ultimoDia = (anio, mes) => new Date(anio, mes, 0).getDate();
  const anioDe = iso => Number(String(iso).slice(0, 4));
  const mesDe = iso => Number(String(iso).slice(5, 7));

  /* «3 de marzo» (sin el día de la semana ni el año) */
  function diaMes(iso) {
    const t = fechaLarga(iso);
    return t ? t.replace(/^\S+ /, '').replace(/ de \d{4}$/, '') : '';
  }

  /* «a», «a y b», «a, b y c» */
  function enumerar(lista) {
    const l = lista.filter(Boolean);
    return l.length < 2 ? (l[0] || '') : l.slice(0, -1).join(', ') + ' y ' + l[l.length - 1];
  }

  /* Variación como la del servidor (services/informes.texto_variacion): «+12,3 %», «−15,5 %», «0,0 %»; «—» si no hay
     con qué comparar */
  function textoVariacion(actual, base) {
    const a = Number(actual), b = Number(base);
    if (actual === null || actual === undefined || !Number.isFinite(a) || !b || !Number.isFinite(b)) return '—';
    const p = Math.round(((a - b) / Math.abs(b)) * 1000) / 10;
    if (p === 0) return '0,0' + NBSP + '%';
    const [entero, decimal] = Math.abs(p).toFixed(1).split('.');
    return (p > 0 ? '+' : MENOS) + entero.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + decimal + NBSP + '%';
  }

  /* 0.0646 → «6,5 %»; sin dato, «—» */
  function textoPorcentaje(parte) {
    if (parte === null || parte === undefined || !Number.isFinite(Number(parte))) return '—';
    return (Number(parte) * 100).toFixed(1).replace('.', ',') + NBSP + '%';
  }

  /* «+ $ 1.200.000», «− $ 5.000», «$ 0» */
  function conSigno(n) {
    const v = Math.round(Number(n) || 0);
    return v > 0 ? '+' + NBSP + pesos(v) : pesos(v);
  }

  /* La frase de la banda, como services/informes.banda_mes_cerrado: «Marzo de 2026 está cerrado desde el 3 de abril» */
  function bandaDe(e) {
    const nombre = `${capital(nombreMes(e.mes))} de ${e.anio}`;
    const f = String(e.cerrado_en || '').slice(0, 10);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(f)) return `${nombre} está cerrado`;
    const conAnio = anioDe(f) !== Number(e.anio) ? ` de ${anioDe(f)}` : '';
    return `${nombre} está cerrado desde el ${Number(f.slice(8, 10))} de ${nombreMes(mesDe(f))}${conAnio}`;
  }

  /* «junio, julio y agosto de 2026»; de dos años: «noviembre y diciembre de 2025 y enero de 2026» */
  function listaDeMeses(lista) {
    const meses = (lista || []).map(t => /^(\S+) de (\d{4})$/.exec(String(t))).filter(Boolean)
      .map(m => ({ nombre: m[1].toLowerCase(), anio: Number(m[2]) }));
    const orden = n => _MESES_ORDEN.indexOf(n);
    meses.sort((x, y) => x.anio - y.anio || orden(x.nombre) - orden(y.nombre));
    const grupos = [];
    for (const x of meses) {
      const g = grupos[grupos.length - 1];
      if (g && g.anio === x.anio) g.nombres.push(x.nombre);
      else grupos.push({ anio: x.anio, nombres: [x.nombre] });
    }
    return enumerar(grupos.map(g => `${enumerar(g.nombres)} de ${g.anio}`));
  }
  const _MESES_ORDEN = Array.from({ length: 12 }, (_, i) => nombreMes(i + 1));

  /* ------------------------------------------------------------------------------------------ gráfica */
  /* Escala con un paso redondo (1, 2, 2,5 o 5 por 10^k) y cinco rayas como mucho (la de Inicio) */
  function escala(maximo) {
    if (!(maximo > 0)) return { paso: 250000, rayas: 4, tope: 1000000 };
    const bruto = maximo / 5;
    const p10 = Math.pow(10, Math.floor(Math.log10(bruto)));
    const paso = [1, 2, 2.5, 5, 10].map(f => f * p10).find(p => p >= bruto);
    const rayas = Math.max(1, Math.ceil(maximo / paso));
    return { paso, rayas, tope: paso * rayas };
  }

  function nodo(tipo, atributos) {
    const el = document.createElementNS(NS, tipo);
    for (const [k, v] of Object.entries(atributos || {})) {
      if (v !== null && v !== undefined && v !== false) el.setAttribute(k, String(v));
    }
    return el;
  }

  const pct = n => n.toFixed(3) + '%';

  /* ------------------------------------------------------------------------------------------ store y componente */
  document.addEventListener('alpine:init', () => {
    // El store nace con lo de la dirección: el encabezado y la banda se pintan bien desde el primer momento
    const hoy = hoyISO();
    const anioHoy = anioDe(hoy), mesHoy = mesDe(hoy);
    const pedido = urlEstado.leer({ vista: 'mes', anio: anioHoy, mes: mesHoy, alcance: 'mes' });
    let anio = Math.trunc(pedido.anio), mes = Math.trunc(pedido.mes);
    if (!(anio >= ANIO_MINIMO && anio <= anioHoy)) { anio = anioHoy; mes = mesHoy; }   // un año que no sirve: el mes de hoy
    if (!(mes >= 1 && mes <= 12)) mes = mesHoy;
    if (anio === anioHoy && mes > mesHoy) mes = mesHoy;
    const nodoPagina = document.querySelector('.informe[data-admin]');

    Alpine.store('informe', {
      vista: VISTAS.includes(pedido.vista) ? pedido.vista : 'mes',
      anio,
      mes,
      alcance: pedido.alcance === 'anio' ? 'anio' : 'mes',
      cerrados: [],
      admin: nodoPagina ? nodoPagina.dataset.admin === 'si' : Sesion.esAdmin(),
      hoy,
      /* La vista es de un mes (no del año): selector de mes, banda, «Cerrar el mes», Excel del mes */
      get usaMes() { return this.vista !== 'anio' && !(this.vista === 'personas' && this.alcance === 'anio'); },
      get cerrado() {
        if (!this.usaMes) return null;
        return this.cerrados.find(x => x.anio === this.anio && x.mes === this.mes) || null;
      },
      get banda() { const c = this.cerrado; return c ? (c.banda || bandaDe(c)) : ''; },
      get bandaNota() {
        const c = this.cerrado;
        if (!c) return '';
        const partes = [c.cerrado_por_nombre ? `lo cerró ${c.cerrado_por_nombre}` : '', c.observaciones || ''];
        return partes.filter(Boolean).map(p => SEP + p).join('');
      },
      get titulo() { return `${capital(nombreMes(this.mes))} de ${this.anio}`; },
      get terminado() {
        const a = anioDe(this.hoy), m = mesDe(this.hoy);
        return this.anio < a || (this.anio === a && this.mes < m);
      },
      get puedeCerrar() { return this.admin && this.usaMes && this.terminado && !this.cerrado; },
    });

    Alpine.data('informes', () => {
      let raiz = null;          // el elemento del componente (fuera de lo reactivo: un nodo del DOM no se envuelve)
      let reloj = null;         // carga programada después de un cambio de vista, año, mes o alcance
      let abiertoCierreEn = -1e9;   // cuándo se abrió el diálogo «Cerrar el mes» (ver cerrarDialogoCierre)
      let ocupado = false;      // reabrir o guardar la carpeta ya en curso: un doble clic no lo repite

      return {
        admin: false,
        permisos: { movimientos: false, cartera: false },
        hoy: hoyISO(),
        carga: estadoCarga(),
        m: null, a: null, c: null, p: null, k: null, gf: null,
        claves: { mes: '', anio: '', comparar: '', personas: '', comprobantes: '' },
        listaAnios: [],
        elegido: { mes: 0, anio: 0 },        // punto elegido en cada gráfica
        encima: { mes: null, anio: null },   // punto bajo el cursor
        personaId: null,
        verComprobantes: 'todos',
        serieComprobantes: 'egreso',          // 'egreso' (comprobantes de gastos y entregas) o 'recibos' (de ventas)
        cierre: { abierto: false, observaciones: '', cargando: false, error: '', revision: null, enviando: false },

        init() {
          raiz = this.$el;
          this.admin = raiz.dataset.admin === 'si';
          this.permisos = { movimientos: raiz.dataset.movimientos === 'si', cartera: raiz.dataset.cartera === 'si' };
          const s = this.$store.informe;
          s.admin = this.admin;
          this.listaAnios = this.unirAnios([s.anio, anioDe(this.hoy)]);

          // Cada cambio de vista, año, mes o alcance: la dirección (sin llenar el historial) y la carga
          Alpine.effect(() => {
            this.normalizar(s);
            urlEstado.escribir({ vista: s.vista, anio: s.anio, mes: s.mes, alcance: s.vista === 'personas' ? s.alcance : '' },
              { vista: 'mes', alcance: 'mes' });
            clearTimeout(reloj);
            reloj = setTimeout(() => this.cargar(), 0);
          });

          api('/api/informes/anios', { sesion: false })
            .then(r => { if (Array.isArray(r)) this.listaAnios = this.unirAnios([...r, s.anio]); })
            .catch(() => { /* la lista queda con el año elegido y el actual */ });
          this.recargarCerrados();
          // Alt+← y Alt+→: el mes (en la vista del año, el año) anterior o siguiente, como los días en la caja
          Atajos.registrar({ tecla: 'Alt+ArrowLeft', descripcion: 'Mes o año anterior', accion: () => this.mover(-1) });
          Atajos.registrar({ tecla: 'Alt+ArrowRight', descripcion: 'Mes o año siguiente', accion: () => this.mover(1) });
          alRecuperarFoco(() => this.refrescar(), 60);
          cambioDeDia(nuevo => { this.hoy = nuevo; s.hoy = nuevo; this.refrescar(); });
          window.addEventListener('movimiento-guardado', () => this.refrescar());
        },

        /* ------------------------------------------------------------------------------------- periodo */
        get vista() { return this.$store.informe.vista; },

        normalizar(s) {
          const a = anioDe(this.hoy), m = mesDe(this.hoy);
          if (s.anio > a) s.anio = a;
          if (s.anio === a && s.mes > m) s.mes = m;
          if (!VISTAS.includes(s.vista)) s.vista = 'mes';
        },

        unirAnios(lista) {
          return [...new Set(lista.map(Number).filter(y => Number.isInteger(y) && y >= ANIO_MINIMO))].sort((x, y) => y - x);
        },

        get primerAnio() { return this.listaAnios.length ? Math.min(...this.listaAnios) : anioDe(this.hoy); },

        elegirVista(v) {
          if (VISTAS.includes(v)) this.$store.informe.vista = v;
        },

        /* Pestañas: ← → Inicio Fin cambian de vista (y el foco va con ellas) */
        teclaPestana(e) {
          const i = VISTAS.indexOf(this.vista);
          let j = null;
          if (e.key === 'ArrowRight') j = (i + 1) % VISTAS.length;
          else if (e.key === 'ArrowLeft') j = (i - 1 + VISTAS.length) % VISTAS.length;
          else if (e.key === 'Home') j = 0;
          else if (e.key === 'End') j = VISTAS.length - 1;
          if (j === null) return;
          e.preventDefault();
          this.elegirVista(VISTAS[j]);
          this.$nextTick(() => { const b = document.getElementById('pestana-' + VISTAS[j]); if (b) b.focus(); });
        },

        /* El mes (o el año, en las vistas del año) n pasos atrás o adelante */
        destino(n) {
          const s = this.$store.informe;
          if (!s.usaMes) return { anio: s.anio + n, mes: s.mes };
          const t = s.anio * 12 + (s.mes - 1) + n;
          return { anio: Math.floor(t / 12), mes: (t % 12) + 1 };
        },

        puedeMover(n) {
          const s = this.$store.informe;
          const d = this.destino(n);
          const aHoy = anioDe(this.hoy), mHoy = mesDe(this.hoy);
          if (d.anio < Math.max(ANIO_MINIMO, this.primerAnio)) return false;
          return s.usaMes ? d.anio * 12 + d.mes <= aHoy * 12 + mHoy : d.anio <= aHoy;
        },

        mover(n) {
          if (!this.puedeMover(n)) return;
          const s = this.$store.informe;
          const d = this.destino(n);
          s.anio = d.anio;
          if (s.usaMes) s.mes = d.mes;
        },

        textoPaso(n) {
          const s = this.$store.informe;
          if (!this.puedeMover(n)) {
            if (n > 0) return s.usaMes ? 'Este es el mes en curso' : 'Este es el año en curso';
            return 'No hay datos más antiguos';
          }
          const d = this.destino(n);
          if (!s.usaMes) return `${n > 0 ? 'Año siguiente' : 'Año anterior'}: ${d.anio}`;
          return `${n > 0 ? 'Mes siguiente' : 'Mes anterior'}: ${nombreMes(d.mes)} de ${d.anio}`;
        },

        /* El mismo texto con su tecla, como los días en la caja: «Mes anterior: febrero de 2026 (Alt+←)» */
        tituloPaso(n) {
          return this.puedeMover(n) ? `${this.textoPaso(n)} (Alt+${n > 0 ? '→' : '←'})` : this.textoPaso(n);
        },

        /* Un mes que todavía no llega (en la lista de meses) */
        futuro(mesN) {
          const s = this.$store.informe;
          const a = anioDe(this.hoy), m = mesDe(this.hoy);
          return s.anio > a || (s.anio === a && mesN > m);
        },

        get notaPeriodo() {
          const s = this.$store.informe;
          if (s.usaMes) {
            const fin = ultimoDia(s.anio, s.mes);
            const desde = isoDe(s.anio, s.mes, 1), hasta = isoDe(s.anio, s.mes, fin);
            if (this.hoy >= desde && this.hoy <= hasta) {
              const d = Number(this.hoy.slice(8, 10));
              return (d === 1 ? `El 1 de ${nombreMes(s.mes)}` : `Del 1 al ${d} de ${nombreMes(s.mes)}`) + ': el mes va en curso';
            }
            return `Del 1 al ${fin} de ${nombreMes(s.mes)} de ${s.anio}`;
          }
          if (s.anio === anioDe(this.hoy)) return `Del 1 de enero al ${diaMes(this.hoy)}: el año va en curso`;
          return `Del 1 de enero al 31 de diciembre de ${s.anio}`;
        },

        subir() {
          const p = document.getElementById('contenido');
          if (p && p.scrollTop > 0) p.scrollTop = 0;
        },

        /* ---------------------------------------------------------------------------------------- datos */
        claveDe(v) {
          const s = this.$store.informe;
          if (v === 'anio' || (v === 'personas' && s.alcance === 'anio')) return `${v}:${s.anio}`;
          return `${v}:${s.anio}-${s.mes}`;
        },

        datos(v) {
          return { mes: this.m, anio: this.a, comparar: this.c, personas: this.p, comprobantes: this.k }[v] || null;
        },

        /* Los datos de la vista son los del periodo elegido */
        listo(v) { return !!this.datos(v) && this.claves[v] === this.claveDe(v); },

        async cargar(forzar = false) {
          const v = this.vista, clave = this.claveDe(v);
          const guardado = !forzar && this.listo(v);
          // También lo guardado pasa por correr(): así una carga anterior que todavía no termina se descarta
          const r = await this.carga.correr(() => (guardado ? Promise.resolve(null) : this.pedir(v)));
          if (r === undefined) return;            // falló (la pantalla lo dice) o la reemplazó otra carga
          if (r !== null) this.poner(v, clave, r);
          this.$nextTick(() => this.dibujar());
        },

        async pedir(v) {
          const s = this.$store.informe;
          const q = `anio=${s.anio}&mes=${s.mes}`;
          const pedir = url => api(url, { unico: 'informe-datos' });
          if (v === 'mes') {
            const [datos, fijos] = await Promise.all([
              pedir(`/api/informes/mensual?${q}`),
              api(`/api/gastos-fijos/mes?${q}`, { unico: 'informe-fijos', sesion: false }).catch(() => null),
            ]);
            return { datos, fijos };
          }
          if (v === 'anio') return { datos: await pedir(`/api/informes/anual?anio=${s.anio}`) };
          if (v === 'comparar') return { datos: await pedir(`/api/informes/comparativo?${q}`) };
          if (v === 'personas') {
            return { datos: await pedir(`/api/informes/beneficiarios?anio=${s.anio}` + (s.alcance === 'anio' ? '' : `&mes=${s.mes}`)) };
          }
          return { datos: await pedir(`/api/informes/comprobantes?${q}`) };
        },

        poner(v, clave, r) {
          const d = r.datos;
          const mismo = this.claves[v] === clave;      // la misma vista otra vez (al volver a la ventana)
          if (v === 'mes') {
            this.m = d;
            const f = r.fijos;
            // Sin gastos fijos registrados, el bloque solo lo ve la administradora (para que los registre)
            this.gf = f && Array.isArray(f.items) && (f.items.length || this.admin) ? f : null;
            this.ponerCerrado(d.anio, d.mes, d.mes_cerrado);
          } else if (v === 'anio') this.a = d;
          else if (v === 'comparar') this.c = d;
          else if (v === 'personas') { this.p = d; this.ponerPersona(); }
          else {
            this.k = d;
            // Sin recibos de caja en el mes, el talonario es el de egreso; sin comprobantes de egreso, el de recibos
            if (!this.hayRecibos) this.serieComprobantes = 'egreso';
            else if (!d.items.length && !d.otros.length) this.serieComprobantes = 'recibos';
          }
          if (v === 'mes' || v === 'anio') {
            const n = this.serieDe(v).length;
            this.elegido[v] = mismo ? Math.min(this.elegido[v], Math.max(0, n - 1)) : this.puntoInicial(v);
            this.encima[v] = null;
          }
          this.claves[v] = clave;
        },

        /* Todo otra vez (al volver a la ventana, al cambiar el día, cuando se guarda un movimiento) */
        refrescar() {
          for (const v of VISTAS) this.claves[v] = '';
          this.recargarCerrados();
          return this.cargar(true);
        },

        async recargarCerrados() {
          try {
            const r = await api('/api/meses-cerrados', { sesion: false, unico: 'informe-cerrados' });
            if (Array.isArray(r)) this.$store.informe.cerrados = r;
          } catch (e) { /* dato de apoyo: el informe del mes también trae si el mes está cerrado */ }
        },

        ponerCerrado(anio, mes, estado) {
          const s = this.$store.informe;
          const otros = s.cerrados.filter(x => !(x.anio === anio && x.mes === mes));
          s.cerrados = estado ? [{ ...estado, banda: estado.banda || bandaDe(estado) }, ...otros] : otros;
        },

        /* ----------------------------------------------------------------------------- vacío y paneles */
        get sinDatos() {
          const v = this.vista;
          if (this.carga.error || !this.listo(v)) return false;
          if (v === 'mes') return !this.m.cobertura.con_datos;
          if (v === 'anio') return !this.a.meses.some(x => x.con_datos);
          if (v === 'comparar') return !this.c.columnas[0].con_datos;
          if (v === 'personas') return !this.p.total_gastos;
          return !this.k.items.length && !this.k.otros.length && !this.hayRecibos;
        },

        verPanel(v) { return this.vista === v && !!this.datos(v) && !this.carga.error && !this.sinDatos; },

        get vacioTitulo() {
          const s = this.$store.informe, v = this.vista;
          const mes = s.titulo, anio = String(s.anio);
          if (v === 'anio') return `${anio} no tiene movimientos`;
          if (v === 'personas') return `No hubo gastos en ${s.alcance === 'anio' ? anio : mes.toLowerCase()}`;
          if (v === 'comprobantes') return `Ningún movimiento de ${mes.toLowerCase()} tiene número de comprobante`;
          if (v === 'comparar') return `${mes} no tiene movimientos para comparar`;
          return this.m && this.m.cobertura.en_curso ? `${mes} todavía no tiene movimientos` : `${mes} no tiene movimientos`;
        },

        get vacioTexto() {
          const v = this.vista;
          const consejo = 'Al registrar un gasto o una entrega, escriba el número de su comprobante: aquí se revisa que no falte ninguno.';
          if (v === 'anio') return 'Elija otro año en la lista. Cada mes sale con lo vendido, los gastos y las entregas.';
          if (v === 'personas') return 'Aquí se ve a quién se le pagó cada gasto («Pagado a»), con el total por persona.';
          if (v === 'comprobantes') {
            const sin = this.k ? this.k.egresos_sin_comprobante : null;
            return sin && sin.n ? `${this.sinNumeroTexto(sin)} ${sin.n === 1 ? 'quedó' : 'quedaron'} sin número, por ${pesos(sin.total)}. ${consejo}`
              : consejo;
          }
          const enCurso = v === 'comparar' ? !!(this.c && this.c.en_curso) : !!(this.m && this.m.cobertura.en_curso);
          if (enCurso) return 'Lo que se registre este mes en la caja va apareciendo aquí. Para ver otro mes, use las flechas o la lista.';
          return 'Elija otro mes con las flechas o en la lista.';
        },

        /* ------------------------------------------------------------------------------- vista del mes */
        capital(s) { return capital(s); },
        textoVariacion(a, b) { return textoVariacion(a, b); },

        hastaDe(m) { return m.hasta > this.hoy ? this.hoy : m.hasta; },

        urlMovimientos(params) {
          if (!this.permisos.movimientos) return null;
          const q = new URLSearchParams();
          for (const [k, v] of Object.entries(params)) if (v !== null && v !== undefined && v !== '') q.set(k, v);
          return '/movimientos?' + q.toString();
        },

        get estadoDelMes() {
          const m = this.m;
          if (!m) return { clase: '', texto: '' };
          if (this.$store.informe.cerrados.some(x => x.anio === m.anio && x.mes === m.mes)) return { clase: 'estado-bien', texto: 'Cerrado' };
          if (m.cobertura.en_curso) return { clase: 'estado-activo', texto: 'En curso' };
          return { clase: 'estado-alerta', texto: 'Sin cerrar' };
        },

        /* Solo si al mes le faltan días con datos (por ejemplo, importado hasta el 15) */
        notaCobertura(m) {
          return m.cobertura.incompleto ? `${m.cobertura.nota}: el mes está incompleto` : '';
        },

        /* «al 31 de marzo»; si el mes va en curso, «a hoy» */
        alCierre(m) { return m.cobertura.en_curso ? 'a hoy' : 'al ' + diaMes(m.hasta); },

        /* Cartera al cierre: «3 créditos · el más antiguo, del 02/03/2026» (un cliente, «otros» o «Sin cliente») */
        notaCartera(c) {
          return plural(c.creditos, 'crédito', 'créditos') + (c.creditos > 1 ? `${SEP}el más antiguo, del ` : `${SEP}del `)
            + fechaCorta(c.desde);
        },

        /* La lista corta de la cartera (cartera_resumen); sin «Cartera completa» (F15) llega null: solo el total */
        get carteraCorta() {
          const r = this.m ? this.m.cartera_resumen : null;
          return r || { clientes: [], otros: null, sin_cliente: null, n_clientes: 0 };
        },

        get textoOtrosClientes() {
          const o = this.carteraCorta.otros;
          return o ? `Otros ${plural(o.n, 'cliente', 'clientes')}` : '';
        },

        /* «703 créditos · 36 clientes» («Sin cliente» no es un cliente: va en su propio renglón) */
        get notaTotalCartera() {
          const m = this.m;
          if (!m) return '';
          const n = this.carteraCorta.n_clientes;
          return plural(m.cartera_al_cierre.creditos, 'crédito', 'créditos') + (n ? SEP + plural(n, 'cliente', 'clientes') : '');
        },

        /* «+12 % frente a febrero» (en la franja, en números enteros); si el mes va en curso, frente a los mismos días */
        frenteA(m, actual, base) {
          // un mes anterior con solo créditos (sin su libro) no sirve de base: Comparar tampoco lo usa
          if (!base || m.comparacion.solo_creditos) return '';
          const p = Math.round(((actual - base) / Math.abs(base)) * 100);
          const quien = m.comparacion.mismos_dias ? 'igual corte' : nombreMes(m.comparacion.mes);
          if (!p) return `sin cambio frente a ${quien}`;
          return `${p > 0 ? '+' : MENOS}${numero(Math.abs(p))}${NBSP}% frente a ${quien}`;
        },

        notaVendido(m) {
          const t = m.comparacion.totales || {};
          return this.frenteA(m, m.vendido, (t.ventas || 0) + (t.creditos || 0)) || 'de contado y a crédito';
        },

        notaUtilidad(m) {
          return this.frenteA(m, m.totales.neto, (m.comparacion.totales || {}).neto) || 'recibido menos gastos';
        },

        notaCredito(m) {
          const sin = m.creditos_sin_pagar.valor;
          if (!m.totales.creditos) return 'ninguno este mes';
          if (!sin) return 'ya está todo pagado';
          return `${pesos(sin)} sin pagar`;
        },

        notaComparacion(m) {
          const c = m.comparacion;
          if (c.incompleto) {
            return `${capital(c.rotulo)} tiene datos incompletos (${String(c.nota).replace(/^mes incompleto: /, '')}): la variación puede engañar.`;
          }
          if (c.nota === 'sin datos') return `${capital(c.rotulo)} no tiene movimientos: no hay con qué comparar.`;
          return '';
        },

        /* El estado del mes como documento: lo recibido menos los gastos, menos las entregas; aparte, lo vendido a crédito */
        get filasEstado() {
          const m = this.m;
          if (!m) return [];
          const t = m.totales, p = m.comparacion.totales || {};
          const url = tipo => this.urlMovimientos({ tipo, desde: m.desde, hasta: this.hastaDe(m) });
          const fila = (clave, op, texto, extra = {}) => ({ clave, op, texto, este: t[clave], antes: p[clave], ...extra });
          return [
            fila('ventas', '', 'Ventas de contado'),
            fila('recaudos', '+', 'Pagos de créditos'),
            fila('ingresos', '=', 'Total recibido', { clase: 'fila-subtotal', url: url('ingreso') }),
            fila('gastos', MENOS, 'Gastos del negocio', { url: url('gasto') }),
            fila('neto', '=', 'Utilidad', { clase: 'fila-subtotal' }),
            fila('retiros', MENOS, 'Entregas a la propietaria', { url: url('entrega') }),
            fila('flujo', '=', 'Queda en el negocio', { clase: 'fila-total' }),
            fila('creditos', '', 'Vendido a crédito', { clase: 'aparte', url: url('credito'), nota: 'no es dinero hasta que el cliente paga' }),
          ];
        },

        urlCategoria(c) {
          const m = this.m;
          return m && c.id ? this.urlMovimientos({ tipo: 'gasto', categoria_id: c.id, desde: m.desde, hasta: this.hastaDe(m) }) : null;
        },

        urlVentas(c) {
          const m = this.m;
          return m && c.id ? this.urlMovimientos({ categoria_id: c.id, desde: m.desde, hasta: this.hastaDe(m) }) : null;
        },

        notaCategoria(c) {
          const total = this.m ? this.m.totales.gastos : 0;
          return total ? `${textoPorcentaje(c.valor / total)} de los gastos` : '';
        },

        /* La caja de un día: hoy siempre; otro día con movimientos, si la persona ve los movimientos de otros días */
        navegableDia(fecha, hay = true) { return fecha === this.hoy || (hay && fecha < this.hoy && this.permisos.movimientos); },
        enlaceDia(fecha) { return fecha === this.hoy ? '/caja' : '/caja/' + fecha; },

        nombreDia(iso) {
          const t = capital(fechaLarga(iso).replace(/ de \d{4}$/, ''));
          return iso === this.hoy ? t + ', hoy' : t;
        },

        /* Todos los días del mes (los que no tienen movimientos, en cero) */
        get serieMes() {
          const m = this.m;
          if (!m) return [];
          const ultimo = Number(m.hasta.slice(8, 10));
          const por = new Map(m.dias.map(d => [d.fecha, d]));
          const base = m.desde.slice(0, 8);
          const lista = [];
          for (let d = 1; d <= ultimo; d++) {
            const fecha = base + dos(d);
            const x = por.get(fecha);
            lista.push({ fecha, dia: d, vendido: x ? x.vendido : 0, gastos: x ? x.gastos : 0, hay: !!x,
              futuro: fecha > this.hoy, actual: fecha === this.hoy });
          }
          return lista;
        },

        get lecturaMes() {
          const x = this.serieMes[this.encima.mes ?? this.elegido.mes];
          if (!x) return { titulo: '', sin: true, futuro: false, v: 0, g: 0 };
          return { titulo: this.nombreDia(x.fecha), sin: !x.hay, futuro: x.futuro, v: x.vendido, g: x.gastos };
        },

        /* Gastos fijos del mes (F10, contrato de Configuración) */
        notaFijo(g) {
          if (g.estado === 'no_aplica') return 'no toca este mes';
          return `día ${g.dia}${SEP}cerca de ${pesos(g.valor_aprox)}`;
        },
        claseFijo(g) {
          if (g.estado === 'pagado') return 'estado-bien';
          if (g.estado === 'vencido') return 'estado-alerta';
          return '';
        },
        textoFijo(g) {
          if (g.estado === 'pagado' && g.pagado) return `Pagado el ${fechaBreve(g.pagado.fecha)}${SEP}${pesos(g.pagado.valor)}`;
          if (g.estado === 'vencido') {
            return this.m && this.m.cobertura.en_curso && g.dias_atraso
              ? `Vencido hace ${plural(g.dias_atraso, 'día', 'días')}` : 'No se pagó';
          }
          if (g.estado === 'pendiente') return g.vence ? `Vence el ${fechaBreve(g.vence)}` : 'Pendiente';
          return 'No aplica';
        },

        /* --------------------------------------------------------------------------------- vista del año */
        get serieAnio() {
          const a = this.a;
          if (!a) return [];
          const aHoy = anioDe(this.hoy), mHoy = mesDe(this.hoy);
          // libro: false en un mes ya pasado con solo créditos (sin el libro del mes): de él solo vale lo vendido a crédito
          return a.meses.map(x => ({ mes: x.mes, nombre: x.nombre, vendido: x.vendido, gastos: x.gastos, hay: x.con_datos,
            libro: x.con_libro !== false || !x.con_datos,
            futuro: a.anio > aHoy || (a.anio === aHoy && x.mes > mHoy), actual: a.anio === aHoy && x.mes === mHoy }));
        },

        get notaAnio() {
          const a = this.a;
          if (!a) return '';
          const n = a.meses.filter(x => x.con_datos).length;
          const meses = plural(n, 'mes con movimientos', 'meses con movimientos');
          return a.anio === anioDe(this.hoy) ? `va en curso${SEP}${meses}` : meses;
        },

        get lecturaAnio() {
          const x = this.serieAnio[this.encima.anio ?? this.elegido.anio];
          if (!x) return { titulo: '', sin: true, futuro: false, libro: true, v: 0, g: 0 };
          return { titulo: `${capital(x.nombre)} de ${this.a.anio}` + (x.actual ? ', en curso' : ''), sin: !x.hay,
            futuro: x.futuro, libro: x.libro, v: x.vendido, g: x.gastos };
        },

        abrirMes(mes) {
          const s = this.$store.informe;
          if (this.a) s.anio = this.a.anio;
          s.mes = mes;
          s.vista = 'mes';
          this.subir();
        },

        /* -------------------------------------------------------------------------------------- gráficas */
        serieDe(tipo) { return tipo === 'mes' ? this.serieMes : this.serieAnio; },

        /* Hoy (o el mes en curso) si ya tiene movimientos; si no, el último que los tenga; si ninguno, hoy */
        puntoInicial(tipo) {
          const serie = this.serieDe(tipo);
          let i = serie.findIndex(x => x.actual && x.hay);
          if (i < 0) for (let j = serie.length - 1; j >= 0; j--) if (serie[j].hay) { i = j; break; }
          if (i < 0) i = serie.findIndex(x => x.actual);
          return Math.max(0, i);
        },

        etiquetaPunto(tipo, x) {
          const nombre = tipo === 'mes' ? this.nombreDia(x.fecha) : `${capital(x.nombre)} de ${this.a ? this.a.anio : ''}`;
          if (x.futuro) return `${nombre}: todavía no ha llegado`;
          if (!x.hay) return `${nombre}: sin movimientos`;
          if (x.libro === false) return `${nombre}: vendido a crédito ${pesos(x.vendido)}, sin el libro del mes`;
          return `${nombre}: vendido ${pesos(x.vendido)}, gastos ${pesos(x.gastos)}`;
        },

        maximo(serie) {
          let i = -1, v = 0;
          serie.forEach((x, j) => { if ((x.vendido || 0) > v) { v = x.vendido; i = j; } });
          return { i, v };
        },

        etiquetaGrafica(tipo) {
          const serie = this.serieDe(tipo);
          const { i, v } = this.maximo(serie);
          if (tipo === 'mes') {
            let t = `Vendido y gastos del negocio por día, ${this.m ? this.m.titulo.toLowerCase() : ''}.`;
            if (i >= 0) t += ` El día de más venta fue el ${diaMes(serie[i].fecha)}, con ${pesos(v)}.`;
            return t + (this.permisos.movimientos ? ' Las flechas recorren los días y Enter abre la caja del día.'
              : ' Las flechas recorren los días.');
          }
          let t = `Vendido y gastos del negocio por mes, ${this.a ? this.a.anio : ''}.`;
          if (i >= 0) t += ` El mes de más venta fue ${serie[i].nombre}, con ${pesos(v)}.`;
          return t + ' Las flechas recorren los meses y Enter abre el informe del mes.';
        },

        elegirPunto(tipo, i, enfocar) {
          const n = this.serieDe(tipo).length;
          if (!n) return;
          this.elegido[tipo] = Math.max(0, Math.min(n - 1, i));
          this.encima[tipo] = null;
          this.marcarElegido(tipo);
          if (enfocar) {
            const svg = raiz && raiz.querySelector(`svg[data-grafica="${tipo}"]`);
            const g = svg && svg.querySelectorAll('g.dia')[this.elegido[tipo]];
            if (g) g.focus();
          }
        },

        abrirPunto(tipo, i) {
          const x = this.serieDe(tipo)[i];
          if (!x) return;
          if (tipo === 'mes') {
            if (this.navegableDia(x.fecha, x.hay)) location.assign(this.enlaceDia(x.fecha));
          } else if (x.hay) this.abrirMes(x.mes);
        },

        marcarElegido(tipo) {
          const svg = raiz && raiz.querySelector(`svg[data-grafica="${tipo}"]`);
          if (!svg) return;
          svg.querySelectorAll('g.dia').forEach((g, i) => {
            g.classList.toggle('es-elegido', i === this.elegido[tipo]);
            g.setAttribute('tabindex', i === this.elegido[tipo] ? '0' : '-1');
          });
        },

        teclaGrafica(tipo, e) {
          const n = this.serieDe(tipo).length;
          if (!n || e.altKey || e.ctrlKey || e.metaKey) return;
          const semana = tipo === 'mes' ? 7 : 3;
          const saltos = { ArrowLeft: -1, ArrowRight: 1, PageUp: -semana, PageDown: semana };
          let i = this.elegido[tipo];
          if (e.key in saltos) i += saltos[e.key];
          else if (e.key === 'Home') i = 0;
          else if (e.key === 'End') i = n - 1;
          else if (e.key === 'Enter') { e.preventDefault(); this.abrirPunto(tipo, this.elegido[tipo]); return; }
          else return;
          e.preventDefault();
          this.elegirPunto(tipo, i, true);
        },

        dibujar() {
          this.dibujarGrafica('mes');
          this.dibujarGrafica('anio');
        },

        /* Dibuja una gráfica (ver el comentario del principio). Ancho en %, alto en px: se acomoda sola al ancho. */
        dibujarGrafica(tipo) {
          if (!raiz) return;
          const svg = raiz.querySelector(`svg[data-grafica="${tipo}"]`);
          const eje = raiz.querySelector(`svg[data-eje="${tipo}"]`);
          if (!svg || !eje) return;
          svg.replaceChildren();
          eje.replaceChildren();
          const serie = this.serieDe(tipo), n = serie.length;
          if (!n) return;
          const e = escala(Math.max(0, ...serie.map(x => Math.max(x.vendido || 0, x.gastos || 0))));
          const alto = v => (v > 0 ? Math.max(2, (v / e.tope) * ALTO) : 0);
          const ancho = 100 / n;

          // Lo que todavía no llega (el resto del mes o del año en curso), en el tono del lienzo
          const primeroFuturo = serie.findIndex(x => x.futuro);
          if (primeroFuturo >= 0) {
            svg.append(nodo('rect', { class: 'futuro', x: pct(primeroFuturo * ancho), y: ARRIBA - 4,
              width: pct((n - primeroFuturo) * ancho), height: ALTO + 4 }));
          }

          // Rejilla y eje: una raya por paso, con su valor a la izquierda
          for (let k = 0; k <= e.rayas; k++) {
            const y = BASE - (k * ALTO) / e.rayas;
            if (k) svg.append(nodo('line', { class: 'rejilla', x1: 0, x2: '100%', y1: (y + 0.5).toFixed(1), y2: (y + 0.5).toFixed(1) }));
            const t = nodo('text', { x: '100%', y: (y + 4).toFixed(1), 'text-anchor': 'end' });
            t.textContent = numero(k * e.paso);
            eje.append(t);
          }

          // Barras: vendido y gastos lado a lado en cada punto, con la base cuadrada (se recorta)
          const barra = ancho * 0.285, margen = ancho * 0.185, hueco = ancho * 0.06;
          const zona = nodo('svg', { x: 0, y: ARRIBA, width: '100%', height: ALTO, overflow: 'hidden' });
          serie.forEach((x, i) => {
            const x0 = i * ancho + margen;
            const hv = alto(x.vendido), hg = alto(x.gastos);
            if (hv) zona.append(nodo('rect', { class: 'b-ventas', x: pct(x0), y: (ALTO - hv).toFixed(1), width: pct(barra), height: (hv + 3).toFixed(1), rx: 2 }));
            if (hg) zona.append(nodo('rect', { class: 'b-gastos', x: pct(x0 + barra + hueco), y: (ALTO - hg).toFixed(1), width: pct(barra), height: (hg + 3).toFixed(1), rx: 2 }));
          });
          svg.append(zona);
          svg.append(nodo('line', { class: 'base', x1: 0, x2: '100%', y1: BASE + 0.5, y2: BASE + 0.5 }));

          // Rótulos de abajo: el mes, los días 1, 5, 10, 15, 20, 25 y el último; el año, sus doce meses
          const rotulos = tipo === 'mes'
            ? [...new Set([1, 5, 10, 15, 20, 25, n])].map(d => [d - 1, d === 1 ? `1 ${MESES_CORTOS[this.m.mes - 1]}` : String(d)])
            : serie.map((x, i) => [i, MESES_CORTOS[i]]);
          for (const [i, texto] of rotulos) {
            const cx = pct((i + 0.5) * ancho);
            svg.append(nodo('line', { class: 'marca', x1: cx, x2: cx, y1: BASE + 1, y2: BASE + 5 }));
            const t = nodo('text', { x: cx, y: BASE + 20, 'text-anchor': 'middle', class: serie[i].actual ? 'hoy' : null });
            t.textContent = texto;
            svg.append(t);
          }

          // Una sola etiqueta directa: el punto de más venta, encima de su barra
          const { i: iMax, v: vMax } = this.maximo(serie);
          if (iMax >= 0) {
            const centro = (iMax + 0.5) * ancho;
            const ancla = centro > 92 ? 'end' : centro < 8 ? 'start' : 'middle';
            const xt = ancla === 'end' ? (iMax + 1) * ancho : ancla === 'start' ? iMax * ancho : centro;
            const t = nodo('text', { class: 'directo', x: pct(xt), y: (ARRIBA + ALTO - alto(vMax) - 6).toFixed(1), 'text-anchor': ancla });
            t.textContent = pesos(vMax);
            svg.append(t);
          }

          // Zonas de cada punto: lectura bajo el cursor o con el foco; clic o Enter abre su caja o su mes
          serie.forEach((x, i) => {
            const navega = tipo === 'mes' ? this.navegableDia(x.fecha, x.hay) : x.hay;
            const g = nodo('g', {
              class: 'dia' + (x.hay ? '' : ' sin') + (x.futuro ? ' es-futuro' : '') + (navega ? ' es-navegable' : ''),
              tabindex: i === this.elegido[tipo] ? 0 : -1,
              role: navega ? 'link' : 'img',
              'aria-label': this.etiquetaPunto(tipo, x),
            });
            g.append(nodo('rect', { class: 'zona', x: pct(i * ancho), y: ARRIBA - 4, width: pct(ancho), height: ALTO + 4 }));
            g.addEventListener('mouseenter', () => { this.encima[tipo] = i; });
            g.addEventListener('focus', () => { if (this.elegido[tipo] !== i) this.elegirPunto(tipo, i, false); });
            g.addEventListener('click', () => { this.elegirPunto(tipo, i, false); this.abrirPunto(tipo, i); });
            svg.append(g);
          });
          this.marcarElegido(tipo);
        },

        /* ------------------------------------------------------------------------------------ comparar */
        valorComparado(f, v) {
          if (v === null || v === undefined) return '—';
          if (f.formato === 'pesos') return pesos(v);
          if (f.formato === 'porcentaje') return textoPorcentaje(v);
          return numero(v);
        },

        /* Este mes frente a otra columna: «+ $ 1.200.000 · +12,3 %»; en una parte, «+2,1 puntos» */
        diferencia(f, este, otro) {
          if (este === null || este === undefined || otro === null || otro === undefined) return '';
          if (f.formato === 'porcentaje') {
            const d = Math.round((este - otro) * 1000) / 10;
            if (!d) return 'igual';
            return (d > 0 ? '+' : MENOS) + Math.abs(d).toFixed(1).replace('.', ',') + (Math.abs(d) === 1 ? ' punto' : ' puntos');
          }
          const dif = Math.round(este - otro);
          if (!dif) return 'igual';
          const cifra = f.formato === 'pesos' ? conSigno(dif) : (dif > 0 ? '+' : MENOS) + numero(Math.abs(dif));
          const v = textoVariacion(este, otro);
          return v === '—' ? cifra : cifra + SEP + v;
        },

        listaDeMeses(lista) { return listaDeMeses(lista); },
        porcentaje(x) { return textoPorcentaje(x); },
        conSigno(n) { return conSigno(n); },

        /* ------------------------------------------------------------------------------ pagos por persona */
        idsPersonas() {
          const p = this.p;
          if (!p) return [];
          const ids = p.personas.map(x => x.tercero_id);
          if (p.sin_beneficiario.n) ids.push('sin');
          return ids;
        },

        ponerPersona() {
          const ids = this.idsPersonas();
          if (!ids.includes(this.personaId)) this.personaId = ids.length ? ids[0] : null;
        },

        elegirPersona(id) { this.personaId = id; },

        moverPersona(paso) {
          const ids = this.idsPersonas();
          if (!ids.length) return;
          const i = ids.indexOf(this.personaId);
          const j = Math.max(0, Math.min(ids.length - 1, i < 0 ? 0 : i + paso));
          this.personaId = ids[j];
          this.$nextTick(() => {
            const b = raiz && raiz.querySelector(`.informe-fila-boton[data-persona="${ids[j]}"]`);
            if (b) b.focus();
          });
        },

        get personaElegida() {
          const p = this.p;
          if (!p || this.personaId === null) return null;
          if (this.personaId === 'sin') return p.sin_beneficiario.n ? { sin: true } : null;
          return p.personas.find(x => x.tercero_id === this.personaId) || null;
        },

        /* «En qué» de los gastos sin «Pagado a»: sus categorías, de la de más valor a la de menos */
        get categoriasSin() {
          return this.p ? this.p.sin_beneficiario_por_categoria.map(x => x.categoria).join(', ') : '';
        },

        get periodoPersonas() {
          const p = this.p;
          if (!p) return '';
          return p.mes ? `en ${nombreMes(p.mes)} de ${p.anio}` : `en ${p.anio}`;
        },

        get notaPersonas() {
          const p = this.p;
          if (!p) return '';
          if (!p.personas.length) return 'ningún gasto dice a quién se le pagó';
          return `${plural(p.personas.length, 'persona', 'personas')}${SEP}${pesos(p.total_con_beneficiario)} de ${pesos(p.total_gastos)} en gastos`;
        },

        notaPago(d) {
          return [d.descripcion ? d.categoria : '', d.cuenta, d.comprobante ? `comprobante ${d.comprobante}` : '']
            .filter(Boolean).join(SEP);
        },

        urlPersona(persona) {
          const p = this.p;
          return p ? this.urlMovimientos({ tipo: 'gasto', tercero_id: persona.tercero_id, desde: p.desde, hasta: p.hasta }) : null;
        },

        /* ---------------------------------------------------------------------------------- comprobantes */
        /* Dos talonarios con números que se cruzan: los comprobantes (gastos y entregas) y los recibos (ventas). Cada
           uno con su consecutivo; `ks` es el que se ve. */
        get hayRecibos() {
          const r = this.k ? this.k.recibos : null;
          return !!r && !!(r.items.length || r.otros.length);
        },

        get ks() {
          const k = this.k;
          if (!k) return null;
          return this.serieComprobantes === 'recibos' && k.recibos ? k.recibos : k;
        },

        get tituloComprobantes() {
          const k = this.k;
          if (!k) return '';
          return (this.serieComprobantes === 'recibos' ? 'Recibos de ' : 'Comprobantes de ') + k.titulo.toLowerCase();
        },

        /* «de gastos y entregas · del 1458 al 1568» */
        get notaComprobantes() {
          const ks = this.ks;
          if (!ks) return '';
          const de = this.serieComprobantes === 'recibos' ? 'de ventas' : 'de gastos y entregas';
          const r = ks.resumen;
          if (r.serie_desde === null || r.serie_desde === undefined) return de + SEP + 'sin números en orden';
          // la serie del talonario; lo que está después de un salto grande (otra libreta, un número mal escrito), aparte
          const aparte = r.aparte ? ` y ${plural(r.aparte, 'número aparte', 'números aparte')}` : '';
          return de + SEP + `del ${r.serie_desde} al ${r.serie_hasta}${aparte}`;
        },

        /* «en el mes»; «1 anulado · 2 otros que no son número» */
        get notaUsados() {
          const ks = this.ks;
          if (!ks) return '';
          const partes = [];
          if (ks.resumen.anulados) partes.push(plural(ks.resumen.anulados, 'anulado', 'anulados'));
          if (ks.otros.length) partes.push(plural(ks.otros.length, 'otro que no es número', 'otros que no son número'));
          return partes.length ? partes.join(SEP) : 'en el mes';
        },

        /* Egresos sin número, con las entregas aparte (no son gastos): «2 gastos y 1 entrega», «1 gasto», «3 entregas».
           La entrega que crea el cierre de la caja no viene: nace sin número (services/informes.comprobantes). */
        sinNumeroTexto(sin) {
          const g = sin && sin.gastos ? sin.gastos.n : 0, e = sin && sin.entregas ? sin.entregas.n : 0;
          const partes = [];
          if (g) partes.push(plural(g, 'gasto', 'gastos'));
          if (e) partes.push(plural(e, 'entrega', 'entregas'));
          return partes.length ? partes.join(' y ') : plural(sin ? sin.n : 0, 'egreso', 'egresos');
        },

        /* Nota de «Sin número» en la franja: «2 gastos y 1 entrega · $ 20.000»; «todos llevan número» */
        get notaSinNumero() {
          const sin = this.k ? this.k.egresos_sin_comprobante : null;
          if (!sin) return '';
          return sin.n ? this.sinNumeroTexto(sin) + SEP + pesos(sin.total) : 'todos llevan número';
        },

        get notaSerieVacia() {
          const recibos = this.serieComprobantes === 'recibos';
          if (this.ks && this.ks.otros.length) {
            return recibos ? 'Ningún recibo del mes es un número: van abajo.' : 'Ningún comprobante del mes es un número: van abajo.';
          }
          return recibos ? 'Ninguna venta del mes tiene número de recibo.' : 'Ningún gasto ni entrega del mes tiene número de comprobante.';
        },

        /* El consecutivo en orden, con los números que faltan en su lugar */
        get filasComprobantes() {
          const k = this.ks;
          if (!k) return [];
          const filas = [];
          const saltos = k.saltos || [];
          let s = 0;
          const salto = x => ({ clave: 'salto-' + x.desde, salto: true, ...x });
          for (const item of k.items) {
            const n = parseInt(item.numero, 10);
            while (s < saltos.length && saltos[s].hasta < n) filas.push(salto(saltos[s++]));
            filas.push({ ...item, clave: 'n-' + item.numero, salto: false });
          }
          while (s < saltos.length) filas.push(salto(saltos[s++]));
          return this.verComprobantes === 'problemas' ? filas.filter(f => f.salto || f.estado === 'repetido') : filas;
        },

        textoSalto(f) {
          if (f.grande) {
            return `Del ${f.desde} al ${f.hasta} no aparece ningún número (${numero(f.cantidad)}): puede ser otra libreta `
              + 'o un número mal escrito';
          }
          if (f.cantidad === 1) return `Falta el número ${f.desde}`;
          return `Faltan del ${f.desde} al ${f.hasta}${SEP}${plural(f.cantidad, 'número', 'números')}`;
        },

        /* «3 saltos en el consecutivo»; con saltos grandes, «3 saltos · 2 grandes, aparte» */
        get notaFaltan() {
          const r = this.ks ? this.ks.resumen : null;
          if (!r) return '';
          const grandes = r.saltos_grandes || 0;
          if (!r.saltos) return grandes ? plural(grandes, 'salto grande', 'saltos grandes') + ', aparte' : 'ninguno se saltó';
          if (!grandes) return plural(r.saltos, 'salto', 'saltos') + ' en el consecutivo';
          return plural(r.saltos, 'salto', 'saltos') + SEP + plural(grandes, 'grande', 'grandes') + ', aparte';
        },

        textoComprobante(f) {
          if (f.estado === 'repetido') {
            const otras = [...f.fechas.slice(1), ...(f.otras_fechas || [])];
            return otras.length ? `Repetido: también el ${enumerar(otras.map(fechaCorta))}` : 'Repetido';
          }
          if (f.estado === 'varios') return `${plural(f.renglones, 'renglón', 'renglones')} el mismo día`;
          if (f.estado === 'anulado') return f.renglones > 1 ? `Anulado${SEP}${plural(f.renglones, 'renglón', 'renglones')}` : 'Anulado';
          return '';
        },

        /* ----------------------------------------------------------------------- encabezado y banda */
        excel() {
          const s = this.$store.informe;
          if (s.usaMes) descargar(`/api/informes/mensual.xlsx?anio=${s.anio}&mes=${s.mes}`);
          else descargar(`/api/informes/anual.xlsx?anio=${s.anio}`);
        },

        urlInforme() {
          const s = this.$store.informe;
          return `/imprimir/informe/${s.anio}/${s.mes}`;
        },

        imprimirMes() { imprimir(this.urlInforme()); },
        verInforme() { verDocumento(this.urlInforme()); },

        /* La relación de entregas del mes elegido (si va en curso, hasta hoy) */
        verEntregas() {
          const s = this.$store.informe;
          const desde = isoDe(s.anio, s.mes, 1);
          let hasta = isoDe(s.anio, s.mes, ultimoDia(s.anio, s.mes));
          if (desde > this.hoy) return;
          if (hasta > this.hoy) hasta = this.hoy;
          verDocumento(`/imprimir/entregas?desde=${desde}&hasta=${hasta}`);
        },

        async carpeta() {
          const s = this.$store.informe;
          if (!this.admin || !s.usaMes || ocupado) return;
          const { anio, mes } = s;
          if (!s.cerrado) {
            ocupado = true;
            try {
              const seguir = await confirmar({
                titulo: `¿Guardar la carpeta de ${s.titulo.toLowerCase()} sin cerrar el mes?`,
                mensaje: `Si alguien registra, corrige o anula algo de ${nombreMes(mes)}, la carpeta ya no coincide con el `
                  + 'programa. Para entregarla al contador, conviene cerrar el mes primero.',
                boton: 'Guardar de todos modos',
              });
              if (!seguir) return;
            } finally {
              ocupado = false;
            }
          }
          descargar(`/api/meses/${anio}/${mes}/paquete`);
        },

        async reabrir() {
          const s = this.$store.informe;
          if (!this.admin || !s.cerrado || ocupado) return;
          const { anio, mes, titulo } = s;
          let hecho;
          ocupado = true;
          try {
            const r = await confirmar({
              titulo: `¿Reabrir ${titulo.toLowerCase()}?`,
              mensaje: `Se podrán volver a registrar, corregir y anular movimientos de ${nombreMes(mes)}. Cuando termine, `
                + 'ciérrelo otra vez.',
              detalle: 'El motivo queda en el historial de cambios.',
              boton: 'Reabrir el mes',
              motivo: { obligatorio: true, etiqueta: 'Motivo', ejemplo: 'Por ejemplo: faltó registrar la factura de la luz' },
            });
            if (!r) return;
            hecho = await api(`/api/meses/${anio}/${mes}/reabrir`, { method: 'POST', body: { motivo: r.motivo } });
          } catch (e) {
            avisarError(e);
            return;
          } finally {
            ocupado = false;
          }
          this.ponerCerrado(anio, mes, null);
          // reabierto: false = alguien lo reabrió antes (otra ventana u otro equipo): ese motivo no se guardó
          if (hecho && hecho.reabierto === false) {
            avisar(`${titulo} ya estaba abierto`, { detalle: 'Alguien lo reabrió antes; este motivo no se guardó.' });
          } else {
            avisar(`${titulo} quedó abierto`, { detalle: 'El motivo quedó en el historial de cambios.' });
          }
          window.dispatchEvent(new Event('pendientes-cambiados'));
          this.refrescar();
        },

        /* --------------------------------------------------------------------------------- cerrar el mes */
        get nombreDelMes() {
          const s = this.$store.informe;
          return `${nombreMes(s.mes)} de ${s.anio}`;
        },

        get notaCierre() {
          const r = this.cierre.revision;
          if (!r) return 'Lo que conviene revisar antes de cerrar';
          if (!r.puede_cerrar) return 'Este mes no se puede cerrar ahora';
          return r.avisos ? `${plural(r.avisos, 'punto para revisar', 'puntos para revisar')}; ninguno impide cerrarlo`
            : 'Todo está en orden para cerrarlo';
        },

        abrirCierre() {
          const s = this.$store.informe;
          if (!this.admin || !s.usaMes || this.cierre.abierto) return;
          Object.assign(this.cierre, { abierto: true, observaciones: '', cargando: false, error: '', revision: null, enviando: false });
          abiertoCierreEn = performance.now();
          this.revisarCierre();
        },

        /* El segundo clic de un doble clic en «Cerrar el mes» cae en el velo del diálogo que acaba de abrir: ese clic
           no lo cierra (Escape, «Cancelar» y la X sí, siempre) */
        cerrarDialogoCierre(como) {
          if (como === 'fondo' && performance.now() - abiertoCierreEn < GRACIA_DOBLE_CLIC) return;
          this.cierre.abierto = false;
        },

        async revisarCierre() {
          const s = this.$store.informe;
          Object.assign(this.cierre, { cargando: true, error: '', revision: null });
          try {
            const r = await api(`/api/informes/mensual/revision?anio=${s.anio}&mes=${s.mes}`, { unico: 'informe-revision' });
            this.cierre.revision = r;
            if (!r.puede_cerrar) this.cierre.error = r.motivo || 'Este mes no se puede cerrar ahora.';
          } catch (e) {
            if (!e.viejo) this.cierre.error = e.message || Mensajes.inesperado;
          } finally {
            this.cierre.cargando = false;
          }
        },

        async cerrarMes() {
          const rev = this.cierre.revision;
          if (!rev || this.cierre.enviando) return;
          if (!rev.puede_cerrar) { this.cierre.error = rev.motivo || 'Este mes no se puede cerrar ahora.'; return; }
          this.cierre.enviando = true;
          this.cierre.error = '';
          const { anio, mes, nombre } = rev;
          try {
            const r = await api(`/api/meses/${anio}/${mes}/cerrar`, {
              method: 'POST', body: { observaciones: this.cierre.observaciones.trim() || null } });
            this.ponerCerrado(anio, mes, r);
            this.cierre.observaciones = '';
            this.cierre.abierto = false;
            avisar(`${nombre} quedó cerrado`, {
              detalle: `Nadie podrá registrar, corregir ni anular movimientos de ${nombreMes(mes)}.`
                + ' Ahora puede guardar la carpeta del mes para el contador.',
              // La carpeta del mes que se cerró, aunque para entonces la pantalla muestre otro mes
              accion: { texto: 'Guardar la carpeta', icono: 'descargar', fn: () => descargar(`/api/meses/${anio}/${mes}/paquete`) },
              ms: 12000,
            });
            window.dispatchEvent(new Event('pendientes-cambiados'));
            this.recargarCerrados();
            this.refrescar();
          } catch (e) {
            if (e.sesion) avisarError(e);
            else this.cierre.error = e.message || Mensajes.inesperado;
          } finally {
            this.cierre.enviando = false;
          }
        },
      };
    });
  });
})();
