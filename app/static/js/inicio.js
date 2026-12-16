/* =====================================================================================================================
   Inicio: Alpine.data('inicio') de app/templates/inicio.html.

   Datos: llegan con la página en #datos-inicio (app/services/tablero.py). Si llegan en null (el cálculo falló), se
   piden a /api/tablero con «cargando» y «Reintentar». Después se vuelven a pedir sin molestar: al volver a la ventana
   (alRecuperarFoco, IN9), cada 5 minutos con la ventana a la vista, al cambiar el día (cambioDeDia), cuando otra parte
   avisa movimiento-guardado o pendientes-cambiados, y con «Actualizar» del encabezado (evento inicio-actualizar).
   El encabezado muestra la hora de las cifras: la recibe con el evento inicio-cifras {texto, cargando}.

   Puesta en marcha (F06, solo la administradora): PUT /api/puesta-en-marcha/pasos/{clave} {hecho} y
   PUT /api/puesta-en-marcha/oculta {oculta}, cada uno con «Deshacer». /?puesta-en-marcha=1 (el enlace de Ayuda) la
   muestra aunque esté oculta o completa y la deja visible.

   Gráfica de 30 días: SVG armado con createElementNS (x-for no sirve dentro de un SVG; nada de innerHTML). Una sola
   parada de Tab: ← → recorren los días (Inicio, Fin, Re Pág y Av Pág también) y la lectura de arriba dice las cifras;
   Enter o clic abre la caja de ese día (si la persona puede verla). «Ver como tabla» la cambia por una tabla de los
   días con movimiento, con enlace a cada caja; con menos de tres días con datos sale la tabla de una vez (IN8).
   ===================================================================================================================== */
'use strict';

(() => {
  const NS = 'http://www.w3.org/2000/svg';
  const NBSP = ' ';
  const MENOS = '−';
  const LIMITE_PENDIENTES = 6;            // los demás, con «Ver los otros N pendientes»
  const CADA = 5 * 60 * 1000;             // actualización de fondo con la ventana a la vista
  // Gráfica (px, como el diseño): barras de ARRIBA a BASE; marcas y fechas debajo de BASE
  const ARRIBA = 18, ALTO = 216, BASE = ARRIBA + ALTO;

  const DIA_VACIO = {
    estado: 'sin_abrir', cerrado: false, totales: {}, efectivo_esperado: 0, n_movimientos: 0, base: 0,
    base_guardada: false, base_sugerida_de: null, vendido: 0, contado: 0, credito: 0, pagos_creditos: 0, gastos: 0,
    entregas: 0, n_ventas: 0, n_creditos: 0, n_pagos: 0, n_gastos: 0, n_entregas: 0, n_guias: 0, n_sin_guia: 0,
    cuentas_contado: [], ultimo_registro: null, cierre: null, mes_cerrado: null, hora_cierre_habitual: null,
    sugerir_cierre: false,
  };
  const MES_VACIO = {
    anio: null, mes: null, nombre_mes: '', nombre_mes_anterior: '', desde: '', hasta: '', anterior_desde: '',
    anterior_hasta: '', totales: {}, mes_anterior: {}, comparativo: [], credito_sin_pagar: 0, categorias_egreso: [],
    categorias_resto: { n: 0, valor: 0 },
  };
  const CARTERA_VACIA = { total: 0, n_creditos: 0, n_clientes: 0, clientes: [], sin_cliente: null };
  const PUESTA_VACIA = { oculta: true, completa: true, hechos: 0, total: 0, siguiente: null, pasos: [] };
  const PENDIENTES_VACIOS = { total: 0, items: [] };

  /* ------------------------------------------------------------------------------------------- textos */
  function capital(s) {
    const t = String(s ?? '');
    return t ? t[0].toUpperCase() + t.slice(1) : '';
  }

  /* «lunes 7 de diciembre» (con « de 2025» si no es del año de `hoy`) */
  function diaLargo(iso, hoy) {
    const t = fechaLarga(iso);
    if (!t) return '';
    return String(iso).slice(0, 4) === String(hoy || hoyISO()).slice(0, 4) ? t.replace(/ de \d{4}$/, '') : t;
  }

  /* «7 de diciembre» (sin el día de la semana) */
  function diaMes(iso, hoy) { return diaLargo(iso, hoy).replace(/^\S+ /, ''); }

  /* «a las 5:42 p. m.», «a la 1:05 p. m.» */
  function aLas(fh) {
    const t = hora(fh);
    if (!t) return '';
    return (t.startsWith('1:') ? 'a la ' : 'a las ') + t;
  }

  /* «hoy», «ayer» o «el viernes 4 de diciembre» */
  function cuandoFue(iso, hoy) {
    if (iso === hoy) return 'hoy';
    if (iso === sumarDias(hoy, -1)) return 'ayer';
    return 'el ' + diaLargo(iso, hoy);
  }

  /* «a», «a y b», «a, b y c» */
  function enumerar(lista) {
    const l = lista.filter(Boolean);
    return l.length < 2 ? (l[0] || '') : l.slice(0, -1).join(', ') + ' y ' + l[l.length - 1];
  }

  /* Variación en por ciento: «+23,3 %», «−15,5 %», «—» si no hay con qué comparar */
  function textoVariacion(v) {
    const n = Number(v);
    if (v === null || v === undefined || v === '' || !Number.isFinite(n)) return '—';
    const [entero, decimal] = Math.abs(n).toFixed(1).split('.');
    const cifra = entero.replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + decimal;
    return (n > 0 ? '+' : n < 0 ? MENOS : '') + cifra + NBSP + '%';
  }

  /* ------------------------------------------------------------------------------------------ gráfica */
  /* Escala con un paso redondo (1, 2, 2,5 o 5 por 10^k) y cinco rayas como mucho */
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

  /* ------------------------------------------------------------------------------------------ componente */
  document.addEventListener('alpine:init', () => {
    Alpine.data('inicio', () => ({
      d: null,
      carga: estadoCarga(),
      esAdmin: false,
      actualizando: false,
      otraVez: '',                  // '' | 'fondo' | 'manual': repetir al terminar la actualización en curso
      enCurso: '',                  // '' | 'fondo' | 'manual': la que está en curso
      viejas: false,                // la última actualización falló: las cifras pueden no ser las de ahora
      forzarPuesta: false,          // /?puesta-en-marcha=1 o «Deshacer» de Ocultar: a la vista aunque esté completa
      pasoOcupado: '',
      todosPendientes: false,
      modoSerie: '',                // '' = según los datos; 'grafica' | 'tabla' si la persona eligió
      elegido: 0,                   // día elegido en la gráfica (índice de la serie)
      elegidoAMano: false,
      encima: null,                 // día bajo el cursor

      init() {
        this.esAdmin = this.$el.dataset.admin === 'si';
        const nodoDatos = document.getElementById('datos-inicio');
        let datos = null;
        try { datos = nodoDatos ? JSON.parse(nodoDatos.textContent) : null; } catch (e) { datos = null; }
        const abrirPuesta = new URLSearchParams(location.search).has('puesta-en-marcha');
        if (datos) this.poner(datos);
        else this.cargar().then(() => { if (abrirPuesta) this.abrirPuesta(); });
        if (datos && abrirPuesta) this.abrirPuesta();

        alRecuperarFoco(() => this.actualizar(), 60);
        cambioDeDia(() => { this.elegidoAMano = false; this.actualizar(); });
        setInterval(() => { if (!document.hidden) this.actualizar(); }, CADA);
        ['movimiento-guardado', 'pendientes-cambiados'].forEach(n => window.addEventListener(n, () => this.actualizar()));
      },

      /* ---------------------------------------------------------------------------------------- datos */
      async cargar() {
        const r = await this.carga.correr(() => api('/api/tablero', { unico: 'inicio-tablero' }));
        if (r) this.poner(r);
      },

      async actualizar(manual = false) {
        if (!this.d) return this.cargar();
        // Ya hay una en curso: se repite al terminar. Si la de ahora es a mano y la que corre es de fondo, la
        // repetición va a mano («Cifras actualizadas», aviso si falla, diálogo de la sesión). Doble clic: una sola.
        if (this.actualizando) {
          if (manual && this.enCurso !== 'manual') this.otraVez = 'manual';
          else if (!manual && !this.otraVez) this.otraVez = 'fondo';
          return undefined;
        }
        this.actualizando = true;
        this.enCurso = manual ? 'manual' : 'fondo';
        this.avisarCifras();
        try {
          const r = await api('/api/tablero', { unico: 'inicio-tablero', sesion: manual });
          this.viejas = false;
          this.poner(r);
          if (manual) {
            actualizarPendientes();
            avisar('Cifras actualizadas', { ms: 3000 });
          }
        } catch (e) {
          if (!e.viejo) {
            this.viejas = true;
            if (manual) {
              avisar('No se pudieron actualizar las cifras', { tipo: 'error', detalle: e.message,
                accion: { texto: 'Reintentar', icono: 'refrescar', fn: () => this.actualizar(true) } });
            }
          }
        } finally {
          this.actualizando = false;
          this.enCurso = '';
          this.avisarCifras();
          const otra = this.otraVez;
          this.otraVez = '';
          if (otra) this.actualizar(otra === 'manual');
        }
        return undefined;
      },

      poner(datos) {
        const antes = this.elegidoAMano && this.serie[this.elegido] ? this.serie[this.elegido].fecha : null;
        this.d = datos;
        const s = this.serie;
        const i = antes ? s.findIndex(x => x.fecha === antes) : -1;
        this.elegido = i >= 0 ? i : Math.max(0, s.length - 1);
        if (i < 0) this.elegidoAMano = false;
        this.encima = null;
        this.avisarCifras();
        this.$nextTick(() => this.dibujar());
      },

      /* La hora de las cifras, para el encabezado (fuera de este x-data) */
      avisarCifras() {
        let texto = '';
        if (this.d && this.d.ahora) {
          const a = String(this.d.ahora);
          texto = `Cifras al ${diaLargo(a.slice(0, 10), this.d.hoy)}, ${hora(a)}`;
          if (this.actualizando) texto = 'Actualizando las cifras…';
          else if (this.viejas) texto += ' · sin actualizar';
        }
        const detalle = { texto, cargando: this.actualizando };
        queueMicrotask(() => window.dispatchEvent(new CustomEvent('inicio-cifras', { detail: detalle })));
      },

      imprimirMes() {
        const m = this.d && this.d.mes;
        const hoy = (this.d && this.d.hoy) || hoyISO();
        const anio = m && m.anio ? m.anio : Number(hoy.slice(0, 4));
        const mes = m && m.mes ? m.mes : Number(hoy.slice(5, 7));
        imprimir(`/imprimir/informe/${anio}/${mes}`);
      },

      /* Partes del tablero con valores por defecto: la pantalla nunca se rompe porque falte una */
      get dia() { return (this.d && this.d.dia) || DIA_VACIO; },
      get pendientes() { return (this.d && this.d.pendientes) || PENDIENTES_VACIOS; },
      get mes() { return (this.d && this.d.mes) || MES_VACIO; },
      get serie() { return (this.d && this.d.serie) || []; },
      get cartera() { return (this.d && this.d.cartera) || CARTERA_VACIA; },
      get saldos() { return (this.d && this.d.saldos) || []; },
      get puesta() { return (this.d && this.d.puesta_en_marcha) || PUESTA_VACIA; },
      get permisos() { return (this.d && this.d.permisos) || {}; },
      get fallas() { return (this.d && this.d.errores) || []; },

      /* Una parte se ve si la persona tiene hoy el permiso (el de los datos: la administradora pudo quitarlo con la
         pantalla abierta) y si se pudo calcular. Si no, nunca se muestra vacía: «No hay cuentas activas» sería falso */
      verParte(nombre) {
        const p = this.permisos;
        const permiso = { mes: p.informes, serie: p.informes, saldos: p.informes && p.bancos,
          cartera: p.informes && p.cartera }[nombre];
        return !!this.d && !!permiso && !this.fallas.includes(nombre);
      },

      get textoFallas() {
        const nombres = { mes: 'las cifras del mes', serie: 'la gráfica de 30 días', cartera: 'los clientes que más deben',
          saldos: 'los saldos de las cuentas', puesta_en_marcha: 'la puesta en marcha' };
        const lista = this.fallas.map(f => nombres[f]).filter(Boolean);
        return lista.length ? `No se pudieron calcular ${enumerar(lista)}.` : '';
      },

      capital,
      textoVariacion,

      /* Primer día: la base no tiene ningún movimiento. Sale «Para empezar» y se esconde lo que solo saldría vacío
         (el mes, la gráfica y las listas) */
      get primerDia() { return !!this.d && !Number(this.d.total_movimientos); },
      get verMes() { return !!(this.d && this.d.mes) && !this.primerDia; },

      /* ---------------------------------------------------------------------------------------- hoy */
      get estadoCaja() {
        const x = this.dia, hoy = this.d && this.d.hoy;
        if (!this.d) return { clase: '', texto: '', nota: '' };
        if (x.estado === 'cerrada') {
          const c = x.cierre || {};
          const quien = c.cerrado_por ? `la cerró ${c.cerrado_por}` : '';
          const cuando = c.cerrado_en ? aLas(c.cerrado_en) : '';
          const firma = [quien, cuando].filter(Boolean).join(' ');
          const dif = Number(c.diferencia) || 0;
          if (dif) {
            const que = `${dif > 0 ? 'sobraron' : 'faltaron'} ${pesos(Math.abs(dif))}`;
            return { clase: 'estado-error', texto: 'Caja cerrada con diferencia', nota: `· ${que}${firma ? '; ' + firma : ''}` };
          }
          return { clase: 'estado-bien', texto: 'Caja cerrada', nota: `· cuadró${firma ? '; ' + firma : ''}` };
        }
        if (x.mes_cerrado) {
          // Corto: el mensaje largo (cómo reabrirlo) lo da la caja al entrar con «Ver la caja»
          return { clase: 'estado-bien', texto: 'Mes cerrado', nota: '· solo se puede consultar' };
        }
        if (x.estado === 'abierta') {
          const partes = [];
          const sugerir = x.sugerir_cierre && x.hora_cierre_habitual;
          if (x.n_movimientos) {
            // Con la sugerencia de cerrar, la hora del último registro sobra (y a 1366 no cabe junto a los botones)
            const ultimo = x.ultimo_registro && !sugerir ? `, el último ${aLas(x.ultimo_registro)}` : '';
            partes.push(plural(x.n_movimientos, 'registro', 'registros') + ultimo);
          } else {
            partes.push('todavía sin registros');
          }
          if (sugerir) partes.push(`suele cerrarse ${aLas('2000-01-01 ' + x.hora_cierre_habitual)}`);
          return { clase: 'estado-activo', texto: 'Caja abierta', nota: '· ' + partes.join(' · ') };
        }
        // La base que propone la caja: lo que quedó en el último cierre más los días sin cerrar que siguieron (REN-01)
        const b = x.base_sugerida_de;
        let nota = '';
        // Corta: a 1366 cabe en un renglón junto a los botones (el día sin cerrar ya sale en Pendientes)
        if (b && b.valor) {
          const dias = Number(b.dias_sin_cerrar) || 0;
          nota = `· base sugerida ${pesos(b.valor)}`;
          if (dias) nota += `, incluye ${plural(dias, 'día sin cerrar', 'días sin cerrar')}`;
          else if (b.queda === undefined || Number(b.queda) === Number(b.valor)) nota += `, lo que quedó ${cuandoFue(b.fecha, hoy)}`;
        }
        return { clase: '', texto: 'Caja sin abrir', nota };
      },

      /* Botones de la cabeza de «Hoy»: uno solo es el principal */
      get botones() {
        const x = this.dia;
        const r = { abrir: false, seguir: '', cerrar: '', ver: false };
        if (!this.d) return r;
        if (x.estado === 'cerrada' || x.mes_cerrado) { r.ver = true; return r; }
        if (x.estado === 'sin_abrir') { r.abrir = true; return r; }
        if (x.sugerir_cierre) { r.cerrar = 'principal'; r.seguir = 'secundario'; }
        else { r.seguir = 'principal'; r.cerrar = 'secundario'; }
        return r;
      },

      get notasDia() {
        const x = this.dia;
        const nada = NBSP;
        let vendido = x.n_guias ? plural(x.n_guias, 'guía', 'guías') : nada;
        if (x.n_sin_guia) {
          vendido = x.n_guias ? `${vendido} y ${numero(x.n_sin_guia)} sin guía`
            : `${plural(x.n_sin_guia, 'venta', 'ventas')} sin guía`;
        }
        let final;
        if (x.cierre) {
          const entrega = Number(x.cierre.entrega) || 0;
          final = entrega ? `se entregaron ${pesos(entrega)} al cerrar` : 'base del próximo día';
        } else if (!x.base) {
          final = 'sin base';
        } else {
          final = x.base_guardada || x.estado !== 'sin_abrir' ? `con la base de ${pesos(x.base)}` : 'la base sugerida';
        }
        return {
          vendido,
          contado: x.n_ventas ? plural(x.n_ventas, 'venta', 'ventas') : nada,
          credito: x.n_creditos ? plural(x.n_creditos, 'crédito', 'créditos') : nada,
          pagos: x.n_pagos ? plural(x.n_pagos, 'pago', 'pagos') : nada,
          gastos: x.n_gastos ? plural(x.n_gastos, 'gasto', 'gastos') : nada,
          entregas: x.entregas ? 'a la propietaria' : nada,
          final,
        };
      },

      /* ---------------------------------------------------------------------------- puesta en marcha */
      get verPuesta() {
        const p = this.d && this.d.puesta_en_marcha;
        return !!p && (this.forzarPuesta || (!p.oculta && !p.completa));
      },

      get notaPuesta() {
        const p = this.puesta;
        return p.total ? `${numero(p.hechos)} de ${numero(p.total)} pasos hechos` : '';
      },

      textoMarca(p) {
        if (!p.hecho) return p.clave === 'importar' ? 'Empezar sin historia' : 'Marcar como hecho';
        return p.marcado ? 'Marcar como pendiente' : '';
      },

      async marcarPaso(p, hecho = !p.hecho) {
        if (this.pasoOcupado) return;
        this.pasoOcupado = p.clave;
        try {
          const r = await api('/api/puesta-en-marcha/pasos/' + encodeURIComponent(p.clave),
            { method: 'PUT', body: { hecho } });
          this.d.puesta_en_marcha = r;
          if (!this.verPuesta) this.enfocarContenido();      // con el último paso hecho la sección se esconde
          let texto = hecho ? `«${p.titulo}» quedó como hecho` : `«${p.titulo}» quedó pendiente`;
          if (p.clave === 'importar' && hecho) texto = 'Se empieza sin la historia de los libros de Excel';
          avisar(texto, { detalle: hecho && r.completa ? 'La puesta en marcha quedó completa.' : '',
            accion: { texto: 'Deshacer', fn: () => this.marcarPaso(p, !hecho) } });
        } catch (e) {
          avisarError(e);
        } finally {
          this.pasoOcupado = '';
        }
      },

      async ocultarPuesta(oculta = true) {
        try {
          const r = await api('/api/puesta-en-marcha/oculta', { method: 'PUT', body: { oculta } });
          this.d.puesta_en_marcha = r;
          if (oculta) {
            this.forzarPuesta = false;
            this.enfocarContenido();
            avisar('Se ocultó la puesta en marcha', { detalle: 'Se vuelve a abrir desde Ayuda.',
              accion: { texto: 'Deshacer', fn: () => this.ocultarPuesta(false) } });
          } else {
            this.forzarPuesta = true;
          }
        } catch (e) {
          avisarError(e);
        }
      },

      /* La sección con el foco se escondió: el foco pasa al contenido (no se va al principio de la página) */
      enfocarContenido() {
        const main = document.getElementById('contenido');
        if (main) main.focus({ preventScroll: true });
      },

      /* Enlace de Ayuda: /?puesta-en-marcha=1 */
      async abrirPuesta() {
        urlEstado.escribir({ 'puesta-en-marcha': null });
        const p = this.d && this.d.puesta_en_marcha;
        if (!p) return;
        this.forzarPuesta = true;
        if (p.oculta) await this.ocultarPuesta(false);
        this.$nextTick(() => {
          const s = document.getElementById('puesta-en-marcha');
          if (!s) return;
          s.scrollIntoView({ block: 'start' });
          s.focus({ preventScroll: true });
        });
      },

      /* ---------------------------------------------------------------------------------- pendientes */
      get pendientesVisibles() {
        const items = this.pendientes.items || [];
        return this.todosPendientes || items.length <= LIMITE_PENDIENTES + 1 ? items : items.slice(0, LIMITE_PENDIENTES);
      },
      get pendientesOcultos() { return (this.pendientes.items || []).length - this.pendientesVisibles.length; },

      /* ---------------------------------------------------------------------------------------- el mes */
      get tituloMes() { return this.mes.nombre_mes ? capital(this.mes.nombre_mes) + ' hasta hoy' : 'Este mes'; },

      get notaMes() {
        const m = this.mes;
        if (!m.hasta || !m.anterior_hasta) return '';
        const dia = Number(m.hasta.slice(8)), diaAnterior = Number(m.anterior_hasta.slice(8));
        const otro = m.nombre_mes_anterior;
        const dias = dia === 1 ? 'solo hoy' : `del 1 al ${dia}`;
        if (!this.hayAnterior) return `${dias}; ${otro} no tiene movimientos para comparar`;
        if (dia === 1) return `solo hoy, frente al 1 de ${otro}`;
        if (diaAnterior < dia) return `${dias}, frente a todo ${otro}`;
        return `${dias}, frente a los mismos días de ${otro}`;
      },

      /* Sin nada en el mes anterior (el primer mes después de importar, por ejemplo) no se muestra la comparación */
      get hayAnterior() { return (this.mes.comparativo || []).some(f => Number(f.anterior)); },

      get enlaceInforme() {
        const m = this.mes;
        return m.anio && m.mes ? `/informes?anio=${m.anio}&mes=${m.mes}` : '/informes';
      },

      get mesConDatos() { return (this.mes.comparativo || []).some(f => f.actual || f.anterior); },

      /* La parte de lo vendido a crédito este mes que sigue sin pagar */
      get notaCredito() {
        const m = this.mes;
        const credito = Number(m.totales && m.totales.creditos) || 0;
        const sinPagar = Number(m.credito_sin_pagar) || 0;
        if (!credito) return '';
        if (!sinPagar) return 'ya está pagado';
        if (sinPagar >= credito) return 'sin pagar todavía';
        return `falta pagar ${pesos(sinPagar)}`;
      },

      /* ------------------------------------------------------------------------------- serie de 30 días */
      get diasConDatos() { return this.serie.filter(x => x.n > 0).length; },
      get modoVista() { return this.modoSerie || (this.diasConDatos >= 3 ? 'grafica' : 'tabla'); },

      cambiarVista() {
        this.modoSerie = this.modoVista === 'grafica' ? 'tabla' : 'grafica';
        if (this.modoSerie === 'grafica') this.$nextTick(() => this.dibujar());
      },

      get totalSerie() {
        return this.serie.reduce((t, x) => ({ vendido: t.vendido + (x.vendido || 0), gastos: t.gastos + (x.gastos || 0) }),
          { vendido: 0, gastos: 0 });
      },

      get notaSerie() {
        const s = this.serie;
        if (!s.length) return '';
        const hoy = this.d && this.d.hoy;
        return `últimos ${s.length} días, del ${diaMes(s[0].fecha, hoy)} al ${diaMes(s[s.length - 1].fecha, hoy)}`;
      },

      get diasTabla() { return this.serie.filter(x => x.n > 0).reverse(); },

      nombreDia(iso) {
        const hoy = this.d && this.d.hoy;
        const t = capital(diaLargo(iso, hoy));
        if (iso === hoy) return t + ', hoy';
        if (iso === sumarDias(hoy, -1)) return t + ', ayer';
        return t;
      },

      get lectura() {
        const x = this.serie[this.encima ?? this.elegido];
        if (!x) return { titulo: '', n: 0, vendido: 0, gastos: 0 };
        return { titulo: this.nombreDia(x.fecha), n: x.n, vendido: x.vendido, gastos: x.gastos };
      },

      get maximoSerie() {
        return this.serie.reduce((m, x, i) => ((x.vendido || 0) >= (this.serie[m].vendido || 0) ? i : m), 0);
      },

      get etiquetaGrafica() {
        const s = this.serie;
        let t = 'Vendido y gastos del negocio por día' + (s.length ? `, ${this.notaSerie}` : '') + '.';
        const x = s[this.maximoSerie];
        if (x && x.vendido > 0) t += ` El día de más venta fue ${cuandoFue(x.fecha, this.d.hoy)}, con ${pesos(x.vendido)}.`;
        return t + ' Las flechas recorren los días y Enter abre la caja del día.';
      },

      etiquetaDia(x) {
        const nombre = this.nombreDia(x.fecha);
        if (!x.n) return `${nombre}: sin movimientos`;
        return `${nombre}: vendido ${pesos(x.vendido)}, gastos ${pesos(x.gastos)}`;
      },

      /* La caja de ese día: hoy siempre; los otros días con movimiento, si la persona ve movimientos de otros días */
      navegable(x) {
        if (!x || !this.d) return false;
        return x.fecha === this.d.hoy || (x.n > 0 && !!this.permisos.movimientos);
      },
      enlaceDia(x) { return x.fecha === (this.d && this.d.hoy) ? '/caja' : '/caja/' + x.fecha; },

      abrirDia(i) {
        const x = this.serie[i];
        if (this.navegable(x)) location.href = this.enlaceDia(x);
      },

      elegir(i, enfocar) {
        const n = this.serie.length;
        if (!n) return;
        this.elegido = Math.max(0, Math.min(n - 1, i));
        this.elegidoAMano = true;
        this.encima = null;
        this.marcarElegido();
        if (enfocar) {
          const g = this.$refs.grafica && this.$refs.grafica.querySelectorAll('g.dia')[this.elegido];
          if (g) g.focus();
        }
      },

      marcarElegido() {
        const svg = this.$refs.grafica;
        if (!svg) return;
        svg.querySelectorAll('g.dia').forEach((g, i) => {
          g.classList.toggle('es-elegido', i === this.elegido);
          g.setAttribute('tabindex', i === this.elegido ? '0' : '-1');
        });
      },

      teclaGrafica(e) {
        const n = this.serie.length;
        if (!n || e.altKey || e.ctrlKey || e.metaKey) return;
        const saltos = { ArrowLeft: -1, ArrowRight: 1, PageUp: -7, PageDown: 7 };
        let i = this.elegido;
        if (e.key in saltos) i += saltos[e.key];
        else if (e.key === 'Home') i = 0;
        else if (e.key === 'End') i = n - 1;
        else if (e.key === 'Enter') { e.preventDefault(); this.abrirDia(this.elegido); return; }
        else return;
        e.preventDefault();
        this.elegir(i, true);
      },

      /* Dibuja la gráfica (ver el comentario del principio). Ancho en %, alto en px: se acomoda sola al ancho. */
      dibujar() {
        const svg = this.$refs.grafica, eje = this.$refs.eje;
        if (!svg || !eje) return;
        const serie = this.serie, n = serie.length;
        svg.replaceChildren();
        eje.replaceChildren();
        if (!n) return;
        const maximo = Math.max(0, ...serie.map(x => Math.max(x.vendido || 0, x.gastos || 0)));
        const e = escala(maximo);
        const alto = v => (v > 0 ? Math.max(2, (v / e.tope) * ALTO) : 0);

        // Rejilla y eje: una raya por paso, con su valor a la izquierda
        for (let k = 0; k <= e.rayas; k++) {
          const y = BASE - (k * ALTO) / e.rayas;
          if (k) svg.append(nodo('line', { class: 'rejilla', x1: 0, x2: '100%', y1: (y + 0.5).toFixed(1), y2: (y + 0.5).toFixed(1) }));
          const s = document.createElement('span');
          s.textContent = numero(k * e.paso);
          s.style.top = Math.round(y) + 'px';
          eje.append(s);
        }

        // Barras: cada día ocupa 1/n del ancho; vendido y gastos lado a lado, con la base cuadrada (se recorta)
        const ancho = 100 / n, barra = ancho * 0.285, margen = ancho * 0.185, hueco = ancho * 0.06;
        const zona = nodo('svg', { x: 0, y: ARRIBA, width: '100%', height: ALTO, overflow: 'hidden' });
        serie.forEach((x, i) => {
          const x0 = i * ancho + margen;
          const hv = alto(x.vendido), hg = alto(x.gastos);
          if (hv) zona.append(nodo('rect', { class: 'b-ventas', x: pct(x0), y: (ALTO - hv).toFixed(1), width: pct(barra), height: (hv + 3).toFixed(1), rx: 2 }));
          if (hg) zona.append(nodo('rect', { class: 'b-gastos', x: pct(x0 + barra + hueco), y: (ALTO - hg).toFixed(1), width: pct(barra), height: (hg + 3).toFixed(1), rx: 2 }));
        });
        svg.append(zona);
        svg.append(nodo('line', { class: 'base', x1: 0, x2: '100%', y1: BASE + 0.5, y2: BASE + 0.5 }));

        // Marcas cada siete días contando desde hoy, con su fecha («hoy» en la última)
        const hoy = this.d && this.d.hoy;
        for (let i = n - 1; i >= 0; i -= 7) {
          const cx = pct((i + 0.5) * ancho);
          const ultimo = i === n - 1;
          svg.append(nodo('line', { class: 'marca', x1: cx, x2: cx, y1: BASE + 1, y2: BASE + 5 }));
          const t = nodo('text', { x: cx, y: BASE + 20, 'text-anchor': ultimo ? 'end' : 'middle', dx: ultimo ? 12 : null,
            class: ultimo && serie[i].fecha === hoy ? 'hoy' : null });
          t.textContent = ultimo && serie[i].fecha === hoy ? 'hoy' : fechaBreve(serie[i].fecha);
          svg.append(t);
        }

        // Una sola etiqueta directa: el día de más venta, encima de su barra
        const iMax = this.maximoSerie, vMax = serie[iMax].vendido || 0;
        if (vMax > 0) {
          const arriba = ARRIBA + ALTO - alto(vMax);
          const ancla = iMax >= n - 3 ? 'end' : iMax <= 2 ? 'start' : 'middle';
          const xt = ancla === 'end' ? (iMax + 1) * ancho : ancla === 'start' ? iMax * ancho : (iMax + 0.5) * ancho;
          const t = nodo('text', { class: 'directo', x: pct(xt), y: (arriba - 6).toFixed(1), 'text-anchor': ancla });
          t.textContent = pesos(vMax);
          svg.append(t);
        }

        // Zonas de cada día: lectura bajo el cursor o con el foco; clic o Enter abre su caja
        serie.forEach((x, i) => {
          const navega = this.navegable(x);
          const g = nodo('g', {
            class: 'dia' + (x.n ? '' : ' sin') + (navega ? ' es-navegable' : ''),
            tabindex: i === this.elegido ? 0 : -1,
            role: navega ? 'link' : 'img',
            'aria-label': this.etiquetaDia(x),
          });
          g.append(nodo('rect', { class: 'zona', x: pct(i * ancho), y: ARRIBA - 4, width: pct(ancho), height: ALTO + 4 }));
          g.addEventListener('mouseenter', () => { this.encima = i; });
          g.addEventListener('focus', () => { if (this.elegido !== i) this.elegir(i, false); });
          g.addEventListener('click', () => { this.elegir(i, false); this.abrirDia(i); });
          svg.append(g);
        });
        this.marcarElegido();
      },

      /* -------------------------------------------------------------------------------------- saldos */
      /* Si la última verificación se tomó como nuevo punto de partida (Bancos y Nequi), el saldo inicial pasó a ser lo
         que mostraba el banco desde el día siguiente y el programa ya coincide: la nota dice ese saldo inicial y no la
         diferencia que hubo, que haría buscar un error que ya no existe (PE-29) */
      notaCuenta(c) {
        if (c.sin_partida) return 'Sin saldo inicial';
        if (c.inactiva) return 'Desactivada';
        const v = c.ultima_verificacion;
        if (v && v.fecha) {
          if (v.punto_partida) return `Saldo inicial de ${pesos(c.saldo_inicial || 0)} desde el ${fechaBreve(c.fecha_saldo_inicial)}`;
          return v.coincide ? `Verificado el ${fechaBreve(v.fecha)}`
            : `Diferencia de ${pesos(Math.abs(Number(v.diferencia) || 0))} al verificar el ${fechaBreve(v.fecha)}`;
        }
        if (c.fecha_saldo_inicial) return `Saldo inicial de ${pesos(c.saldo_inicial || 0)} el ${fechaBreve(c.fecha_saldo_inicial)}`;
        return '';
      },

      /* SER-05: lo que quedó en el último cuadre, si no coincide con lo del programa (o si no hay saldo inicial) */
      cuadreCuenta(c) {
        const u = c.es_caja ? c.segun_ultimo_cuadre : null;
        if (!u || u.valor === null || u.valor === undefined) return '';
        if (u.coincide && !c.sin_partida) return '';
        return `Según el último cuadre (${fechaBreve(u.fecha)}): ${pesos(u.valor)}`;
      },

      get totalSaldos() {
        const con = this.saldos.filter(c => !c.sin_partida && c.saldo !== null && c.saldo !== undefined);
        const sin = this.saldos.filter(c => c.sin_partida).map(c => c.nombre);
        return { n: con.length, valor: con.reduce((t, c) => t + (Number(c.saldo) || 0), 0),
          sin: sin.length ? 'sin ' + enumerar(sin) : '' };
      },

      /* ------------------------------------------------------------------------------------- cartera */
      /* «42 guías · la más antigua, del 17 oct 2024», «13 guías · todas del 13 ene», «1 guía · del 2 dic» */
      notaCliente(c) {
        const n = plural(c.pendientes, 'guía', 'guías');
        if (!c.desde) return n;
        if (c.pendientes === 1) return `${n}${NBSP}· del ${fechaBreve(c.desde)}`;
        if (c.desde === c.hasta) return `${n}${NBSP}· todas del ${fechaBreve(c.desde)}`;
        return `${n}${NBSP}· la más antigua, del ${fechaBreve(c.desde)}`;
      },

      get notaSinCliente() {
        const s = this.cartera.sin_cliente;
        if (!s) return '';
        // Corta, como en el diseño: en la columna angosta (1366) una fecha más la parte en tres renglones
        return `${plural(s.n_creditos, 'guía', 'guías')} que no se sabe quién debe`;
      },

      /* ---------------------------------------------------------------------------------- gastos del mes */
      notaCategoria(c) {
        const total = Number(this.mes.totales && this.mes.totales.gastos) || 0;
        const parte = total ? Math.round((c.valor * 100) / total) : 0;
        const texto = parte < 1 && c.valor > 0 ? 'menos del 1' : numero(parte);
        return `${plural(c.n, 'gasto', 'gastos')} · ${texto}${NBSP}%`;
      },

      enlaceGastos(c) {
        const m = this.mes;
        const p = new URLSearchParams();
        if (m.desde) p.set('desde', m.desde);
        if (m.hasta) p.set('hasta', m.hasta);
        p.set('tipo', 'gasto');
        if (c && c.categoria_id) p.set('categoria_id', c.categoria_id);
        return '/movimientos?' + p.toString();
      },

      /* ------------------------------------------------------------------------------------------ pie */
      get textoPie() {
        const d = this.d;
        if (!d || !d.ultimo_movimiento) return '';
        return `Último movimiento: ${diaLargo(d.ultimo_movimiento, d.hoy)} · `
          + `${plural(d.total_movimientos, 'movimiento', 'movimientos')} en total`;
      },
    }));
  });
})();
