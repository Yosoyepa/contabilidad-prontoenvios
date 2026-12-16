/* Instalador de Contabilidad (docs/INSTALADOR.md): la página de la ventana del instalador.
   Habla con instalar.py por /api/* (con la clave de la página). Todo se maneja con el teclado: Enter hace la acción
   principal del paso, Escape vuelve atrás (o cierra en el primer paso) y Tab recorre los controles. Si la página se
   vuelve a cargar a mitad de un trabajo, sigue donde iba (/api/avance trae la operación y sus opciones). */
document.addEventListener('alpine:init', () => {
  const PERMISO = 'Windows le pedirá permiso para dejar entrar a las cajas de la oficina. Haga clic en Sí.';
  const QUITAR = 'Windows le pedirá permiso para quitar la entrada de las cajas. Haga clic en Sí.';
  const PUERTO = 8765;
  const ORDEN = {
    instalar: ['preparar', 'copiar', 'archivos', 'configuracion', 'accesos', 'registro', 'permiso', 'listo'],
    cambiar: ['configuracion', 'permiso', 'listo'],
    desinstalar: ['accesos', 'permiso', 'registro', 'archivos', 'listo'],
  };
  // Cómo quedó el computador si algo falla (lo dice el motor; «cerrado» y «caido» son del instalador mismo)
  const SUBTITULO_ERROR = {
    nada: 'No se cambió nada en este computador.',
    como_estaba: 'Contabilidad quedó como estaba: no se cambió nada.',
    parcial: 'Algunos pasos alcanzaron a hacerse. Vuelva a intentarlo para terminar.',
    cerrado: 'No se cambió nada en este computador.',
    caido: 'No se sabe hasta dónde alcanzó a llegar.',
  };
  const esperar = (ms) => new Promise((r) => setTimeout(r, ms));
  const escapar = (t) => String(t == null ? '' : t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const anfitrion = (url) => String(url || '').replace(/^https?:\/\//, '').replace(/[:/].*$/, '');
  const puertoDe = (url) => Number((String(url || '').match(/:(\d+)(\/|$)/) || [0, PUERTO])[1]);
  const visible = (e) => !!e && e.getClientRects().length > 0;
  // El pedido no llegó: el instalador ya no está (se cerró o se cayó). No es lo mismo que una respuesta con error.
  class SinInstalador extends Error {}

  Alpine.data('instalador', () => ({
    clave: document.querySelector('meta[name="clave"]').content,
    info: null,
    pantalla: 'cargando',
    operacion: 'instalar',
    accion: 'actualizar',
    reparar: null,
    modo: 'principal',
    cajas: true,
    permiso: null,
    busqueda: { estado: 'nada', hallados: [] },
    extra: [],
    elegido: '',
    texto: '',
    prueba: { estado: 'nada', mensaje: '' },
    avance: null,
    resultado: null,
    error: '',
    estadoError: 'nada',
    cerrada: '',
    volverA: 'confirmar',
    cerrando: { otra: '', sinVentana: false },
    trabajando: false,

    async init() {
      try {
        this.info = await this.api('GET', 'estado');
      } catch (e) {
        this.fallo('No se pudo abrir el instalador. Ciérrelo y vuelva a abrirlo.', 'cerrado');
        return;
      }
      document.title = this.info.desinstalar ? 'Desinstalar Contabilidad' : 'Instalar Contabilidad';
      this.cargarPermiso();
      let a = null;
      try { a = await this.api('GET', 'avance'); } catch (e) { /* sin trabajo empezado */ }
      if (a && a.operacion) {
        this.retomar(a);
        return;
      }
      const i = this.info.instalada;
      if (this.info.desinstalar) {
        this.operacion = 'desinstalar';
        this.ir(i ? 'desinstalar' : 'nada');
      } else if (i) {
        this.accion = this.puedeActualizar() ? 'actualizar' : 'cambiar';
        this.ir('inicio');
      } else {
        this.ir('uso');
      }
    },
    // La página se volvió a cargar con un trabajo empezado o terminado: se sigue donde iba, con sus opciones.
    retomar(a) {
      this.operacion = a.operacion;
      this.reparar = !!a.reparar;
      const o = a.opciones;
      if (o && typeof o === 'object') {
        this.modo = o.modo === 'caja' ? 'caja' : 'principal';
        this.cajas = !!o.cajas;
        const p = o.principal;
        if (this.modo === 'caja' && p && p.url) {
          this.extra = [{ url: p.url, ip: anfitrion(p.url), puerto: puertoDe(p.url), equipo: p.equipo || '',
            instancia: p.instancia || '', version: '', sinRespuesta: !p.instancia }];
          this.elegido = p.url;
        }
      }
      this.avance = a;
      if (!a.terminado) {
        this.trabajando = true;
        this.ir('progreso');
        this.seguir();
      } else if (a.error) {
        this.fallo(a.error, a.estado_error);
      } else {
        this.resultado = a.resultado;
        this.ir('final');
      }
    },

    // ------------------------------------------------------------------ servidor
    async api(metodo, nombre, datos) {
      let r;
      try {
        r = await fetch('/api/' + nombre, {
          method: metodo,
          headers: { 'X-Clave': this.clave, 'Content-Type': 'application/json' },
          body: metodo === 'POST' ? JSON.stringify(datos || {}) : undefined,
        });
      } catch (e) {
        throw new SinInstalador('sin instalador');
      }
      if (!r.ok) throw new Error('respuesta ' + r.status);
      return r.json();
    },
    async cargarPermiso() {
      for (let i = 0; i < 60; i++) {
        try {
          const p = await this.api('GET', 'permiso');
          if (p.cargado) { this.permiso = p; return; }
        } catch (e) { return; }
        await esperar(700);
      }
    },

    // Un texto con rutas, para x-html: las rutas se parten después de cada «\», nunca en mitad de una palabra
    // (R2-02). <wbr> no cambia el texto que se copia; overflow-wrap de .ruta queda solo para un tramo que no cabe.
    conCortes(t) { return escapar(t).replace(/\\/g, '\\<wbr>'); },

    // ------------------------------------------------------------------ navegación y teclado
    ir(p) {
      this.pantalla = p;
      this.enfocar();
    },
    // El foco va a la opción marcada (así las flechas cambian de opción), en la caja al campo del nombre si no hay
    // ninguna, o al botón principal del paso. Nunca a algo oculto o inactivo: sin dónde ponerlo (el avance), se suelta.
    // x-show muestra la pantalla un cuadro después: mientras siga oculta, se espera un poco y se vuelve a intentar.
    enfocar(intentos = 30) {
      const p = this.pantalla;
      const s = this.$root.querySelector('section[data-pantalla="' + p + '"]');
      if (!s) return;
      if (!visible(s)) {
        if (intentos > 0) setTimeout(() => { if (this.pantalla === p) this.enfocar(intentos - 1); }, 25);
        return;
      }
      const candidatos = [...s.querySelectorAll('input[type="radio"]:checked:not(:disabled)')];
      if (p === 'caja') candidatos.push(s.querySelector('#texto-principal'));
      candidatos.push(...s.querySelectorAll('.panel-pie .btn-primario:not(:disabled), .panel-pie .btn-peligro-lleno:not(:disabled)'));
      const f = candidatos.find(visible);
      if (f) f.focus();
      else if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
    },
    // Al mostrarse la ventana por primera vez, el navegador le quita el foco a la página: se vuelve a poner.
    alActivar() {
      setTimeout(() => {
        if (!document.activeElement || document.activeElement === document.body) this.enfocar();
      }, 0);
    },
    tecla(e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        this.escape();
      } else if (e.key === 'Enter' && !e.defaultPrevented && !e.altKey && !e.ctrlKey) {
        const t = e.target;
        if (t && (t.tagName === 'BUTTON' || t.tagName === 'A' || t.tagName === 'TEXTAREA' || (t.tagName === 'INPUT' && t.type === 'text'))) return;
        e.preventDefault();
        this.principal();
      }
    },
    principal() {
      const i = this.instalada();
      switch (this.pantalla) {
        case 'inicio':
          if (this.accion === 'actualizar' && this.puedeActualizar()) {
            this.operacion = 'actualizar';
            this.reparar = this.info.comparacion === 0;
            this.ir('confirmar');
          } else if (this.accion === 'cambiar') {
            this.operacion = 'cambiar';
            this.modo = i.modo;
            this.cajas = i.modo === 'principal' ? i.cajas : true;
            if (i.modo === 'caja' && i.principal) {
              this.extra = [{ url: i.principal, ip: anfitrion(i.principal), puerto: puertoDe(i.principal),
                equipo: i.equipo, instancia: i.instancia, version: '', actual: true }];
              this.elegido = i.principal;
            }
            this.ir('uso');
          } else if (this.accion === 'desinstalar') {
            this.operacion = 'desinstalar';
            this.ir('desinstalar');
          }
          break;
        case 'uso':
          if (this.modo === 'principal') {
            this.ir('principal');
          } else {
            this.ir('caja');
            if (this.busqueda.estado === 'nada') this.buscar();
          }
          break;
        case 'principal':
          this.ir('confirmar');
          break;
        case 'caja':
          if (this.elegido) this.ir('confirmar');
          break;
        case 'confirmar':
        case 'desinstalar':
          this.empezar();
          break;
        case 'cerrar':
          this.cerrarPrograma();
          break;
        case 'final':
          if (this.puedeAbrir()) this.abrir(); else this.salir();
          break;
        case 'error':
          if (this.puedeReintentar()) this.ir(this.operacion === 'desinstalar' ? 'desinstalar' : 'confirmar');
          else this.salir();
          break;
        case 'nada':
          this.salir();
          break;
      }
    },
    escape() {
      switch (this.pantalla) {
        case 'inicio': this.salir(); break;
        case 'uso': if (this.operacion === 'cambiar') this.ir('inicio'); else this.salir(); break;
        case 'principal': case 'caja': this.ir('uso'); break;
        case 'confirmar':
          if (this.operacion === 'actualizar') this.ir('inicio');
          else this.ir(this.modo === 'caja' ? 'caja' : 'principal');
          break;
        case 'desinstalar': if (this.info && this.info.desinstalar) this.salir(); else this.ir('inicio'); break;
        case 'cerrar': this.ir(this.volverA); break;
        case 'final': case 'error': case 'nada': this.salir(); break;
      }
    },
    // Edge en modo aplicación se cierra solo; una pestaña del navegador (sin Edge ni Chrome) no se puede cerrar desde
    // la página: entonces la página dice que ya se puede cerrar.
    async salir() {
      try { await this.api('POST', 'salir'); } catch (e) { /* el instalador ya se estaba cerrando */ }
      window.close();
      await esperar(400);
      this.cerrada = this.info && this.info.desinstalar ? 'El desinstalador se cerró' : 'El instalador se cerró';
      this.ir('cerrada');
    },
    async abrir() {
      try { await this.api('POST', 'abrir'); } catch (e) { /* idem */ }
      await esperar(1500);
      this.cerrada = 'Contabilidad se está abriendo';
      this.ir('cerrada');
    },

    // ------------------------------------------------------------------ pasos de la columna izquierda
    pasos() {
      // En «Qué hacer» todavía no se ha empezado nada: los pasos son los de la opción marcada.
      const enInicio = this.pantalla === 'inicio';
      const i = this.instalada();
      const modo = enInicio && i ? i.modo : this.modo;
      const segundo = modo === 'caja' ? 'Computador principal' : 'Cajas de la oficina';
      switch (enInicio ? this.accion : this.operacion) {
        case 'actualizar': return ['Qué hacer', 'Confirmar', this.esReparar() ? 'Reparación' : 'Actualización'];
        case 'cambiar': return ['Qué hacer', 'Uso del computador', segundo, 'Confirmar', 'Cambios'];
        case 'desinstalar':
          return this.info && this.info.desinstalar ? ['Confirmar', 'Desinstalación'] : ['Qué hacer', 'Confirmar', 'Desinstalación'];
        default: return ['Uso del computador', segundo, 'Confirmar', 'Instalación'];
      }
    },
    pasoActual() {
      const ultimo = this.pasos().length - 1;
      const cambiar = this.operacion === 'cambiar';
      switch (this.pantalla) {
        case 'inicio': return 0;
        case 'uso': return cambiar ? 1 : 0;
        case 'principal': case 'caja': return cambiar ? 2 : 1;
        case 'confirmar': case 'desinstalar': case 'cerrar': return ultimo - 1;
        case 'progreso': case 'error': return ultimo;
        case 'final': return ultimo + 1;
        case 'cerrada': return this.resultado ? ultimo + 1 : -1;
        default: return -1;
      }
    },

    // ------------------------------------------------------------------ lo instalado
    instalada() { return this.info ? this.info.instalada : null; },
    // Reparar = actualizar con la misma versión. Se fija al elegirlo (y viene en el avance), porque al terminar la
    // versión instalada ya es la del paquete.
    esReparar() {
      if (this.reparar !== null) return this.reparar;
      return !!(this.info && this.info.instalada && this.info.comparacion === 0);
    },
    modoTexto(modo, cajas, equipo, principal) {
      if (modo === 'caja') return 'Caja de ' + (equipo || anfitrion(principal) || 'el computador principal');
      return cajas ? 'Computador principal, con cajas' : 'Computador principal, sin cajas';
    },
    describirInstalada() {
      const i = this.instalada();
      if (!i) return '';
      return 'Versión ' + (i.version || 'desconocida') + ' · ' + this.modoTexto(i.modo, i.cajas, i.equipo, i.principal);
    },
    puedeActualizar() {
      return !!(this.info && this.info.instalada && !this.info.desde_la_instalacion && this.info.comparacion <= 0);
    },
    textoActualizar() {
      if (!this.info) return '';
      return this.esReparar() ? 'Reparar' : 'Actualizar a la versión ' + this.info.version;
    },
    explicarActualizar() {
      const i = this.instalada();
      if (!i) return '';
      if (this.info.desde_la_instalacion) return 'Para actualizar, abra el instalador nuevo («Instalar Contabilidad»).';
      if (this.info.comparacion > 0) return 'Ya está instalada una versión más nueva (' + i.version + ').';
      if (!i.completa) return 'Faltan archivos del programa: se vuelven a copiar. Los datos y la configuración se conservan.';
      if (this.info.comparacion === 0) return 'Vuelve a copiar los archivos del programa. Los datos y la configuración se conservan.';
      return 'Se reemplazan los archivos del programa. Los datos y la configuración se conservan.';
    },
    esModoActual(m) {
      const i = this.instalada();
      return this.operacion === 'cambiar' && !!i && i.modo === m;
    },

    // ------------------------------------------------------------------ computador principal
    // El nombre y la dirección con la que las cajas lo encuentran: solo las de las redes de la oficina (no las de
    // adaptadores virtuales o de la zona con cobertura inalámbrica móvil, R2-05).
    describirEquipo() {
      if (!this.info) return '';
      const p = this.permiso;
      const ips = p && p.cargado && p.redes ? [...new Set(p.redes.flatMap((r) => r.ips || []))] : [];
      return this.info.equipo.equipo + (ips.length ? ' (' + ips.join(', ') + ')' : '');
    },
    describirRedes() {
      const p = this.permiso;
      if (!p || !p.cargado) return 'Revisando…';
      if (!p.consultado) return 'No se pudo revisar';
      if (!p.redes || !p.redes.length) return 'Sin red conectada';
      const tipo = { Public: 'pública', Private: 'privada', DomainAuthenticated: 'de dominio' };
      return p.redes.map((r) => (r.nombre || r.interfaz) + ' (' + (tipo[r.categoria] || r.categoria) + ')').join(', ');
    },
    permisoListo() { return !!(this.permiso && this.permiso.cargado && this.permiso.listo); },
    publicas() { return this.permiso && this.permiso.publicas ? this.permiso.publicas.map((n) => '«' + n + '»') : []; },
    textoPublicas() {
      const n = this.publicas();
      if (!n.length) return '';
      if (n.length === 1) {
        return 'La red ' + n[0] + ' está como pública, y así Windows no deja entrar a otros computadores. Con el permiso pasa a privada, como corresponde a la red de la oficina.';
      }
      return 'Las redes ' + n.slice(0, -1).join(', ') + ' y ' + n[n.length - 1] + ' están como públicas, y así Windows no deja entrar a otros computadores. Con el permiso pasan a privadas, como corresponde a la red de la oficina.';
    },

    // ------------------------------------------------------------------ caja: buscar el principal
    // La copia instalada en este computador nunca sale: una caja no puede trabajar con su propia contabilidad (H4).
    hallados() {
      const vistos = new Set();
      return [...this.busqueda.hallados, ...this.extra].filter((h) => !h.propia && !vistos.has(h.url) && vistos.add(h.url));
    },
    soloPropia() {
      return this.busqueda.estado === 'listo' && !this.hallados().length && this.busqueda.hallados.some((h) => h.propia);
    },
    direccion(h) { return h.ip + (h.puerto && h.puerto !== PUERTO ? ':' + h.puerto : ''); },
    // El nombre del computador si se sabe y no es lo mismo que su dirección; si no, la dirección (sin el puerto de
    // siempre).
    nombreDe(h) { return h.equipo || this.direccion(h); },
    conNombre(h) { return !!h.equipo && h.equipo.toLowerCase() !== String(h.ip).toLowerCase(); },
    describirHallado(h) {
      if (h.sinRespuesta) return 'No respondió a la prueba. La caja lo buscará cada vez que se abra.';
      const partes = [];
      if (this.conNombre(h)) partes.push(this.direccion(h));
      if (h.version) partes.push('Contabilidad ' + h.version);
      if (h.este) partes.push('este computador');
      return partes.join(' · ');
    },
    principalElegido() { return this.hallados().find((h) => h.url === this.elegido) || null; },
    async buscar() {
      this.busqueda = { estado: 'buscando', hallados: [] };
      const actual = this.extra.find((x) => x.actual) || null;
      const [r, prueba] = await Promise.all([
        this.api('POST', 'buscar').catch(() => null),
        actual ? this.api('POST', 'probar', { texto: actual.url }).catch(() => null) : null,
      ]);
      let hallados = r && r.hallados ? r.hallados : [];
      if (actual) hallados = this.revisarActual(actual, prueba, hallados);
      this.busqueda = { estado: 'listo', hallados };
      // Si aparece uno solo, queda elegido; pero no uno que está en este mismo computador: eso lo elige la persona.
      const otros = hallados.filter((h) => !h.propia);
      if (!this.elegido && otros.length === 1 && !otros[0].este) this.elegido = otros[0].url;
      if (this.elegido && !this.hallados().some((h) => h.url === this.elegido)) this.elegido = '';
      if (this.pantalla === 'caja') this.$nextTick(() => this.enfocarCaja());
    },
    // Al cambiar opciones de una caja, el computador principal de ahora se prueba en su dirección. Si responde, sale con
    // sus datos al día; si no, pero la búsqueda lo encontró en otra dirección (la misma contabilidad), queda esa.
    revisarActual(actual, prueba, hallados) {
      const respondio = prueba && prueba.hallados
        ? prueba.hallados.find((h) => !actual.instancia || h.instancia === actual.instancia) : null;
      const mismo = hallados.find((h) => h.url === actual.url || (actual.instancia && h.instancia === actual.instancia));
      if (respondio) {
        Object.assign(actual, { ip: respondio.ip, puerto: respondio.puerto, equipo: respondio.equipo || actual.equipo,
          version: respondio.version, sinRespuesta: false });
        return mismo ? hallados.filter((h) => h !== mismo) : hallados;
      }
      if (mismo) {
        mismo.actual = true;
        this.extra = this.extra.filter((x) => x !== actual);
        if (this.elegido === actual.url) this.elegido = mismo.url;
        return hallados;
      }
      actual.sinRespuesta = true;
      return hallados;
    },
    // Terminada la búsqueda, el foco va a la opción marcada (o a la primera); no se le quita a quien está escribiendo.
    // x-show muestra la lista un cuadro después: mientras siga oculta, se espera un poco y se vuelve a intentar.
    enfocarCaja(intentos = 30) {
      const s = this.$root.querySelector('section[data-pantalla="caja"]');
      const activo = document.activeElement;
      if (!s || this.pantalla !== 'caja' || (activo && activo.id === 'texto-principal' && this.texto.trim())) return;
      const opcion = s.querySelector('input[name="principal"]:checked') || s.querySelector('input[name="principal"]');
      if (opcion && !visible(opcion) && intentos > 0) {
        setTimeout(() => this.enfocarCaja(intentos - 1), 25);
        return;
      }
      const f = [opcion, s.querySelector('#texto-principal')].find(visible);
      if (f) f.focus();
    },
    async probar() {
      const texto = this.texto.trim();
      if (!texto) {
        this.prueba = { estado: 'error', mensaje: 'Escriba el nombre o la dirección del computador principal.' };
        return;
      }
      this.prueba = { estado: 'probando', mensaje: '' };
      let r;
      try {
        r = await this.api('POST', 'probar', { texto });
      } catch (e) {
        this.prueba = { estado: 'error', mensaje: e instanceof SinInstalador
          ? 'El instalador se cerró. Vuelva a abrir «Instalar Contabilidad».' : 'No se pudo probar. Vuelva a intentarlo.' };
        return;
      }
      if (r.error) {
        this.prueba = { estado: 'error', mensaje: r.error };
        return;
      }
      const actual = this.extra.find((x) => x.actual);
      const respondieron = r.hallados || [];
      const h = respondieron.find((x) => !x.propia);
      if (!h && respondieron.length) {
        this.prueba = { estado: 'error', mensaje: 'Esa es la contabilidad de este mismo computador. Una caja trabaja con la de otro: escriba el nombre o la dirección del computador principal.' };
        return;
      }
      if (h) {
        h.actual = !!actual && (actual.url === h.url || (!!actual.instancia && actual.instancia === h.instancia));
        this.extra = this.extra.filter((x) => x.url !== h.url && !(h.actual && x.actual) && (!x.sinRespuesta || x.actual)).concat([h]);
        this.elegido = h.url;
        this.prueba = { estado: 'hallado', mensaje: 'Respondió ' + this.nombreDe(h) + (h.version ? ', con Contabilidad ' + h.version : '') + '. Quedó elegido.' };
        return;
      }
      // No respondió. Si ya hay elegido uno que sí responde, se queda ese.
      const antes = this.principalElegido();
      if (antes && !antes.sinRespuesta) {
        this.prueba = { estado: 'sin-respuesta', mensaje: 'No respondió. Sigue elegido «' + this.nombreDe(antes) + '».' };
        return;
      }
      const sin = { url: r.url, ip: anfitrion(r.url), puerto: puertoDe(r.url), equipo: '', instancia: '', version: '', sinRespuesta: true };
      this.extra = this.extra.filter((x) => x.url !== r.url && (!x.sinRespuesta || x.actual)).concat([sin]);
      this.elegido = r.url;
      this.prueba = { estado: 'sin-respuesta', mensaje: 'No respondió. Revise que esté encendido y con Contabilidad abierta.' };
    },

    // ------------------------------------------------------------------ confirmar
    describirElegido() {
      const h = this.principalElegido();
      if (!h) return this.elegido;
      return this.conNombre(h) ? h.equipo + ' (' + this.direccion(h) + ')' : this.direccion(h);
    },
    equipoElegido() {
      const h = this.principalElegido();
      return h && (!h.sinRespuesta || h.actual) ? h.equipo || '' : '';
    },
    tituloConfirmar() {
      if (this.operacion === 'actualizar') return this.esReparar() ? 'Reparar Contabilidad' : 'Actualizar Contabilidad';
      if (this.operacion === 'cambiar') return 'Revise los cambios';
      return 'Todo listo para instalar';
    },
    notaConfirmar() {
      if (this.operacion === 'actualizar') return 'Se reemplazan los archivos del programa. Los datos y la configuración no se tocan.';
      if (this.operacion === 'cambiar') return 'Si todo está bien, haga clic en «' + this.botonConfirmar() + '».';
      return 'Revise los datos y haga clic en «' + this.botonConfirmar() + '».';
    },
    botonConfirmar() {
      if (this.operacion === 'actualizar') return this.esReparar() ? 'Reparar' : 'Actualizar';
      if (this.operacion === 'cambiar') return 'Guardar los cambios';
      return 'Instalar';
    },
    filasConfirmar() {
      if (!this.info) return [];
      const i = this.instalada();
      if (this.operacion === 'actualizar') {
        return [
          ['Versión', this.esReparar() ? this.info.version + ' (se vuelve a copiar)' : (i.version || '?') + ' → ' + this.info.version],
          ['Uso', this.modoTexto(i.modo, i.cajas, i.equipo, i.principal)],
          ['Carpeta', i.carpeta],
          ['Datos y configuración', 'Se conservan'],
        ];
      }
      if (this.operacion === 'cambiar') {
        const filas = [
          ['Antes', this.modoTexto(i.modo, i.cajas, i.equipo, i.principal)],
          ['Ahora', this.modoTexto(this.modo, this.modo === 'principal' && this.cajas, this.equipoElegido(), this.elegido)],
        ];
        if (this.modo === 'caja') filas.push(['Computador principal', this.describirElegido()]);
        filas.push(['Carpeta', i.carpeta]);
        return filas;
      }
      // La versión ya está a la izquierda, bajo «Contabilidad»: así caben los avisos sin bajar (H3).
      return [
        ['Uso', this.modo === 'caja' ? 'Caja' : 'Computador principal'],
        this.modo === 'caja' ? ['Computador principal', this.describirElegido()]
          : ['Cajas', this.cajas ? 'Se conectarán a este computador' : 'No se conectarán'],
        ['Carpeta', this.info.destino],
        ['Accesos directos', 'Escritorio y menú Inicio'],
      ];
    },
    avisosConfirmar() {
      if (!this.info) return [];
      const i = this.instalada();
      const avisos = [];
      const cambia = this.operacion === 'instalar' || this.operacion === 'cambiar';
      if (cambia && this.modo === 'principal' && this.cajas && !this.permisoListo()) {
        avisos.push({ tipo: 'info', fuerte: true, accion: true, texto: PERMISO });
      }
      if (this.operacion === 'cambiar' && (this.modo === 'caja' || !this.cajas) && this.permiso && this.permiso.regla) {
        avisos.push({ tipo: 'info', fuerte: true, accion: true, texto: QUITAR });
      }
      if (this.operacion === 'instalar' && this.modo === 'principal' && this.info.datos_en_destino) {
        avisos.push({ tipo: 'info', texto: 'En la carpeta ya hay datos de Contabilidad de una instalación anterior: se usarán.' });
      }
      const otra = this.operacion === 'instalar' && this.info.otras_copias && this.info.otras_copias[0];
      if (otra) {
        const ahora = this.modo === 'caja' ? 'la caja, que trabaja con los datos del computador principal.'
          : 'la copia nueva, ' + (this.info.datos_en_destino ? 'con los datos que ya hay en su carpeta.' : 'que empieza sin datos.');
        avisos.push({ tipo: 'alerta', titulo: 'Ya hay otra copia de Contabilidad con datos',
          texto: 'Sus datos, en «' + otra.datos + '», no se tocan. El acceso directo «Contabilidad» pasará a abrir ' + ahora });
      }
      if (this.operacion === 'cambiar' && i.modo === 'principal' && this.modo === 'caja' && i.tiene_datos) {
        avisos.push({ tipo: 'alerta', texto: 'Los datos de este computador se conservan en «' + i.datos + '», pero la caja trabaja con los del computador principal.' });
      }
      if (this.operacion === 'cambiar' && i.modo === 'caja' && this.modo === 'principal') {
        if (i.tiene_datos) {
          avisos.push({ tipo: 'alerta', titulo: 'Vuelve la contabilidad que había antes en este computador',
            texto: 'Está en «' + i.datos + '». Lo registrado desde la caja quedó en el computador principal.' });
        } else {
          avisos.push({ tipo: 'info', texto: 'Este computador empezará con una contabilidad propia, vacía.' });
        }
      }
      const h = this.principalElegido();
      if (cambia && this.modo === 'caja' && h && h.sinRespuesta) {
        avisos.push({ tipo: 'alerta', texto: 'El computador principal no respondió a la prueba. La caja lo buscará cada vez que se abra.' });
      }
      // Primero lo que habrá que hacer al hacer clic en el botón (el permiso de Windows) y después lo que pide atención:
      // así los dos se ven sin bajar (H3).
      const orden = (a) => (a.accion ? 0 : a.tipo === 'alerta' ? 1 : 2);
      return avisos.sort((x, y) => orden(x) - orden(y));
    },
    opciones() {
      if (this.operacion !== 'instalar' && this.operacion !== 'cambiar') return null;
      const o = { modo: this.modo, cajas: this.modo === 'principal' && this.cajas };
      if (this.modo === 'caja') {
        const h = this.principalElegido();
        o.principal = { url: this.elegido, instancia: h ? h.instancia || '' : '', equipo: this.equipoElegido() };
      }
      return o;
    },

    // ------------------------------------------------------------------ trabajar
    // Antes de empezar, Contabilidad debe estar cerrada: la copia instalada y, al instalar o actualizar, la otra copia
    // con datos que hoy abre el acceso directo (su base de datos está en uso y su acceso directo cambia, R2-03).
    hayQueCerrar(a) {
      if (a.abierto) return { otra: '' };
      const cambiaAcceso = this.operacion === 'instalar' || this.operacion === 'actualizar';
      return cambiaAcceso && a.otras && a.otras.length ? { otra: a.otras[0] } : null;
    },
    async empezar() {
      if (this.trabajando) return;
      let r;
      try {
        const cerrar = this.hayQueCerrar(await this.api('GET', 'abierto'));
        if (cerrar) {
          this.cerrando = { otra: cerrar.otra, sinVentana: false };
          this.volverA = this.pantalla;
          this.ir('cerrar');
          this.esperarCierre();
          return;
        }
        r = await this.api('POST', 'iniciar', { operacion: this.operacion, opciones: this.opciones() });
      } catch (e) {
        if (e instanceof SinInstalador) this.caido(false);
        else this.fallo('No se pudo empezar. Vuelva a intentarlo.', 'nada');
        return;
      }
      if (r.error) {
        this.fallo(r.error, 'nada');
        return;
      }
      this.trabajando = true;
      this.avance = { porcentaje: 0, etapa: 'preparar', texto: 'Preparando…', hecho: 0, total: 0 };
      this.ir('progreso');
      this.seguir();
    },
    async seguir() {
      let fallos = 0;
      while (this.trabajando) {
        await esperar(250);
        let a;
        try {
          a = await this.api('GET', 'avance');
          fallos = 0;
        } catch (e) {
          if (++fallos < 20) continue;
          this.trabajando = false;
          this.caido(true);
          return;
        }
        this.avance = a;
        if (a.terminado) {
          this.trabajando = false;
          if (a.error) {
            this.fallo(a.error, a.estado_error);
          } else {
            this.resultado = a.resultado;
            await esperar(300);
            this.ir('final');
          }
        }
      }
    },
    async esperarCierre() {
      let fallos = 0;
      while (this.pantalla === 'cerrar') {
        await esperar(800);
        if (this.pantalla !== 'cerrar') return;
        try {
          const a = await this.api('GET', 'abierto');
          fallos = 0;
          if (!this.hayQueCerrar(a)) {
            this.ir(this.volverA);
            this.empezar();
            return;
          }
        } catch (e) {
          if (e instanceof SinInstalador && ++fallos >= 10) {
            this.caido(false);
            return;
          }
        }
      }
    },
    // Si no se encontró qué cerrar (por ejemplo, una caja detenida en su cuadro «Reintentar / Cancelar»), se dice (H6).
    async cerrarPrograma() {
      let r = null;
      try { r = await this.api('POST', 'cerrar-programa'); } catch (e) { /* se sigue esperando */ }
      this.cerrando.sinVentana = !!r && r.ok === false;
    },

    // ------------------------------------------------------------------ error
    fallo(texto, estado) {
      this.error = texto;
      this.estadoError = SUBTITULO_ERROR[estado] ? estado : 'parcial';
      this.ir('error');
    },
    // El instalador ya no responde: «Volver a intentar» no serviría; hay que volver a abrirlo.
    caido(trabajando) {
      const volver = this.info && this.info.desinstalar
        ? 'vuelva a abrirlo desde Configuración > Aplicaciones > Aplicaciones instaladas'
        : 'vuelva a abrir «Instalar Contabilidad»';
      if (trabajando) this.fallo('El instalador dejó de responder antes de terminar. Para ver cómo quedó, ' + volver + '.', 'caido');
      else this.fallo('El instalador se cerró. Para seguir, ' + volver + '.', 'cerrado');
    },
    puedeReintentar() { return !!this.info && this.estadoError !== 'cerrado' && this.estadoError !== 'caido'; },
    tituloError() {
      if (!this.info) return 'No se pudo abrir el instalador';
      if (this.estadoError === 'parcial' || this.estadoError === 'caido') return 'No se pudo terminar';
      switch (this.operacion) {
        case 'actualizar': return this.esReparar() ? 'No se pudo reparar' : 'No se pudo actualizar';
        case 'cambiar': return 'No se pudieron guardar los cambios';
        case 'desinstalar': return 'No se pudo desinstalar';
        default: return 'No se pudo instalar';
      }
    },
    subtituloError() { return SUBTITULO_ERROR[this.estadoError] || ''; },

    // ------------------------------------------------------------------ avance
    tituloAvance() {
      switch (this.operacion) {
        case 'actualizar': return this.esReparar() ? 'Reparando Contabilidad' : 'Actualizando Contabilidad';
        case 'cambiar': return 'Guardando los cambios';
        case 'desinstalar': return 'Desinstalando Contabilidad';
        default: return 'Instalando Contabilidad';
      }
    },
    // Mientras Windows pide el permiso, lo que hay que hacer va en el aviso de abajo (una sola vez).
    textoAvance() {
      const a = this.avance;
      if (!a) return '';
      return a.etapa === 'permiso' && !a.terminado ? 'Esperando el permiso de Windows…' : a.texto;
    },
    mb(n) { return Math.max(0, Math.round((n || 0) / 1048576)).toLocaleString('es-CO'); },
    describirCopia() { return this.avance ? this.mb(this.avance.hecho) + ' de ' + this.mb(this.avance.total) + ' MB' : ''; },
    hayPermisoEnJuego() {
      if (this.operacion === 'instalar') return this.modo === 'principal' && this.cajas && !this.permisoListo();
      if (this.operacion === 'cambiar') {
        if (this.modo === 'principal' && this.cajas) return !this.permisoListo();
        return !!(this.permiso && this.permiso.regla);
      }
      if (this.operacion === 'desinstalar') return !!(this.permiso && this.permiso.regla);
      return false;
    },
    etapasAvance() {
      const quitar = this.operacion === 'desinstalar' || (this.operacion === 'cambiar' && !(this.modo === 'principal' && this.cajas));
      const permiso = { clave: 'permiso', texto: quitar ? 'Quitar la entrada de las cajas' : 'Permiso para las cajas' };
      const a = this.avance || {};
      const conPermiso = this.hayPermisoEnJuego() || (a.etapas || []).includes('permiso');
      let lista;
      if (this.operacion === 'desinstalar') {
        lista = [{ clave: 'accesos', texto: 'Quitar los accesos directos' }];
        if (conPermiso) lista.push(permiso);
        lista.push({ clave: 'registro', texto: 'Quitar el programa de la lista de Windows' }, { clave: 'archivos', texto: 'Quitar los archivos del programa' });
      } else if (this.operacion === 'cambiar') {
        lista = [{ clave: 'configuracion', texto: 'Guardar las opciones' }];
        if (conPermiso) lista.push(permiso);
      } else {
        lista = [{ clave: 'copiar', texto: 'Copiar los archivos del programa' }, { clave: 'accesos', texto: 'Crear los accesos directos' },
          { clave: 'registro', texto: 'Registrar el programa en Windows' }];
        if (conPermiso) lista.push(permiso);
      }
      const orden = ORDEN[this.operacion === 'actualizar' ? 'instalar' : this.operacion];
      let actual = a.terminado ? orden.length : orden.indexOf(a.etapa);
      if (a.etapa === 'preparar') actual = orden.indexOf('copiar');
      return lista.map((e) => {
        const pos = orden.indexOf(e.clave);
        const clase = pos < actual ? 'estado-bien' : (pos === actual || (e.clave === 'copiar' && a.etapa === 'archivos')) ? 'estado-activo' : '';
        return { ...e, clase };
      });
    },

    // ------------------------------------------------------------------ final
    puedeAbrir() { return !!this.resultado && this.operacion !== 'desinstalar'; },
    tituloFinal() {
      switch (this.operacion) {
        case 'actualizar': return this.esReparar() ? 'Contabilidad quedó reparada' : 'Contabilidad quedó actualizada';
        case 'cambiar': return 'Cambios guardados';
        case 'desinstalar': return 'Contabilidad se desinstaló';
        default: return 'Contabilidad quedó instalada';
      }
    },
    notaFinal() {
      const r = this.resultado;
      if (!r) return '';
      if (this.operacion === 'desinstalar') return 'Se quitaron el programa, sus accesos directos y su entrada en Windows.';
      return 'Versión ' + r.version + ' · ' + this.modoTexto(r.modo, r.cajas, r.equipo_principal, r.principal);
    },
    // Con qué acceso directo se abre: los que se crearon de verdad (uno puede llamarse «Contabilidad (EU Logística
    // del Sur)» si ya había otro «Contabilidad» de otro programa).
    textoAccesos(r) {
      const l = r.accesos_lugares || [];
      const esc = l.find((a) => a.lugar === 'escritorio');
      const ini = l.find((a) => a.lugar === 'inicio');
      if (esc && ini) {
        return esc.nombre === ini.nombre
          ? 'El programa se abre con el acceso directo «' + esc.nombre + '» del Escritorio o del menú Inicio.'
          : 'El programa se abre con el acceso directo «' + esc.nombre + '» del Escritorio o con «' + ini.nombre + '» del menú Inicio.';
      }
      if (esc || ini) return 'El programa se abre con el acceso directo «' + (esc || ini).nombre + '» del ' + (esc ? 'Escritorio.' : 'menú Inicio.');
      return '';
    },
    avisosFinal() {
      const r = this.resultado;
      if (!r) return [];
      const avisos = [];
      if (this.operacion === 'desinstalar') {
        if (r.tiene_datos) avisos.push({ tipo: 'info', titulo: 'Los datos se conservaron', texto: 'Quedaron en la carpeta «' + r.datos + '». Bórrela usted si ya no los necesita.' });
        else if (r.quedan_datos) avisos.push({ tipo: 'info', texto: 'Quedó la carpeta «' + r.datos + '» con el registro del programa. Bórrela usted si ya no la necesita.' });
        if (r.permiso === 'no' || r.permiso === 'error') avisos.push({ tipo: 'alerta', texto: 'Windows no dio el permiso para quitar la entrada de las cajas: quedó en el Firewall de Windows, con el nombre «Contabilidad: cajas de la oficina».' });
        if (r.pendientes && r.pendientes.length) avisos.push({ tipo: 'info', texto: 'Los últimos archivos del programa se borran al cerrar esta ventana.' });
        return avisos;
      }
      const accesos = this.textoAccesos(r);
      if (accesos) avisos.push({ tipo: 'bien', texto: accesos });
      else avisos.push({ tipo: 'alerta', titulo: 'No se pudieron crear los accesos directos', texto: 'Vuelva a abrir este instalador y elija «Reparar».' });
      const otra = r.otras_copias && r.otras_copias[0];
      if (otra && r.modo === 'principal' && !r.tiene_datos) {
        avisos.push({ tipo: 'alerta', titulo: 'La contabilidad de la oficina quedó en la otra copia',
          texto: 'Está en «' + otra.datos + '». Para seguir con ella, cierre la otra copia de Contabilidad y, antes de abrir esta, copie lo que hay en esa carpeta a «' + r.datos + '»; o, al abrir esta, elija «Ya tengo una copia de seguridad» y recupere la más reciente.' });
      } else if (otra && r.modo === 'caja') {
        avisos.push({ tipo: 'info', texto: 'La contabilidad de la otra copia sigue en «' + otra.datos + '», sin cambios. Esta caja trabaja con la del computador principal.' });
      }
      if (r.modo === 'caja') {
        avisos.push({ tipo: 'info', texto: 'Para trabajar, el computador principal (' + (r.equipo_principal || anfitrion(r.principal)) + ') debe estar encendido y con Contabilidad abierta.' });
      } else if (r.pidio_cajas) {
        const nombre = this.info ? this.info.equipo.equipo : '';
        if (r.cajas && r.listo) {
          avisos.push({ tipo: 'info', titulo: 'Las cajas ya pueden conectarse a este computador', texto: 'Lo encuentran como ' + nombre + '. Manténgalo encendido y con Contabilidad abierta mientras ellas trabajan.' });
        } else if (r.permiso === 'no') {
          avisos.push({ tipo: 'alerta', titulo: 'Windows no dio el permiso para las cajas', texto: 'Las cajas todavía no pueden conectarse a este computador. Para darlo después, vuelva a abrir este instalador, elija «Cambiar opciones» y marque la casilla de las cajas.' });
        } else if (r.permiso === 'falta') {
          avisos.push({ tipo: 'alerta', titulo: 'Las cajas todavía no tienen permiso para entrar', texto: 'Para darlo, vuelva a abrir este instalador, elija «Cambiar opciones» y marque la casilla de las cajas.' });
        } else {
          avisos.push({ tipo: 'alerta', titulo: 'Las cajas todavía no pueden conectarse', texto: 'No se pudo dejar listo el permiso para las cajas. Vuelva a abrir este instalador y elija «Cambiar opciones»; si sigue igual, pida ayuda a quien administra el computador.' });
        }
      }
      if (r.permiso === 'quitado') avisos.push({ tipo: 'info', texto: 'Se quitó la entrada de las cajas en el Firewall de Windows.' });
      if (this.operacion === 'cambiar' && (r.permiso === 'no' || r.permiso === 'error') && !r.pidio_cajas) {
        avisos.push({ tipo: 'alerta', texto: 'Windows no dio el permiso para quitar la entrada de las cajas: quedó en el Firewall de Windows, con el nombre «Contabilidad: cajas de la oficina».' });
      }
      return avisos;
    },
  }));
});
