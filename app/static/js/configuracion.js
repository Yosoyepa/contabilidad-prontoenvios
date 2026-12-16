/* Configuración (CF1–CF12; F03, F04, F10, F12, F15, F16, F19): el comportamiento de las secciones propias de
   configuracion.html. Cada sección es una página (/configuracion/<sección>) y trae sus datos en #datos-config (ver
   _datos_de en app/web/admin.py); después de guardar, la pantalla usa lo que devuelve la API.

     negocioConfig      config/_negocio.html      PUT /api/config (solo lo que cambió); la barra de arriba se actualiza
     avisosConfig       config/_avisos.html       PUT /api/config; el recordatorio con sus marcas y la vista previa
     cuentasConfig      config/_cuentas.html      POST /api/cuentas · PUT /api/cuentas/{id} (solo lo que cambió; 409 si
                                                  se desactiva con saldo: se confirma con la cifra). La tecla que se ve
                                                  es la guardada, la misma de la caja; una cuenta nueva trae propuesta
                                                  la primera libre (R2-09)
     categoriasConfig   config/_categorias.html   /api/categorias, /api/reglas (quitar una palabra trae «Deshacer»),
                                                  GET /api/reglas/probar
     usuariosConfig     config/_usuarios.html     /api/usuarios; permisos_cajero con PUT /api/config, con «Deshacer»
     gastosFijosConfig  config/_gastos_fijos.html /api/gastos-fijos (mes que se mira, enlace a mano, sugerencias);
                                                  ?mes=AAAA-MM&gasto=id abre ese mes con ese gasto fijo señalado
     escanerConfig, pistolaConfig, conteoConfig   config/_escaner.html (carpeta de escaneos, prueba de la pistola que
                                                  guarda pistola_probada, billetes y monedas del conteo)
     miClaveConfig      config/_mi_clave.html     POST /api/mi-clave (las reglas del diálogo «Mi contraseña»)

   Las direcciones viejas con ancla (/configuracion#cuentas, #respaldos, #bitacora, #clave) llevan a su página. Si una
   sección tiene cambios sin guardar, salir por un enlace pregunta antes, y Ctrl+S guarda donde hay «Guardar». Al
   guardar algo que cambia Pendientes se avisa con el evento pendientes-cambiados. */
(function () {
  'use strict';

  /* ------------------------------------------------------------------------------------------------------------------
     Direcciones viejas con ancla: van a la página de la sección (antes de que Alpine pinte nada).
     ------------------------------------------------------------------------------------------------------------------ */
  const ANCLAS = {
    negocio: 'negocio', avisos: 'avisos', cuentas: 'cuentas', categorias: 'categorias', 'gastos-fijos': 'gastos-fijos',
    gastos_fijos: 'gastos-fijos', usuarios: 'usuarios', escaner: 'escaner', respaldos: 'copias', copias: 'copias',
    bitacora: 'historial', historial: 'historial', clave: 'mi-clave', 'mi-clave': 'mi-clave',
  };
  if (/^\/configuracion\/?$/.test(location.pathname) && location.hash) {
    let ancla = '';
    try { ancla = decodeURIComponent(location.hash.slice(1)).trim().toLowerCase(); } catch (e) { ancla = ''; }
    if (ANCLAS[ancla]) location.replace('/configuracion/' + ANCLAS[ancla]);
  }

  /* ------------------------------------------------------------------------------------------------------------------
     Utilidades de la pantalla
     ------------------------------------------------------------------------------------------------------------------ */
  let _datos = null;
  /* Lo que trajo la página en #datos-config (se lee una vez, cuando el primer componente lo pide). */
  function datos() {
    if (_datos) return _datos;
    try {
      const el = document.getElementById('datos-config');
      _datos = (el && JSON.parse(el.textContent || '{}')) || {};
    } catch (e) {
      _datos = {};
    }
    return _datos;
  }

  const copia = x => JSON.parse(JSON.stringify(x ?? null));
  const limpio = s => String(s ?? '').replace(/\s+/g, ' ').trim();
  const sinTildes = s => String(s ?? '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
  const comparable = s => sinTildes(limpio(s));
  const dos = n => String(n).padStart(2, '0');
  const esDeDatos = e => !!e && (e.status === 400 || e.status === 422);
  const porNombre = (a, b) => String(a.nombre || '').localeCompare(String(b.nombre || ''), 'es', { sensitivity: 'base' });

  function mayuscula(s) {
    const t = String(s || '');
    return t ? t[0].toUpperCase() + t.slice(1) : t;
  }

  /* ['Energía', 'Agua', 'Internet'] → «Energía, Agua e Internet» (e antes de i: «Agua e Internet»). */
  function unirY(lista) {
    const l = lista.filter(Boolean).map(String);
    if (l.length < 2) return l.join('');
    const ultimo = l[l.length - 1];
    const y = /^h?[ií](?![aeiouáéíóú])/i.test(ultimo) ? ' e ' : ' y ';
    return l.slice(0, -1).join(', ') + y + ultimo;
  }

  /* Días entre dos fechas 'AAAA-MM-DD' (de este computador, a mediodía: sin saltos por horario). */
  function diasEntre(desde, hasta) {
    const a = new Date(`${String(desde).slice(0, 10)}T12:00:00`), b = new Date(`${String(hasta).slice(0, 10)}T12:00:00`);
    if (isNaN(a) || isNaN(b)) return 0;
    return Math.round((b - a) / 86400000);
  }

  /* El foco a un campo por su id (cuando ya está en la pantalla). */
  function enfocar(id) {
    requestAnimationFrame(() => {
      const el = document.getElementById(id);
      if (!el || el.disabled) return;
      el.focus();
      if (typeof el.select === 'function' && /^(text|search|tel|email)$/.test(el.type || '')) el.select();
    });
  }

  function pendientesCambiaron() { window.dispatchEvent(new CustomEvent('pendientes-cambiados')); }

  /* Cambios sin guardar: salir por un enlace pregunta antes; cerrar o recargar la ventana también avisa. */
  const _vigilados = new Set();
  let _saliendo = false;
  function vigilarCambios(fn) { _vigilados.add(fn); return () => _vigilados.delete(fn); }
  function hayCambiosSinGuardar() {
    for (const fn of _vigilados) {
      try { if (fn()) return true; } catch (e) { /* una sección rota no impide salir */ }
    }
    return false;
  }
  document.addEventListener('click', async e => {
    if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.shiftKey || e.metaKey || e.altKey) return;
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a || a.hasAttribute('download') || !hayCambiosSinGuardar()) return;
    let u;
    try { u = new URL(a.href, location.href); } catch (err) { return; }
    if (u.origin !== location.origin || (u.pathname === location.pathname && u.search === location.search)) return;
    if (/^\/(adjuntos|escaner\/carpeta|imprimir)\//.test(u.pathname)) return;     // se ven sin salir de la página
    e.preventDefault();
    e.stopPropagation();
    const salir = await confirmar({
      titulo: '¿Salir sin guardar los cambios?',
      mensaje: 'Lo que cambió en esta página todavía no está guardado. Si sale ahora, se pierde.',
      boton: 'Salir sin guardar', cancelar: 'Seguir aquí', peligro: true,
    });
    if (!salir) return;
    _saliendo = true;
    location.href = u.pathname + u.search + u.hash;
  }, true);
  window.addEventListener('beforeunload', e => {
    if (_saliendo || !hayCambiosSinGuardar()) return;
    e.preventDefault();
    e.returnValue = '';
  });

  /* La pistola: ningún campo de Configuración espera una guía, salvo la prueba de la pistola (data-acepta-lectura).
     Una lectura con el cursor en otro campo lo devuelve a su texto y anula el Enter (si no, la guía quedaba guardada
     como nombre del negocio o como carpeta de escaneos); la guía va al buscador, como en las demás pantallas. */
  LectorCodigo.escuchar(codigo => {
    if (!Buscador.enfocar(codigo)) avisar('Se leyó una guía', { tipo: 'info', detalle: `${codigo}: no se escribió en el campo.` });
  }, { modo: 'documento' });

  /* El nombre y la descripción del negocio en la barra de arriba y en el título de la ventana (CF11). */
  function pintarNegocio(nombre, descripcion, nombreAntes) {
    const caja = document.querySelector('.superior-negocio');
    if (caja) {
      const fuerte = caja.querySelector('strong');
      if (fuerte) fuerte.textContent = nombre;
      let d = caja.querySelector('.superior-descripcion');
      if (descripcion) {
        if (!d) {
          d = document.createElement('span');
          d.className = 'superior-descripcion';
          caja.appendChild(d);
        }
        d.textContent = ' · ' + descripcion;
      } else if (d) {
        d.remove();
      }
    }
    const fin = ' · ' + nombreAntes;
    if (nombreAntes && nombre !== nombreAntes && document.title.endsWith(fin)) {
      document.title = document.title.slice(0, -fin.length) + ' · ' + nombre;
    }
  }

  /* Ctrl+S guarda en las secciones con «Guardar» (en las demás, el programa dice que no hace falta). */
  function atajoGuardar(descripcion, accion) {
    return Atajos.registrar({ tecla: 'Ctrl+S', descripcion, enCampo: true, accion });
  }

  document.addEventListener('alpine:init', () => {
    /* ================================================================================================================
       Datos del negocio (F12, CF11, CF12)
       ================================================================================================================ */
    const CAMPOS_NEGOCIO = ['nombre_negocio', 'descripcion_negocio', 'nit', 'ciudad', 'direccion', 'telefono', 'correo',
      'responsable', 'pie_documentos'];
    const ETIQUETAS_NEGOCIO = {
      nombre_negocio: 'Nombre del negocio', descripcion_negocio: 'Descripción', nit: 'NIT', ciudad: 'Ciudad',
      direccion: 'Dirección', telefono: 'Teléfono', correo: 'Correo', responsable: 'Responsable',
      pie_documentos: 'Pie de los documentos',
    };
    const CORREO = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
    const negocioDe = config => Object.fromEntries(CAMPOS_NEGOCIO.map(k => [k, String(config[k] ?? '')]));
    const sinErrores = claves => Object.fromEntries(claves.map(k => [k, '']));

    Alpine.data('negocioConfig', () => {
      const valores = negocioDe(datos().config || {});
      return {
        form: { ...valores },
        guardado: { ...valores },
        errores: sinErrores(CAMPOS_NEGOCIO),
        error: '',
        enviando: false,

        init() {
          this._quitar = [
            vigilarCambios(() => this.hayCambios()),
            atajoGuardar('Guardar los datos del negocio', () => this.guardar()),
          ];
        },
        destroy() { (this._quitar || []).forEach(f => f()); },

        /* Las líneas del membrete, como las imprime _documento.html (y el correo, que también va). */
        lineasMembrete() {
          const v = k => limpio(this.form[k]);
          const lugar = [v('telefono') && 'Tel. ' + v('telefono'), v('ciudad')].filter(Boolean).join(' · ');
          return [v('descripcion_negocio'), v('nit') && 'NIT ' + v('nit'), v('direccion'), lugar, v('correo')]
            .filter(Boolean);
        },
        _cambiados() { return CAMPOS_NEGOCIO.filter(k => limpio(this.form[k]) !== limpio(this.guardado[k])); },
        hayCambios() { return this._cambiados().length > 0; },
        descartar() {
          this.form = { ...this.guardado };
          this.errores = sinErrores(CAMPOS_NEGOCIO);
          this.error = '';
        },
        _falla(campo, texto) {
          if (campo) {
            this.errores[campo] = texto;
            enfocar('cfg-' + campo);
          } else {
            this.error = texto;
          }
        },
        async guardar() {
          if (this.enviando) return;
          this.errores = sinErrores(CAMPOS_NEGOCIO);
          this.error = '';
          if (!limpio(this.form.nombre_negocio)) return this._falla('nombre_negocio', 'Escriba el nombre del negocio.');
          const correo = limpio(this.form.correo);
          if (correo && !CORREO.test(correo)) {
            return this._falla('correo', 'Escriba un correo válido, por ejemplo nombre@dominio.com.');
          }
          const cambiados = this._cambiados();
          if (!cambiados.length) {
            avisar('Todo ya estaba guardado', { tipo: 'info' });
            return;
          }
          const cuerpo = Object.fromEntries(cambiados.map(k => [k, limpio(this.form[k])]));
          const enviado = { ...this.form };
          const nombreAntes = this.guardado.nombre_negocio;
          this.enviando = true;
          try {
            const r = await api('/api/config', { method: 'PUT', body: cuerpo });
            const nuevos = negocioDe(r || {});
            for (const k of CAMPOS_NEGOCIO) {        // lo que se escribió mientras guardaba no se pisa
              if (this.form[k] === enviado[k]) this.form[k] = nuevos[k];
            }
            this.guardado = nuevos;
            if (datos().config) Object.assign(datos().config, nuevos);
            pintarNegocio(nuevos.nombre_negocio, nuevos.descripcion_negocio, nombreAntes);
            const nombres = cambiados.map(k => (k === 'nit' ? 'NIT' : ETIQUETAS_NEGOCIO[k].toLowerCase()));
            avisar('Datos del negocio guardados', { detalle: mayuscula(unirY(nombres)) + '.' });
          } catch (e) {
            if (!esDeDatos(e)) { avisarError(e); return; }
            const texto = e.message;
            let campo = '';
            if (/nombre del negocio/i.test(texto)) campo = 'nombre_negocio';
            else if (/correo/i.test(texto)) campo = 'correo';
            else campo = CAMPOS_NEGOCIO.find(k => texto.includes(`«${ETIQUETAS_NEGOCIO[k]}»`)) || '';
            if (!campo && cambiados.length === 1) campo = cambiados[0];
            this._falla(campo, texto);
          } finally {
            this.enviando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Avisos y plazos (F03, F04, F16, F19)
       ================================================================================================================ */
    const TEXTO_MARCAS = {
      negocio: 'Negocio', cliente: 'Cliente', n_guias: 'Número de guías', valor: 'Valor',
      fecha_mas_antigua: 'Fecha más antigua',
    };
    const MAXIMO_PESOS = 1000000000;
    const MAXIMO_DIAS = 3650;
    const MINIMO_DIAS = { cartera_plazo_dias: 1 };
    const LARGO_RECORDATORIO = 1000;

    const diasTexto = v => (v === '' || v === null || v === undefined || isNaN(parseInt(v, 10)) ? '' : String(parseInt(v, 10)));

    function avisosDe(config, avisos) {
      const v = {};
      for (const a of avisos) {
        const bruto = config[a.clave];
        if (a.forma === 'pesos') v[a.clave] = bruto === '' || bruto === null || bruto === undefined ? null : Number(bruto);
        else if (a.forma === 'dias') v[a.clave] = diasTexto(bruto);
        else if (a.forma === 'fecha') v[a.clave] = bruto ? String(bruto).slice(0, 10) : null;
        else if (a.forma === 'si_no') v[a.clave] = bruto === 'si' ? 'si' : 'no';
        else v[a.clave] = String(bruto ?? '');
      }
      return v;
    }

    /* 'AAAA-MM-DD' → «12 de noviembre de 2026» (sin el día de la semana). */
    // Como la escribe Cartera en el recordatorio (services/cartera.py, fecha_texto): «30 de octubre», con « de 2025»
    // solo si no es del año de hoy
    const fechaSinDia = iso => {
      const t = fechaLarga(iso).replace(/^\S+\s/, '');
      return String(iso).slice(0, 4) === hoyISO().slice(0, 4) ? t.replace(/ de \d{4}$/, '') : t;
    };

    Alpine.data('avisosConfig', () => {
      const d = datos();
      const avisos = d.avisos || [];
      const valores = avisosDe(d.config || {}, avisos);
      return {
        avisos,
        form: copia(valores),
        guardado: copia(valores),
        errores: sinErrores(avisos.map(a => a.clave)),
        marcas: (d.marcas || []).map(clave => ({ clave, texto: TEXTO_MARCAS[clave] || clave })),
        defecto: d.defecto_recordatorio || '',
        negocio: (d.config || {}).nombre_negocio || 'el negocio',
        error: '',
        enviando: false,

        init() {
          this._quitar = [
            vigilarCambios(() => this.hayCambios()),
            atajoGuardar('Guardar los avisos', () => this.guardar()),
          ];
        },
        destroy() { (this._quitar || []).forEach(f => f()); },

        soloNumeros(clave) {
          const limpioDias = String(this.form[clave] ?? '').replace(/\D/g, '').slice(0, 4);
          if (limpioDias !== this.form[clave]) this.form[clave] = limpioDias;
          this.errores[clave] = '';
        },

        /* Pone {marca} donde está el cursor del texto (o al final si no se ha tocado), con los espacios justos. */
        insertar(clave) {
          const ta = this.$refs.recordatorio;
          const marca = '{' + clave + '}';
          const texto = String(this.form.texto_recordatorio ?? '');
          let ini = texto.length, fin = texto.length;
          if (ta && typeof ta.selectionStart === 'number' && ta.value === texto) {
            ini = ta.selectionStart;
            fin = ta.selectionEnd;
          }
          const antes = texto.slice(0, ini), despues = texto.slice(fin);
          const pre = antes && !/[\s(¿\u00a1«"']$/.test(antes) ? ' ' : '';
          const pos = despues && !/^[\s.,;:!?)»"']/.test(despues) ? ' ' : '';
          const nuevo = antes + pre + marca + pos + despues;
          if (nuevo.length > LARGO_RECORDATORIO) {
            this.errores.texto_recordatorio = `El texto quedaría muy largo (máximo ${numero(LARGO_RECORDATORIO)} caracteres).`;
            return;
          }
          this.form.texto_recordatorio = nuevo;
          this.errores.texto_recordatorio = '';
          const cursor = (antes + pre + marca).length;
          this.$nextTick(() => {
            if (!ta) return;
            ta.focus();
            ta.setSelectionRange(cursor, cursor);
          });
        },
        _ejemplo() {
          return {
            negocio: this.negocio, cliente: 'Distribuidora Andina SAS', n_guias: '4', valor: pesos(186000),
            fecha_mas_antigua: fechaSinDia(sumarDias(hoyISO(), -38)),
          };
        },
        /* El recordatorio con datos de ejemplo, como lo guarda el programa (en un solo párrafo). */
        vistaPrevia() {
          const texto = limpio(this.form.texto_recordatorio) || limpio(this.defecto);
          const ejemplo = this._ejemplo();
          return texto.replace(/\{([^{}]*)\}/g, (m, k) => (k in ejemplo ? ejemplo[k] : m));
        },
        esDeFabrica() {
          const t = limpio(this.form.texto_recordatorio);
          return !t || t === limpio(this.defecto);
        },
        restaurar() {
          this.form.texto_recordatorio = this.defecto;
          this.errores.texto_recordatorio = '';
        },

        _igual(a, x, y) {
          if (a.forma === 'pesos') return (x ?? null) === (y ?? null);
          if (a.forma === 'dias') return diasTexto(x) === diasTexto(y);
          if (a.forma === 'fecha') return (x || null) === (y || null);
          if (a.forma === 'texto') return (limpio(x) || limpio(this.defecto)) === (limpio(y) || limpio(this.defecto));
          return x === y;
        },
        _cambiados() { return this.avisos.filter(a => !this._igual(a, this.form[a.clave], this.guardado[a.clave])); },
        hayCambios() { return this._cambiados().length > 0; },
        descartar() {
          this.form = copia(this.guardado);
          this.errores = sinErrores(this.avisos.map(a => a.clave));
          this.error = '';
        },

        /* El valor listo para enviar, o {error}. El error sale junto al campo, al lado de su nombre: no lo repite. */
        _valor(a) {
          const v = this.form[a.clave];
          if (a.forma === 'pesos') {
            if (v === null || v === undefined || v === '') return { error: 'Escriba un valor en pesos (0 si no quiere el aviso).' };
            if (v < 0 || v > MAXIMO_PESOS) return { error: `Escriba un número entre 0 y ${numero(MAXIMO_PESOS)}.` };
            return { valor: v };
          }
          if (a.forma === 'dias') {
            const minimo = MINIMO_DIAS[a.clave] || 0;
            if (diasTexto(v) === '') return { error: 'Escriba un número de días.' };
            const n = parseInt(v, 10);
            if (n < minimo || n > MAXIMO_DIAS) return { error: `Escriba un número entre ${numero(minimo)} y ${numero(MAXIMO_DIAS)}.` };
            return { valor: n };
          }
          if (a.forma === 'fecha') return { valor: v || '' };
          if (a.forma === 'si_no') return { valor: v === 'si' ? 'si' : 'no' };
          const texto = limpio(v);
          if (texto.length > LARGO_RECORDATORIO) return { error: `El texto es muy largo (máximo ${numero(LARGO_RECORDATORIO)} caracteres).` };
          const conocidas = this.marcas.map(m => m.clave);
          const desconocida = (texto.match(/\{([^{}]*)\}/g) || []).map(m => m.slice(1, -1)).find(m => !conocidas.includes(m));
          if (desconocida !== undefined) {
            return { error: `El texto tiene una marca que el programa no conoce: {${desconocida}}. Use los botones de abajo para poner las marcas.` };
          }
          return { valor: texto === limpio(this.defecto) ? '' : texto };     // vacío = el texto de fábrica
        },

        async guardar() {
          if (this.enviando) return;
          this.errores = sinErrores(this.avisos.map(a => a.clave));
          this.error = '';
          const cambiados = this._cambiados();
          if (!cambiados.length) {
            avisar('Todo ya estaba guardado', { tipo: 'info' });
            return;
          }
          const cuerpo = {};
          for (const a of cambiados) {
            const r = this._valor(a);
            if (r.error) {
              this.errores[a.clave] = r.error;
              enfocar('cfg-' + a.clave);
              return;
            }
            cuerpo[a.clave] = r.valor;
          }
          const enviado = copia(this.form);
          this.enviando = true;
          try {
            const r = await api('/api/config', { method: 'PUT', body: cuerpo });
            const nuevos = avisosDe(r || {}, this.avisos);
            for (const a of this.avisos) {
              if (this._igual(a, this.form[a.clave], enviado[a.clave])) this.form[a.clave] = copia(nuevos[a.clave]);
            }
            this.guardado = nuevos;
            avisar('Avisos guardados', { detalle: mayuscula(unirY(cambiados.map(a => a.etiqueta.toLowerCase()))) + '.' });
            pendientesCambiaron();
          } catch (e) {
            if (!esDeDatos(e)) { avisarError(e); return; }
            const texto = e.message;
            const bajo = texto.toLowerCase();
            const a = /recordatorio|marca/i.test(texto)
              ? this.avisos.find(x => x.clave === 'texto_recordatorio')
              : this.avisos.find(x => texto.includes(`«${x.etiqueta}»`) || bajo.includes(x.etiqueta.toLowerCase()));
            if (a) {
              this.errores[a.clave] = texto;
              enfocar('cfg-' + a.clave);
            } else {
              this.error = texto;
            }
          } finally {
            this.enviando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Cuentas (CF2, CF3, FRO-13, SER-14)
       ================================================================================================================ */
    const TIPOS_CUENTA = { efectivo: 'Efectivo', digital: 'Digital', banco: 'Banco' };
    const ordenCuentas = (a, b) => (Number(!!b.activa) - Number(!!a.activa)) || ((a.orden ?? 0) - (b.orden ?? 0)) || (a.id - b.id);

    Alpine.data('cuentasConfig', () => {
      const d = datos();
      return {
        cuentas: copia(d.cuentas || []),
        teclas: d.teclas || ['F1', 'F2', 'F3', 'F4', 'F5', 'F6', 'F7', 'F8'],
        credito: d.tecla_credito || 'F4',
        resaltada: null,
        dialogo: false,
        f: { id: null, nombre: '', tipo: 'digital', atajo: '', orden: '', activa: true, es_caja: false },
        antes: { nombre: '', saldo_inicial: 0, fecha_saldo_inicial: null, saldo: 0, sin_partida: false },
        _base: null,
        error: '',
        campo: '',
        enviando: false,

        resumen() {
          const activas = this.cuentas.filter(c => c.activa).length;
          const apagadas = this.cuentas.length - activas;
          return plural(activas, 'cuenta activa', 'cuentas activas') + (apagadas ? ' · ' + plural(apagadas, 'desactivada', 'desactivadas') : '');
        },
        tipoTexto(t) { return TIPOS_CUENTA[t] || t || ''; },
        /* La tecla que trae propuesta una cuenta nueva: la primera libre de F1 a F8, nunca la de Crédito ni la de otra
           cuenta activa, para que en la caja también se elija con su tecla (R2-09). La tecla de una cuenta es la que
           está guardada: la que muestra esta tabla y la que usa la caja, que no inventa otra (js/caja.js,
           armarPagos). Una cuenta activa «Sin tecla» sigue así: en la caja se elige con un clic. */
        _teclaPropuesta() {
          const activas = this.cuentas.filter(c => c.activa);
          const usadas = new Set(activas.map(c => limpio(c.atajo).toUpperCase()));
          return this.teclas.find(t => t !== this.credito && !usadas.has(t)) || '';
        },
        nueva() {
          this.f = { id: null, nombre: '', tipo: 'digital', atajo: this._teclaPropuesta(), orden: '', activa: true,
                     es_caja: false };
          this.antes = { nombre: '', saldo_inicial: 0, fecha_saldo_inicial: null, saldo: 0, sin_partida: false };
          this._abrir();
        },
        editar(c) {
          this.f = {
            id: c.id, nombre: c.nombre, tipo: c.tipo, atajo: (c.atajo || '').toUpperCase(),
            orden: c.orden === null || c.orden === undefined ? '' : String(c.orden), activa: !!c.activa, es_caja: !!c.es_caja,
          };
          this.antes = { nombre: c.nombre, saldo_inicial: c.saldo_inicial || 0, fecha_saldo_inicial: c.fecha_saldo_inicial,
                         saldo: c.saldo || 0, sin_partida: !!c.sin_partida };
          this._abrir();
        },
        _abrir() {
          this._base = copia(this.f);
          this.error = '';
          this.campo = '';
          this.dialogo = true;
        },
        cambiosDialogo() {
          if (!this._base) return false;
          const f = this.f, b = this._base;
          return limpio(f.nombre) !== limpio(b.nombre) || f.tipo !== b.tipo || f.atajo !== b.atajo
            || String(f.orden) !== String(b.orden) || f.activa !== b.activa;
        },
        _duenaDe(tecla) {
          return this.cuentas.find(c => c.activa && c.id !== this.f.id && String(c.atajo || '').toUpperCase() === tecla);
        },
        opcionesTecla() {
          return this.teclas.map(t => {
            if (t === this.credito) return { tecla: t, texto: `${t} · Crédito`, ocupada: true };
            const otra = this._duenaDe(t);
            return { tecla: t, texto: otra ? `${t} · ${otra.nombre}` : t, ocupada: !!otra };
          });
        },
        notaActiva() {
          if (this.f.es_caja) return 'Es la cuenta de la caja: no se puede desactivar.';
          if (this.f.activa) return 'Sale en la caja y en los saldos.';
          return Number(this.antes.saldo) && !this.antes.sin_partida
            ? `Desactivada: no sale en la caja. Tiene ${pesos(this.antes.saldo)}, así que sigue en los saldos hasta que quede en cero.`
            : 'Desactivada: no sale en la caja. Lo registrado con ella se conserva.';
        },
        /* Sin saldo inicial el programa no sabe cuánto tiene la cuenta: la pregunta no da la suma de toda la historia
           como si fuera su saldo (QA1-administradora-05). */
        _sinSaldoConocido() {
          return `«${this.antes.nombre}» no tiene saldo inicial, así que el programa no sabe cuánto dinero tiene. `
            + 'Si la desactiva, deja de aparecer en la caja; lo registrado con ella se conserva.';
        },
        _falla(texto, campo = '') {
          this.error = texto;
          this.campo = campo;
          if (campo === 'nombre') enfocar('dlg-cuenta-nombre');
          else if (campo === 'atajo') enfocar('dlg-cuenta-tecla');
        },
        /* Solo lo que cambió (al crear: nombre, tipo y lo que se haya elegido); null si no cambió nada. */
        _cuerpo(nombre) {
          const f = this.f, b = this._base;
          const cuerpo = {};
          if (!f.id) {
            Object.assign(cuerpo, { nombre, tipo: f.tipo });
            if (f.atajo) cuerpo.atajo = f.atajo;
            if (f.orden !== '') cuerpo.orden = Number(f.orden);
            return cuerpo;
          }
          if (nombre !== limpio(b.nombre)) cuerpo.nombre = nombre;
          if (f.tipo !== b.tipo) cuerpo.tipo = f.tipo;
          if (f.atajo !== b.atajo) cuerpo.atajo = f.atajo || null;
          if (String(f.orden) !== String(b.orden) && f.orden !== '') cuerpo.orden = Number(f.orden);
          if (f.activa !== b.activa) cuerpo.activa = f.activa;
          return Object.keys(cuerpo).length ? cuerpo : null;
        },
        _cambiosEnPalabras(cuerpo) {
          const c = [];
          if ('nombre' in cuerpo) c.push(`nombre «${cuerpo.nombre}»`);
          if ('tipo' in cuerpo) c.push(`tipo ${this.tipoTexto(cuerpo.tipo).toLowerCase()}`);
          if ('atajo' in cuerpo) c.push(cuerpo.atajo ? `tecla ${cuerpo.atajo}` : 'sin tecla en la caja');
          if ('orden' in cuerpo) c.push(`orden ${cuerpo.orden}`);
          if ('activa' in cuerpo) c.push(cuerpo.activa ? 'activada' : 'desactivada');
          return c;
        },
        _confirmarSaldo(mensaje) {
          return confirmar({
            titulo: `¿Desactivar «${this.antes.nombre}»?`, mensaje,
            detalle: 'Puede volver a activarla cuando quiera.', boton: 'Sí, desactivarla', peligro: true,
          });
        },
        async guardar() {
          if (this.enviando) return;
          const f = this.f;
          const nombre = limpio(f.nombre);
          if (!nombre) return this._falla('Escriba el nombre de la cuenta.', 'nombre');
          const igual = this.cuentas.find(c => c.id !== f.id && comparable(c.nombre) === comparable(nombre));
          if (igual) return this._falla(`Ya hay una cuenta llamada «${igual.nombre}». Use otro nombre.`, 'nombre');
          if (f.atajo === this.credito) return this._falla(`La tecla ${this.credito} es la de Crédito en la caja. Elija otra.`, 'atajo');
          if (f.atajo && f.activa) {
            const otra = this._duenaDe(f.atajo);
            if (otra) return this._falla(`La tecla ${f.atajo} ya es de «${otra.nombre}». Elija otra o quítesela a esa cuenta.`, 'atajo');
          }
          const cuerpo = this._cuerpo(nombre);
          if (!cuerpo) {
            this._base = null;
            this.dialogo = false;
            return;
          }
          if (f.id && cuerpo.activa === false && Number(this.antes.saldo)) {
            const si = await this._confirmarSaldo(this.antes.sin_partida ? this._sinSaldoConocido()
              : `Según el programa, tiene ${pesos(this.antes.saldo)}. Si la desactiva, deja de `
              + 'aparecer en la caja, pero sigue en los saldos hasta que quede en cero.');
            if (!si) return;
            cuerpo.confirmar_saldo = true;
          }
          await this._enviar(cuerpo);
        },
        async _enviar(cuerpo) {
          const id = this.f.id;
          this.enviando = true;
          this.error = '';
          this.campo = '';
          try {
            const r = await api(id ? '/api/cuentas/' + id : '/api/cuentas', { method: id ? 'PUT' : 'POST', body: cuerpo });
            this._poner(r);
            this._base = null;
            this.dialogo = false;
            if (id) {
              avisar(`Cuenta «${r.nombre}» guardada`, { detalle: mayuscula(unirY(this._cambiosEnPalabras(cuerpo))) + '.' });
            } else {
              avisar(`Cuenta «${r.nombre}» agregada`, {
                detalle: r.atajo ? `En la caja se elige con la tecla ${r.atajo}.` : 'Si quiere elegirla rápido en la caja, póngale una tecla.',
              });
            }
          } catch (e) {
            if (e.status === 409 && !cuerpo.confirmar_saldo) {        // tenía saldo que esta pantalla no sabía
              this.enviando = false;
              const mensaje = this.antes.sin_partida ? this._sinSaldoConocido() : e.message;
              if (await this._confirmarSaldo(mensaje)) await this._enviar({ ...cuerpo, confirmar_saldo: true });
              return;
            }
            if (esDeDatos(e) || e.status === 423) {
              const t = e.message;
              this._falla(t, /tecla/i.test(t) ? 'atajo' : /nombre|cuenta llamada/i.test(t) ? 'nombre' : '');
            } else {
              avisarError(e);
            }
          } finally {
            this.enviando = false;
          }
        },
        _poner(r) {
          const i = this.cuentas.findIndex(c => c.id === r.id);
          if (i >= 0) {
            this.cuentas[i] = { ...this.cuentas[i], ...r };          // el saldo de hoy y si es la caja se conservan
          } else {
            this.cuentas.push({ ...r, es_caja: false, saldo: Number(r.saldo_inicial) || 0, sin_partida: !r.fecha_saldo_inicial });
          }
          this.cuentas.sort(ordenCuentas);
          this.resaltada = r.id;
        },
      };
    });

    /* ================================================================================================================
       Categorías y palabras clave (CF4, CF5, SER-14)
       ================================================================================================================ */
    const ordenReglas = (a, b) => ((a.prioridad ?? 0) - (b.prioridad ?? 0)) || String(a.patron).localeCompare(String(b.patron), 'es');
    const ordenCategorias = (a, b) => (Number(!!b.activa) - Number(!!a.activa)) || porNombre(a, b);
    const categoriaDe = c => ({
      ...c, activa: !!c.activa, sistema: !!c.sistema, usos: Number(c.usos) || 0,
      reglas: [...(c.reglas || [])].sort(ordenReglas),
    });

    Alpine.data('categoriasConfig', () => {
      const d = datos();
      return {
        categorias: (d.categorias || []).map(categoriaDe),
        sistema: d.sistema || {},
        tipos: [{ clave: 'egreso', texto: 'Gastos' }, { clave: 'ingreso', texto: 'Ingresos' }],
        tipo: 'egreso',
        q: '',
        abierta: null,
        resaltada: null,
        resaltadaRegla: null,
        edicion: { nombre: '', palabra: '', error: '' },
        enviando: false,
        prueba: { texto: '', resultado: null, cargando: false },
        dialogo: false,
        nuevaCat: { nombre: '', tipo: 'egreso', error: '' },

        elegirTipo(t) {
          if (t === this.tipo) return;
          this.tipo = t;
          this.abierta = null;
          this.prueba.resultado = null;
        },
        moverTipo(paso) {
          const i = this.tipos.findIndex(t => t.clave === this.tipo);
          const t = this.tipos[(i + paso + this.tipos.length) % this.tipos.length];
          this.elegirTipo(t.clave);
          this.$nextTick(() => { const b = document.getElementById('pestana-' + t.clave); if (b) b.focus(); });
        },
        _coincide(c) {
          const q = comparable(this.q);
          if (!q) return true;
          return comparable(c.nombre).includes(q) || c.reglas.some(r => comparable(r.patron).includes(q));
        },
        _delTipo(t) { return this.categorias.filter(c => c.tipo === t && this._coincide(c)); },
        cuantas(t) { return this._delTipo(t).length; },
        visibles() { return this._delTipo(this.tipo).sort(ordenCategorias); },
        alternar(c) {
          if (this.abierta === c.id) {
            this.abierta = null;
            return;
          }
          this.abierta = c.id;
          this.edicion = { nombre: c.nombre, palabra: '', error: '' };
        },
        resumenPalabras(c) {
          const n = c.reglas.length;
          if (!n) return 'Sin palabras clave';
          const primeras = c.reglas.slice(0, 3).map(r => r.patron).join(', ');
          return n > 3 ? `${primeras} y ${n - 3} más` : primeras;
        },
        textoUsos(c) { return c.usos ? plural(c.usos, 'movimiento', 'movimientos') : 'Sin movimientos'; },
        notaActiva(c) {
          if (c.sistema) {
            const frase = this.sistema[c.clave];
            return (frase ? mayuscula(frase) + '. ' : '') + 'Se le puede cambiar el nombre, pero no desactivar: el programa la usa.';
          }
          return c.activa
            ? 'Se puede elegir al registrar.'
            : 'Desactivada: no se ofrece al registrar. Lo que ya se registró con ella la conserva.';
        },
        async guardarNombre(c) {
          const nombre = limpio(this.edicion.nombre);
          if (this.enviando || nombre === c.nombre) return;
          if (!nombre) {
            this.edicion.nombre = c.nombre;
            avisar('Escriba el nombre de la categoría', { tipo: 'atencion', detalle: 'Se dejó el nombre que tenía.' });
            return;
          }
          const igual = this.categorias.find(x => x.id !== c.id && x.tipo === c.tipo && comparable(x.nombre) === comparable(nombre));
          if (igual) {
            avisar(`Ya existe una categoría que se llama «${igual.nombre}»`, { tipo: 'atencion' });
            return;
          }
          this.enviando = true;
          try {
            const r = await api('/api/categorias/' + c.id, { method: 'PUT', body: { nombre, tipo: c.tipo, activa: !!c.activa } });
            const antes = c.nombre;
            c.nombre = r.nombre;
            c.activa = !!r.activa;
            this.edicion.nombre = r.nombre;
            this.resaltada = c.id;
            avisar('Nombre guardado', { detalle: `«${antes}» ahora se llama «${r.nombre}».` });
          } catch (e) {
            avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
        async _ponerActiva(c, activa) {
          const r = await api('/api/categorias/' + c.id, { method: 'PUT', body: { nombre: c.nombre, tipo: c.tipo, activa } });
          c.activa = !!r.activa;
          this.resaltada = c.id;
          avisar(activa ? `«${c.nombre}» activada` : `«${c.nombre}» desactivada`, {
            detalle: activa ? 'Ya se puede elegir al registrar.' : 'Ya no se ofrece al registrar. Lo registrado con ella la conserva.',
            accion: { texto: 'Deshacer', fn: () => this._ponerActiva(c, !activa) },
          });
        },
        async cambiarActiva(c, ev) {
          const activa = ev.target.checked;
          if ((c.sistema && !activa) || this.enviando) {
            ev.target.checked = !!c.activa;
            return;
          }
          this.enviando = true;
          try {
            await this._ponerActiva(c, activa);
          } catch (e) {
            ev.target.checked = !!c.activa;
            avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
        /* Tras quitar una palabra, el foco no se pierde: pasa a la que quedó en su lugar (o a la anterior) o, si no
           quedan, al campo para agregar. Con el teclado se puede seguir quitando sin volver a buscar. */
        _enfocarPalabra(c, i) {
          this.$nextTick(() => requestAnimationFrame(() => {
            const botones = [...document.querySelectorAll(`#cat-${c.id} .cfg-palabras-lista button[aria-label]`)];
            const destino = botones[Math.min(i, botones.length - 1)];
            if (destino && !destino.disabled) destino.focus();
            else enfocar('cat-palabra-' + c.id);
          }));
        },
        async quitarPalabra(c, r) {
          if (this.enviando) return;
          const lugar = c.reglas.findIndex(x => x.id === r.id);
          this.enviando = true;
          try {
            await api('/api/reglas/' + r.id, { method: 'DELETE' });
            c.reglas = c.reglas.filter(x => x.id !== r.id);
            this._enfocarPalabra(c, lugar);
            avisar(`Palabra «${r.patron}» quitada`, {
              detalle: `Ya no pone «${c.nombre}» sola.`,
              accion: { texto: 'Deshacer', fn: () => this._devolverPalabra(c, r) },
            });
          } catch (e) {
            if (e.status === 404) c.reglas = c.reglas.filter(x => x.id !== r.id);      // ya la habían quitado
            avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
        async _devolverPalabra(c, r) {
          const nueva = await api('/api/reglas', { method: 'POST', body: { patron: r.patron, categoria_id: c.id, prioridad: r.prioridad } });
          if (!c.reglas.some(x => x.id === nueva.id)) c.reglas = [...c.reglas, nueva].sort(ordenReglas);
          this.resaltadaRegla = nueva.id;
          avisar(`Palabra «${nueva.patron}» devuelta a «${c.nombre}»`);
        },
        async agregarPalabra(c) {
          const patron = limpio(this.edicion.palabra);
          if (!patron || this.enviando) return;
          this.enviando = true;
          this.edicion.error = '';
          try {
            const r = await api('/api/reglas', { method: 'POST', body: { patron, categoria_id: c.id } });
            const ya = c.reglas.some(x => x.id === r.id);
            if (!ya) c.reglas = [...c.reglas, r].sort(ordenReglas);
            this.resaltadaRegla = r.id;
            this.edicion.palabra = '';
            const verAnteriores = c.tipo === 'egreso' && !ya
              ? { texto: 'Ver gastos que coinciden', fn: () => { location.href = '/movimientos/clasificar?regla=' + r.id; } }
              : undefined;
            avisar(ya ? `«${r.patron}» ya estaba en «${c.nombre}»` : `Palabra «${r.patron}» agregada a «${c.nombre}»`, {
              tipo: ya ? 'info' : 'ok',
              detalle: ya ? '' : 'Desde ahora pone esta categoría sola al registrar y al importar.',
              accion: verAnteriores,
            });
            enfocar('cat-palabra-' + c.id);
          } catch (e) {
            if (esDeDatos(e)) this.edicion.error = e.message;
            else avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
        async probar() {
          const texto = limpio(this.prueba.texto);
          if (!texto) return;
          this.prueba.cargando = true;
          try {
            const p = new URLSearchParams({ texto, tipo: this.tipo });
            this.prueba.resultado = await api('/api/reglas/probar?' + p.toString(), { unico: 'probar-regla' });
          } catch (e) {
            avisarError(e);
          } finally {
            this.prueba.cargando = false;
          }
        },
        nueva() {
          this.nuevaCat = { nombre: '', tipo: this.tipo, error: '' };
          this.dialogo = true;
        },
        async crear() {
          if (this.enviando) return;
          const n = this.nuevaCat;
          const nombre = limpio(n.nombre);
          const enfocarNombre = () => enfocar('dlg-cat-nombre');
          if (!nombre) { n.error = 'Escriba el nombre de la categoría.'; enfocarNombre(); return; }
          const igual = this.categorias.find(c => c.tipo === n.tipo && comparable(c.nombre) === comparable(nombre));
          if (igual) { n.error = `Ya existe una categoría que se llama «${igual.nombre}».`; enfocarNombre(); return; }
          this.enviando = true;
          n.error = '';
          try {
            const r = await api('/api/categorias', { method: 'POST', body: { nombre, tipo: n.tipo } });
            const c = categoriaDe({ ...r, usos: 0, reglas: [], sistema: false });
            this.categorias.push(c);
            this.nuevaCat = { nombre: '', tipo: c.tipo, error: '' };
            this.dialogo = false;
            this.tipo = c.tipo;
            this.q = '';
            this.abierta = c.id;
            this.resaltada = c.id;
            this.edicion = { nombre: c.nombre, palabra: '', error: '' };
            avisar(`Categoría «${c.nombre}» agregada`, { detalle: 'Agréguele las palabras clave que la reconocen.' });
            setTimeout(() => enfocar('cat-palabra-' + c.id), 60);     // después de que el cuadro devuelve el foco
          } catch (e) {
            if (esDeDatos(e)) { n.error = e.message; enfocarNombre(); } else avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Usuarios y lo que ve el cajero (CF7, F15)
       ================================================================================================================ */
    const ROL_TEXTO = { admin: 'administrador', cajero: 'cajero' };

    Alpine.data('usuariosConfig', () => {
      const d = datos();
      return {
        usuarios: copia(d.usuarios || []).sort(porNombre),
        yo: d.yo,
        permisos: { ...(d.permisos || {}) },
        casillas: d.casillas || {},
        minimos: d.minimos || { admin: 8, cajero: 6 },
        resaltada: null,
        guardando: false,
        dialogo: false,
        f: { id: null, nombre: '', usuario: '', rol: 'cajero', clave: '', activo: true },
        antes: { nombre: '', rol: 'cajero', activo: true },
        _base: null,
        ver: false,
        error: '',
        campo: '',
        enviando: false,

        resumen() {
          const activos = this.usuarios.filter(u => u.activo);
          const admins = activos.filter(u => u.rol === 'admin').length;
          const partes = [plural(admins, 'administrador', 'administradores'), plural(activos.length - admins, 'cajero', 'cajeros')];
          const apagados = this.usuarios.length - activos.length;
          if (apagados) partes.push(plural(apagados, 'desactivado', 'desactivados'));
          return partes.join(' · ');
        },
        nueva() {
          this.f = { id: null, nombre: '', usuario: '', rol: 'cajero', clave: '', activo: true };
          this.antes = { nombre: '', rol: 'cajero', activo: true };
          this._abrir();
        },
        editar(u) {
          this.f = { id: u.id, nombre: u.nombre, usuario: u.usuario, rol: u.rol, clave: '', activo: !!u.activo };
          this.antes = { nombre: u.nombre, rol: u.rol, activo: !!u.activo };
          this._abrir();
        },
        _abrir() {
          this._base = copia(this.f);
          this.ver = false;
          this.error = '';
          this.campo = '';
          this.dialogo = true;
        },
        minimo() { return Number(this.minimos[this.f.rol]) || 8; },
        limpiarError(campo) {
          if (!this.campo || this.campo === campo) {
            this.error = '';
            this.campo = '';
          }
        },
        cambiosDialogo() {
          if (!this._base) return false;
          const f = this.f, b = this._base;
          return !!f.clave || limpio(f.nombre) !== limpio(b.nombre) || limpio(f.usuario) !== limpio(b.usuario)
            || f.rol !== b.rol || f.activo !== b.activo;
        },
        _falla(texto, campo = '') {
          this.error = texto;
          this.campo = campo;
          if (campo) enfocar('dlg-usuario-' + campo);
        },
        async guardar() {
          if (this.enviando) return;
          const f = this.f, nueva = !f.id;
          const nombre = limpio(f.nombre);
          const usuario = String(f.usuario || '').trim();
          if (!nombre) return this._falla('Escriba el nombre de la persona.', 'nombre');
          if (nueva) {
            if (!usuario) return this._falla('Escriba el usuario para entrar, por ejemplo «ana».', 'usuario');
            if (/\s/.test(usuario)) return this._falla('El usuario para entrar no puede tener espacios. Use, por ejemplo, «ana.gomez».', 'usuario');
            if (this.usuarios.some(u => String(u.usuario).toLowerCase() === usuario.toLowerCase())) {
              return this._falla('Ese usuario ya existe.', 'usuario');
            }
          }
          const minimo = this.minimo();
          const subeAAdmin = !nueva && f.rol === 'admin' && this.antes.rol !== 'admin';
          if ((nueva || subeAAdmin) && !f.clave) {
            return this._falla(nueva
              ? `Escriba una contraseña de al menos ${minimo} caracteres.`
              : `Para pasar a ${this.antes.nombre} a administrador, póngale una contraseña nueva de al menos ${minimo} caracteres.`, 'clave');
          }
          if (f.clave && f.clave.length < minimo) {
            return this._falla(`La contraseña de ${f.rol === 'admin' ? 'un administrador' : 'un cajero'} debe tener al menos ${minimo} caracteres.`, 'clave');
          }
          if (!nueva && !this.cambiosDialogo()) {
            this._base = null;
            this.dialogo = false;
            return;
          }
          this.enviando = true;
          this.error = '';
          this.campo = '';
          try {
            if (nueva) {
              const r = await api('/api/usuarios', { method: 'POST', body: { usuario, nombre, clave: f.clave, rol: f.rol } });
              await this._recargar({ id: r.id, usuario, nombre, rol: f.rol, activo: 1, ultimo_ingreso: null });
              this.resaltada = r.id;
              this._base = null;
              this.dialogo = false;
              avisar(`${nombre} ya puede entrar al programa`, {
                detalle: `Usuario «${usuario}», ${ROL_TEXTO[f.rol]}. Entréguele la contraseña en persona.`,
              });
              return;
            }
            const cuerpo = { usuario: f.usuario, nombre, rol: f.rol, activo: !!f.activo, clave: f.clave || null };
            await api('/api/usuarios/' + f.id, { method: 'PUT', body: cuerpo });
            const u = this.usuarios.find(x => x.id === f.id);
            const antes = { ...this.antes };
            if (u) Object.assign(u, { nombre, rol: f.rol, activo: f.activo ? 1 : 0 });
            this.usuarios.sort(porNombre);
            this.resaltada = f.id;
            this._base = null;
            this.dialogo = false;
            this._avisarCambios(u || { id: f.id, usuario: f.usuario, nombre, rol: f.rol }, antes, cuerpo);
          } catch (e) {
            if (esDeDatos(e)) {
              const t = e.message;
              this._falla(t, /contraseña/i.test(t) ? 'clave' : (nueva && /usuario/i.test(t)) ? 'usuario' : /nombre/i.test(t) ? 'nombre' : '');
            } else {
              avisarError(e);
            }
          } finally {
            this.enviando = false;
          }
        },
        _avisarCambios(u, antes, cuerpo) {
          if (antes.activo && !cuerpo.activo) {
            avisar(`${cuerpo.nombre} ya no puede entrar`, {
              detalle: 'Sus sesiones abiertas se cerraron. Lo que registró se conserva.',
              accion: { texto: 'Deshacer', fn: () => this._reactivar(u) },
            });
            return;
          }
          const c = [];
          if (cuerpo.nombre !== antes.nombre) c.push(`ahora se llama ${cuerpo.nombre}`);
          if (cuerpo.rol !== antes.rol) c.push(`ahora es ${ROL_TEXTO[cuerpo.rol]}`);
          if (cuerpo.clave) c.push('tiene contraseña nueva (sus sesiones en otros computadores se cerraron)');
          if (!antes.activo && cuerpo.activo) c.push('puede entrar de nuevo');
          avisar('Cambios guardados', { detalle: c.length ? mayuscula(unirY(c)) + '.' : '' });
        },
        async _reactivar(u) {
          await api('/api/usuarios/' + u.id, { method: 'PUT', body: { usuario: u.usuario, nombre: u.nombre, rol: u.rol, activo: true, clave: null } });
          u.activo = 1;
          this.resaltada = u.id;
          avisar(`${u.nombre} puede entrar de nuevo`);
        },
        /* La lista desde el programa; si no se puede traer, se agrega lo que se sabe. */
        async _recargar(reserva) {
          try {
            this.usuarios = (await api('/api/usuarios', { sesion: false })).sort(porNombre);
          } catch (e) {
            if (reserva && !this.usuarios.some(u => u.id === reserva.id)) this.usuarios = [...this.usuarios, reserva].sort(porNombre);
          }
        },
        async cambiarPermiso(clave, valor) {
          if (this.guardando) return;
          const antes = { ...this.permisos };
          this.permisos[clave] = valor;
          this.guardando = true;
          try {
            const r = await api('/api/config', { method: 'PUT', body: { permisos_cajero: { ...this.permisos } } });
            try { this.permisos = { ...this.permisos, ...JSON.parse(r.permisos_cajero || '{}') }; } catch (err) { /* queda lo marcado */ }
            const nombre = this.casillas[clave] || clave;
            avisar(valor ? `El cajero ya puede ver «${nombre}»` : `El cajero ya no ve «${nombre}»`, {
              detalle: 'Rige desde la próxima pantalla que abra.',
              accion: { texto: 'Deshacer', fn: () => this.cambiarPermiso(clave, !valor) },
            });
          } catch (e) {
            this.permisos = antes;
            avisarError(e);
          } finally {
            this.guardando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Gastos fijos (F10)
       ================================================================================================================ */
    const ordenGastos = (a, b) => (Number(!a.activo) - Number(!b.activo)) || (a.dia - b.dia) || porNombre(a, b);
    const mesTexto = (a, m) => `${a}-${dos(m)}`;
    const AVISO_DIAS = 5;            // como Pendientes: «vence en 3 días» desde 5 días antes

    Alpine.data('gastosFijosConfig', () => {
      const d = datos();
      const hoy = d.hoy || hoyISO();
      const deUrl = urlEstado.leer({ gasto: 0 });
      return {
        hoy,
        hoyAnio: Number(hoy.slice(0, 4)),
        hoyMes: Number(hoy.slice(5, 7)),
        anio: Number(d.anio) || Number(hoy.slice(0, 4)),
        mes: Number(d.mes) || Number(hoy.slice(5, 7)),
        gastos: copia(d.gastos || []).sort(ordenGastos),
        sugerencias: copia(d.sugerencias || []),
        categorias: d.categorias || [],
        cuentas: d.cuentas || [],
        carga: estadoCarga(),
        resaltada: deUrl.gasto || null,
        dialogo: false,
        f: { id: null, nombre: '', dia: '', valor_aprox: null, cada_meses: 1, mes_inicio: '', categoria_id: '', cuenta_id: '', patron: '', excluir: '', activo: true },
        antes: { nombre: '' },
        _base: null,
        error: '',
        campo: '',
        enviando: false,
        enlace: { abierto: false, gasto: null, q: '', carga: estadoCarga(), candidatos: [] },
        sug: { abierto: false, marcadas: [], error: '' },

        init() {
          this._escribirUrl();
          if (this.resaltada) {
            this.$nextTick(() => {
              const fila = document.querySelector('.cfg-tabla-fijos tr.fila-nueva');
              if (fila) fila.scrollIntoView({ block: 'center' });
            });
          }
          this._quitar = alRecuperarFoco(() => this.cargar(true), 60);
        },
        destroy() { if (this._quitar) this._quitar(); },

        /* ---- el mes que se mira ---- */
        esEsteMes() { return this.anio === this.hoyAnio && this.mes === this.hoyMes; },
        // Antes del mes anterior: Pendientes ya no lo vigila y «Atrasado 547 días» no ayuda (Informes dice «No se pagó»)
        mesViejo() { return (this.hoyAnio * 12 + this.hoyMes) - (this.anio * 12 + this.mes) >= 2; },
        tituloMes() { return `${mayuscula(nombreMes(this.mes))} de ${this.anio}${this.esEsteMes() ? ' · este mes' : ''}`; },
        _escribirUrl() { urlEstado.escribir({ mes: this.esEsteMes() ? '' : mesTexto(this.anio, this.mes), gasto: '' }); },
        irA(a, m) {
          this.anio = a;
          this.mes = m;
          this.resaltada = null;
          this._escribirUrl();
          return this.cargar();
        },
        /* «Este mes» se esconde al usarlo: el foco pasa a «Mes anterior», que queda en su lugar. */
        aEsteMes() {
          const r = this.irA(this.hoyAnio, this.hoyMes);
          this.$nextTick(() => { if (this.$refs.mesAnterior) this.$refs.mesAnterior.focus(); });
          return r;
        },
        moverMes(paso) {
          let a = this.anio, m = this.mes + paso;
          if (m < 1) { m = 12; a -= 1; } else if (m > 12) { m = 1; a += 1; }
          if (a < 2000 || a > 2099) return undefined;
          return this.irA(a, m);
        },
        async cargar(silencio = false) {
          const url = `/api/gastos-fijos?anio=${this.anio}&mes=${this.mes}`;
          if (silencio) {
            if (this.carga.cargando) return;
            try { this.gastos = (await api(url, { unico: 'gastos-fijos', sesion: false })).sort(ordenGastos); } catch (e) { /* en silencio */ }
            return;
          }
          const r = await this.carga.correr(() => api(url, { unico: 'gastos-fijos' }));
          if (r) this.gastos = r.sort(ordenGastos);
        },
        /* «Reintentar» desaparece cuando el mes llega: el foco pasa a la tabla (o a «Mes anterior» si el mes está vacío). */
        async reintentar() {
          await this.cargar();
          if (this.carga.error) return;
          this.$nextTick(() => {
            if (document.activeElement && document.activeElement !== document.body) return;
            const zona = document.querySelector('.cfg-tabla-zona');
            if (zona) zona.focus(); else if (this.$refs.mesAnterior) this.$refs.mesAnterior.focus();
          });
        },
        _poner(g) {
          const i = this.gastos.findIndex(x => x.id === g.id);
          if (i >= 0) this.gastos[i] = g; else this.gastos.push(g);
          this.gastos.sort(ordenGastos);
          if (this.enlace.gasto && this.enlace.gasto.id === g.id) this.enlace.gasto = g;
          this.resaltada = g.id;
        },

        /* ---- la tabla ---- */
        textoCada(n) {
          const v = Number(n) || 1;
          if (v === 1) return 'Cada mes';
          if (v === 12) return 'Una vez al año';
          return `Cada ${v} meses`;
        },
        detalle(g) {
          return [
            g.categoria,
            g.cuenta ? 'desde ' + g.cuenta : '',
            g.cada_meses > 1 ? this.textoCada(g.cada_meses).toLowerCase() : '',
            g.patron ? 'palabras: ' + g.patron : 'sin palabras: el pago se enlaza a mano',
          ].filter(Boolean).join(' · ');
        },
        estadoDe(g) {
          if (!g.activo || !g.mes) return { clase: '', texto: 'Pausado', nota: 'No se revisa ni avisa' };
          const m = g.mes;
          if (m.estado === 'pagado') {
            const p = m.pagado || {};
            const como = p.por === 'enlace' ? 'Enlazado a mano' : 'Reconocido por las palabras';
            return { clase: 'estado-bien', texto: 'Pagado', nota: p.pagos > 1 ? `${como} · en ${p.pagos} pagos` : como };
          }
          if (m.estado === 'no_aplica') return { clase: '', texto: `No toca en ${nombreMes(this.mes)}`, nota: this.textoCada(g.cada_meses) };
          if (m.estado === 'vencido') {
            // El mes ya está en el título y el día en su columna: la nota dice solo el día (cabe en una línea)
            const dia = Number(m.vence.slice(8, 10));
            if (this.mesViejo()) return { clase: 'estado-error', texto: 'No se pagó', nota: `Tocaba el día ${dia}` };
            return { clase: 'estado-error', texto: 'Atrasado ' + plural(m.dias_atraso, 'día', 'días'), nota: `Venció el día ${dia}` };
          }
          const faltan = diasEntre(this.hoy, m.vence);
          // Más de un mes adelante: como el atraso, solo el día (el mes está en el título; cabe en una línea)
          const nota = faltan === 0 ? 'Vence hoy' : faltan === 1 ? 'Vence mañana'
            : faltan <= 31 ? `Vence en ${faltan} días` : `Vence el día ${Number(m.vence.slice(8, 10))}`;
          return { clase: faltan <= AVISO_DIAS ? 'estado-alerta' : '', texto: 'Por pagar', nota };
        },
        textoDistinto(g) {
          const v = g.mes && g.mes.distinto;
          if (!v) return '';
          return `${Math.abs(v)} % ${v > 0 ? 'más' : 'menos'} de lo habitual`;
        },
        totales() {
          const t = { aprox: 0, tocan: 0, pagado: 0, pagados: 0, pendientes: 0, atrasados: 0 };
          for (const g of this.gastos) {
            const m = g.mes;
            if (!g.activo || !m || m.estado === 'no_aplica') continue;
            t.tocan += 1;
            t.aprox += Number(g.valor_aprox) || 0;
            if (m.pagado) { t.pagados += 1; t.pagado += Number(m.pagado.valor) || 0; }
            if (m.estado === 'pendiente' || m.estado === 'vencido') t.pendientes += 1;
            if (m.estado === 'vencido') t.atrasados += 1;
          }
          return t;
        },

        /* ---- agregar, cambiar y quitar ---- */
        nuevo() {
          this.f = {
            id: null, nombre: '', dia: '', valor_aprox: null, cada_meses: 1, mes_inicio: mesTexto(this.anio, this.mes),
            categoria_id: '', cuenta_id: '', patron: '', excluir: '', activo: true,
          };
          this.antes = { nombre: '' };
          this._abrir();
        },
        editar(g) {
          this.f = {
            id: g.id, nombre: g.nombre, dia: String(g.dia), valor_aprox: g.valor_aprox ?? null, cada_meses: Number(g.cada_meses) || 1,
            mes_inicio: g.mes_inicio || '', categoria_id: g.categoria_id ? String(g.categoria_id) : '',
            cuenta_id: g.cuenta_id ? String(g.cuenta_id) : '', patron: g.patron || '', excluir: g.excluir || '', activo: !!g.activo,
          };
          this.antes = { nombre: g.nombre };
          this._abrir();
        },
        _abrir() {
          this._base = copia(this.f);
          this.error = '';
          this.campo = '';
          this.dialogo = true;
        },
        cambiosDialogo() { return !!this._base && JSON.stringify(this.f) !== JSON.stringify(this._base); },
        _falla(texto, campo = '') {
          this.error = texto;
          this.campo = campo;
          const ids = { nombre: 'dlg-fijo-nombre', dia: 'dlg-fijo-dia', valor_aprox: 'dlg-fijo-valor', patron: 'dlg-fijo-patron', excluir: 'dlg-fijo-excluir', mes_inicio: 'dlg-fijo-inicio' };
          if (ids[campo]) enfocar(ids[campo]);
        },
        async guardar() {
          if (this.enviando) return;
          const f = this.f;
          const nombre = limpio(f.nombre);
          if (!nombre) return this._falla('Escriba el nombre del gasto fijo, por ejemplo «Energía».', 'nombre');
          const igual = this.gastos.find(g => g.id !== f.id && comparable(g.nombre) === comparable(nombre));
          if (igual) return this._falla(`Ya hay un gasto fijo que se llama «${igual.nombre}».`, 'nombre');
          const dia = Number(f.dia);
          if (!f.dia || !Number.isInteger(dia) || dia < 1 || dia > 31) {
            return this._falla('El día de pago debe ser un número entre 1 y 31 (31 = último día del mes).', 'dia');
          }
          if (!f.mes_inicio) return this._falla('Elija desde qué mes se revisa.', 'mes_inicio');
          const cuerpo = {
            nombre, dia, valor_aprox: Number(f.valor_aprox) || 0, cada_meses: Number(f.cada_meses) || 1, mes_inicio: f.mes_inicio,
            categoria_id: f.categoria_id ? Number(f.categoria_id) : null, cuenta_id: f.cuenta_id ? Number(f.cuenta_id) : null,
            patron: limpio(f.patron), excluir: limpio(f.excluir), activo: !!f.activo,
          };
          const id = f.id;
          this.enviando = true;
          this.error = '';
          this.campo = '';
          try {
            const r = await api(id ? '/api/gastos-fijos/' + id : '/api/gastos-fijos', { method: id ? 'PUT' : 'POST', body: cuerpo });
            this._base = null;
            this.dialogo = false;
            this._poner(r);
            if (!this.esEsteMes()) await this.cargar(true);      // la respuesta trae el estado del mes de hoy
            this.resaltada = r.id;
            avisar(id ? `Gasto fijo «${r.nombre}» guardado` : `Gasto fijo «${r.nombre}» agregado`, {
              detalle: r.patron
                ? `El pago se reconoce por las palabras: ${r.patron}.`
                : 'Sin palabras para reconocerlo: enlace el pago a mano cada mes.',
            });
            pendientesCambiaron();
          } catch (e) {
            if (esDeDatos(e)) {
              const t = e.message;
              const campo = /nombre/i.test(t) ? 'nombre' : /día de pago/i.test(t) ? 'dia' : /valor/i.test(t) ? 'valor_aprox'
                : /descart/i.test(t) ? 'excluir' : /reconoc|palabra/i.test(t) ? 'patron' : /mes/i.test(t) ? 'mes_inicio' : '';
              this._falla(t, campo);
            } else {
              avisarError(e);
            }
          } finally {
            this.enviando = false;
          }
        },
        async quitar() {
          const f = this.f;
          if (!f.id || this.enviando) return;
          const si = await confirmar({
            titulo: `¿Quitar el gasto fijo «${this.antes.nombre}»?`,
            mensaje: 'Deja de revisarse y de avisar en Pendientes. Los pagos registrados no se tocan.',
            detalle: 'Si solo quiere dejar de revisarlo por un tiempo, apague «Se revisa cada mes».',
            boton: 'Sí, quitarlo', peligro: true, icono: 'papelera',
          });
          if (!si) return;
          this.enviando = true;
          try {
            await api('/api/gastos-fijos/' + f.id, { method: 'DELETE' });
            this.gastos = this.gastos.filter(g => g.id !== f.id);
            this._base = null;
            this.dialogo = false;
            avisar(`Gasto fijo «${this.antes.nombre}» quitado`, { detalle: 'Los pagos registrados siguen igual.' });
            pendientesCambiaron();
          } catch (e) {
            if (e.status === 404) {
              this.gastos = this.gastos.filter(g => g.id !== f.id);
              this._base = null;
              this.dialogo = false;
            }
            avisarError(e);
          } finally {
            this.enviando = false;
          }
        },

        /* ---- enlazar el pago a mano ---- */
        abrirEnlace(g) {
          // cerrado: el mensaje del 423 (mes cerrado); queda a la vista en el cuadro y los botones se apagan
          this.enlace = { abierto: true, gasto: g, q: '', carga: estadoCarga(), candidatos: [], cerrado: '' };
          this.buscarCandidatos();
        },
        async buscarCandidatos() {
          const e = this.enlace;
          if (!e.gasto) return;
          const p = new URLSearchParams({ anio: String(this.anio), mes: String(this.mes), q: limpio(e.q) });
          const r = await e.carga.correr(() => api(`/api/gastos-fijos/${e.gasto.id}/candidatos?${p.toString()}`, { unico: 'candidatos-fijo' }));
          if (r) e.candidatos = r;
        },
        detalleCandidato(m) {
          const g = this.enlace.gasto;
          const p = g && g.mes && g.mes.pagado;
          const reconocido = !!p && p.por === 'palabras' && p.movimiento_id === m.id;
          return [reconocido ? 'Reconocido por las palabras' : '', m.tercero, m.cuenta, m.categoria].filter(Boolean).join(' · ');
        },
        /* El botón usado se apaga mientras se guarda y luego cambia («Es este pago» ↔ «Soltar»): el foco vuelve al botón
           que quedó en ese renglón, o al aviso si el mes está cerrado. Así no se sale del cuadro. */
        _enfocarCandidato(m) {
          this.$nextTick(() => requestAnimationFrame(() => {
            if (!this.enlace.abierto) return;
            const el = document.getElementById(this.enlace.cerrado ? 'dlg-enlace-cerrado' : 'cand-' + m.id);
            if (el && !el.disabled) el.focus();
          }));
        },
        async enlazar(m) {
          const e = this.enlace;
          if (this.enviando || !e.gasto) return;
          this.enviando = true;
          try {
            const r = await api(`/api/gastos-fijos/${e.gasto.id}/pagos`, { method: 'POST', body: { movimiento_id: m.id } });
            m.enlazado = true;
            this._poner(r);
            avisar(`Pago de «${r.nombre}» enlazado`, { detalle: `${fechaCorta(m.fecha)} · ${pesos(m.valor)}${m.descripcion ? ' · ' + m.descripcion : ''}` });
            pendientesCambiaron();
          } catch (err) {
            if (err.status === 423) e.cerrado = err.message;
            else avisarError(err);
          } finally {
            this.enviando = false;
            this._enfocarCandidato(m);
          }
        },
        async soltar(m) {
          const e = this.enlace;
          if (this.enviando || !e.gasto) return;
          this.enviando = true;
          try {
            const r = await api(`/api/gastos-fijos/${e.gasto.id}/pagos/${m.id}`, { method: 'DELETE' });
            m.enlazado = false;
            this._poner(r);
            avisar(`Ese gasto ya no es el pago de «${r.nombre}»`, {
              detalle: r.mes && r.mes.pagado ? 'Queda el pago que reconocen las palabras.' : 'El gasto fijo queda sin pagar en este mes.',
            });
            pendientesCambiaron();
          } catch (err) {
            if (err.status === 423) e.cerrado = err.message;
            else avisarError(err);
          } finally {
            this.enviando = false;
            this._enfocarCandidato(m);
          }
        },

        /* ---- sugerencias desde la historia ---- */
        textoSugerencias() {
          const n = this.sugerencias.length;
          const nombres = this.sugerencias.map(s => s.nombre);
          // Hasta cuatro, todos por su nombre («y otros» por uno solo sonaba a que faltaban varios)
          const lista = n > 4 ? nombres.slice(0, 3).join(', ') + ' y ' + plural(n - 3, 'otro', 'otros') : unirY(nombres);
          // El agua puede llegar cada dos meses: la frase no dice «cada mes» (lo dice cada renglón del diálogo)
          return `En los gastos registrados hay ${plural(n, 'pago que se repite', 'pagos que se repiten')}: ${lista}. `
            + 'Agréguelos como gastos fijos para que Pendientes avise.';
        },
        /* Salen marcadas las que se pagaron hace poco; las de hace tiempo, sin marcar (quizá ya no se pagan). El botón
           dice lo que pasa al hacer clic: con alguna sin marcar, «Agregarlos» prometía más (QA1-administradora-21). */
        botonSugerencias() {
          return this.sugerencias.every(s => s.reciente) ? 'Agregarlos' : 'Elegir cuáles agregar';
        },
        abrirSugerencias() {
          this.sug = { abierto: true, marcadas: this.sugerencias.map((s, i) => (s.reciente ? i : -1)).filter(i => i >= 0), error: '' };
        },
        marcarSugerencia(i, ev) {
          if (ev && ev.target && ev.target.closest && ev.target.closest('input, label')) return;   // ya lo hace la casilla
          const m = this.sug.marcadas;
          this.sug.marcadas = m.includes(i) ? m.filter(x => x !== i) : [...m, i].sort((a, b) => a - b);
          this.sug.error = '';
        },
        detalleSugerencia(s) {
          return [
            s.cada_meses > 1 ? this.textoCada(s.cada_meses).toLowerCase() + ' · pagado en ' + plural(s.meses, 'mes', 'meses')
              : 'en ' + plural(s.meses, 'mes', 'meses'),
            s.categoria,
            s.cuenta ? 'desde ' + s.cuenta : '',
            s.ejemplos && s.ejemplos[0] ? `«${s.ejemplos[0]}»` : '',
          ].filter(Boolean).join(' · ');
        },
        async agregarSugerencias() {
          if (this.enviando || !this.sug.marcadas.length) return;
          const elegidas = this.sug.marcadas.map(i => this.sugerencias[i]).filter(Boolean);
          const items = elegidas.map(s => ({
            nombre: s.nombre, dia: s.dia, valor_aprox: s.valor_aprox, cada_meses: s.cada_meses, mes_inicio: s.mes_inicio,
            categoria_id: s.categoria_id, cuenta_id: s.cuenta_id, patron: s.patron, excluir: s.excluir,
          }));
          this.enviando = true;
          this.sug.error = '';
          try {
            const creados = await api('/api/gastos-fijos/sugerencias', { method: 'POST', body: { items } });
            this.sugerencias = this.sugerencias.filter(s => !elegidas.includes(s));
            this.sug = { abierto: false, marcadas: [], error: '' };
            await this.cargar();
            if (creados.length === 1) this.resaltada = creados[0].id;
            avisar(plural(creados.length, 'gasto fijo agregado', 'gastos fijos agregados'), {
              detalle: unirY(creados.map(g => g.nombre)) + '. Puede cambiar cada uno con «Editar».',
            });
            pendientesCambiaron();
          } catch (e) {
            if (esDeDatos(e)) this.sug.error = e.message;
            else avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Escáner, pistola y conteo (API-13, API-14, CF10)
       ================================================================================================================ */
    const sinComillas = s => String(s ?? '').trim().replace(/^"+|"+$/g, '').trim();

    Alpine.data('escanerConfig', () => {
      const c = datos().config || {};
      return {
        carpetaGuardada: c.carpeta_escaneos || '',
        carpeta: c.carpeta_escaneos || '',
        sugeridas: c.carpetas_sugeridas || [],
        error: '',
        enviando: false,
        revision: '',

        init() {
          if (this.carpetaGuardada) this.revisar();
          this._quitar = vigilarCambios(() => this.cambio());
        },
        destroy() { if (this._quitar) this._quitar(); },

        cambio() { return sinComillas(this.carpeta) !== this.carpetaGuardada; },
        async elegir() {
          const ruta = await elegirCarpeta('Elija la carpeta donde el escáner guarda los documentos',
            sinComillas(this.carpeta) || this.carpetaGuardada || this.sugeridas[0] || '');
          if (!ruta) return;
          this.carpeta = ruta;
          this.error = '';
          await this.guardar();             // elegirla en el cuadro de Windows ya es la decisión
        },
        usar(s) {
          this.carpeta = s;
          this.error = '';
          return this.guardar();
        },
        async guardar() {
          if (this.enviando || !this.cambio()) return;
          const carpeta = sinComillas(this.carpeta);
          this.enviando = true;
          this.error = '';
          try {
            const r = await api('/api/config', { method: 'PUT', body: { carpeta_escaneos: carpeta } });
            this.carpetaGuardada = (r && r.carpeta_escaneos) || '';
            this.carpeta = this.carpetaGuardada;
            if (this.carpetaGuardada) {
              avisar('Carpeta de escaneos guardada', { detalle: this.carpetaGuardada });
              this.revisar();
            } else {
              this.revision = '';
              avisar('Ya no hay carpeta de escaneos', { tipo: 'info', detalle: 'Los soportes se ponen con una foto o eligiendo el archivo.' });
            }
            pendientesCambiaron();
          } catch (e) {
            if (esDeDatos(e)) {
              this.error = e.message;
              enfocar('cfg-carpeta');
            } else {
              avisarError(e);
            }
          } finally {
            this.enviando = false;
          }
        },
        /* Qué hay en la carpeta: así se ve enseguida si es la correcta. */
        async revisar() {
          try {
            const r = await api('/api/escaner/carpeta', { unico: 'carpeta-escaneos', sesion: false });
            const archivos = (r && r.archivos) || [];
            if (!archivos.length) {
              this.revision = 'La carpeta está vacía: todavía no hay fotos ni PDF.';
              return;
            }
            const cuantos = archivos.length >= 40 ? 'Tiene 40 o más fotos y PDF' : `Tiene ${plural(archivos.length, 'foto o PDF', 'fotos o PDF')}`;
            // La hora ya trae su punto («8:06 a. m.»): sin otro (el mismo defecto que QA1-administradora-15)
            const cuando = marcaTiempo(archivos[0].modificado);
            this.revision = `${cuantos}; el más reciente es «${archivos[0].nombre}», del ${cuando}${/[.…?!]$/.test(cuando) ? '' : '.'}`;
          } catch (e) {
            this.revision = e.viejo ? this.revision : e.message;
          }
        },
        abrir() { return mostrarCarpeta('escaneos'); },
      };
    });

    /* La pistola escribe cada carácter en menos de ~45 ms y termina con Enter (o Tab). Se mide aquí mismo. */
    const RAPIDEZ_PISTOLA = 45;
    const PAUSA_LECTURA = 400;

    Alpine.data('pistolaConfig', () => ({
      probada: (datos().config || {}).pistola_probada === 'si',
      resultado: null,
      lectura: null,
      _teclas: [],
      _reloj: null,

      destroy() { clearTimeout(this._reloj); },

      _rapidez(teclas) {
        const n = teclas.length;
        return n > 1 ? Math.round((teclas[n - 1] - teclas[0]) / (n - 1)) : null;
      },
      _esPistola(teclas) {
        const ms = this._rapidez(teclas);
        return teclas.length >= 4 && ms !== null && ms < RAPIDEZ_PISTOLA;
      },
      tecla(ev) {
        if (ev.isComposing) return;
        if (ev.key === 'Enter' || ev.key === 'Tab') {
          const reciente = this._teclas.length && ev.timeStamp - this._teclas[this._teclas.length - 1] < PAUSA_LECTURA;
          if (ev.key === 'Tab' && !(reciente && this._esPistola(this._teclas))) return;    // un Tab de la persona sale del campo
          ev.preventDefault();
          this._terminar(ev.key);
          return;
        }
        if (ev.key && ev.key.length === 1 && !ev.ctrlKey && !ev.altKey && !ev.metaKey) {
          const ultima = this._teclas[this._teclas.length - 1];
          if (ultima !== undefined && ev.timeStamp - ultima > PAUSA_LECTURA) this._teclas = [];
          this._teclas.push(ev.timeStamp);
        }
      },
      /* Una ráfaga que no terminó con Enter: la pistola no manda el final. */
      escrito() {
        clearTimeout(this._reloj);
        if (this._teclas.length < 4) return;
        this._reloj = setTimeout(() => {
          const t = this._teclas;
          if (!this._esPistola(t)) return;
          const codigo = (this.$refs.prueba.value || '').trim();
          this.lectura = { codigo, caracteres: codigo.length, ms: this._rapidez(t), final: 'Nada (no manda Enter)' };
          this._teclas = [];
          this.resultado = {
            tipo: 'alerta', icono: 'alerta', titulo: 'La pistola leyó, pero no terminó con Enter',
            texto: 'Así la caja no registra la guía sola. Configure la pistola para que mande Enter al final (su manual trae el código para leer).',
          };
          Sonido.error();
          this.$refs.prueba.select();
        }, 300);
      },
      _terminar(final) {
        clearTimeout(this._reloj);
        const campo = this.$refs.prueba;
        const codigo = (campo.value || '').trim();
        const teclas = this._teclas;
        this._teclas = [];
        if (!codigo) {
          this.resultado = { tipo: 'info', icono: 'info', titulo: 'Todavía no se leyó nada', texto: 'Con el cursor en el campo, apunte la pistola al código de barras de una guía.' };
          return;
        }
        const pistola = this._esPistola(teclas);
        this.lectura = { codigo, caracteres: codigo.length, ms: this._rapidez(teclas) ?? '—', final };
        if (pistola) {
          Sonido.ok();
          this.resultado = {
            tipo: 'bien', icono: 'comprobado', titulo: 'La pistola funciona',
            texto: final === 'Enter' ? 'Leyó la guía y terminó con Enter, como la usa la caja.' : 'Leyó la guía y terminó con Tab. La caja también la entiende así.',
          };
          if (!this.probada) this._marcarProbada();
        } else {
          this.resultado = {
            tipo: 'alerta', icono: 'alerta', titulo: 'Eso parece escrito a mano',
            texto: 'La pistola escribe mucho más rápido. Si la usó, revise que esté conectada y vuelva a pasarla por la guía.',
          };
        }
        campo.select();               // la próxima lectura reemplaza esta
      },
      async _marcarProbada() {
        try {
          await api('/api/config', { method: 'PUT', body: { pistola_probada: 'si' } });
          this.probada = true;
          pendientesCambiaron();
        } catch (e) {
          avisarError(e);
        }
      },
    }));

    /* Billetes y monedas del conteo de la caja (CF10). */
    function denominacionesDe(texto) {
      let lista = [];
      try { lista = Array.isArray(texto) ? texto : JSON.parse(texto || '[]'); } catch (e) { lista = []; }
      return [...new Set(lista.map(Number).filter(n => Number.isInteger(n) && n > 0))].sort((a, b) => b - a);
    }

    Alpine.data('conteoConfig', () => {
      const d = datos();
      const comunes = d.comunes || { billetes: [], monedas: [] };
      const guardadas = denominacionesDe((d.config || {}).denominaciones);
      const esComun = v => comunes.billetes.includes(v) || comunes.monedas.includes(v);
      return {
        billetes: comunes.billetes,
        monedas: comunes.monedas,
        guardadas,
        marcadas: [...guardadas],
        otras: guardadas.filter(v => !esComun(v)),
        otra: null,
        error: '',
        enviando: false,

        init() {
          this._quitar = [
            vigilarCambios(() => this.cambio()),
          ];
        },
        destroy() { (this._quitar || []).forEach(f => f()); },

        elegidas() { return this.marcadas; },
        alternar(v, si) {
          this.error = '';
          if (si && !this.marcadas.includes(v)) this.marcadas = [...this.marcadas, v].sort((a, b) => b - a);
          else if (!si) this.marcadas = this.marcadas.filter(x => x !== v);
        },
        agregarOtra() {
          const v = Number(this.otra);
          if (!v) { this.error = 'Escriba el valor del billete o la moneda, por ejemplo 2.000.'; return; }
          if (v < 0 || v > 1000000) { this.error = 'Escriba un valor entre 1 y 1.000.000.'; return; }
          if (!esComun(v) && !this.otras.includes(v)) this.otras = [...this.otras, v].sort((a, b) => b - a);
          if (!this.marcadas.includes(v)) this.marcadas = [...this.marcadas, v].sort((a, b) => b - a);
          this.otra = null;
          this.error = '';
        },
        cambio() { return JSON.stringify(this.marcadas) !== JSON.stringify(this.guardadas); },
        descartar() {
          this.marcadas = [...this.guardadas];
          this.otras = this.guardadas.filter(v => !esComun(v));
          this.error = '';
        },
        async guardar() {
          if (this.enviando || !this.cambio()) return;
          if (!this.marcadas.length) {
            this.error = 'Marque al menos un billete o una moneda para el conteo de la caja.';
            return;
          }
          this.enviando = true;
          this.error = '';
          try {
            const r = await api('/api/config', { method: 'PUT', body: { denominaciones: [...this.marcadas] } });
            this.guardadas = denominacionesDe(r && r.denominaciones);
            this.marcadas = [...this.guardadas];
            this.otras = [...new Set([...this.otras, ...this.guardadas.filter(v => !esComun(v))])].sort((a, b) => b - a);
            avisar('Billetes y monedas guardados', {
              detalle: `Al cerrar la caja se cuentan ${plural(this.guardadas.length, 'denominación', 'denominaciones')}.`,
            });
          } catch (e) {
            if (esDeDatos(e)) this.error = e.message;
            else avisarError(e);
          } finally {
            this.enviando = false;
          }
        },
      };
    });

    /* ================================================================================================================
       Mi contraseña (CF6): las mismas reglas del diálogo «Mi contraseña» del menú de la persona
       ================================================================================================================ */
    Alpine.data('miClaveConfig', () => ({
      actual: '',
      nueva: '',
      repetir: '',
      ver: false,
      error: '',
      campo: '',
      enviando: false,
      minimo: Number(datos().minimo) || 8,

      _falla(texto, campo) {
        this.error = texto;
        this.campo = campo;
        this.$nextTick(() => { if (this.$refs[campo]) this.$refs[campo].focus(); });
      },
      async guardar() {
        if (this.enviando) return;
        if (!this.actual) return this._falla('Escriba su contraseña actual.', 'actual');
        if (this.nueva.length < this.minimo) return this._falla(`La contraseña nueva debe tener al menos ${this.minimo} caracteres.`, 'nueva');
        if (this.nueva === this.actual) return this._falla('La contraseña nueva debe ser distinta de la actual.', 'nueva');
        if (this.nueva !== this.repetir) return this._falla('Las dos contraseñas nuevas no coinciden.', 'repetir');
        this.enviando = true;
        this.error = '';
        this.campo = '';
        try {
          await api('/api/mi-clave', { method: 'POST', body: { actual: this.actual, nueva: this.nueva } });
          this.actual = this.nueva = this.repetir = '';
          this.ver = false;
          avisar('Contraseña cambiada', { detalle: 'Si tenía el programa abierto en otro computador, allá tendrá que volver a entrar.' });
        } catch (e) {
          if (esDeDatos(e)) this._falla(e.message, /actual/i.test(e.message) ? 'actual' : 'nueva');
          else avisarError(e);
        } finally {
          this.enviando = false;
        }
      },
    }));
  });
})();
