# Resumen ejecutivo

Contabilidad Prontoenvíos · versión 1.1.0 · estado al 10 de diciembre de 2026

## El problema

La oficina, un punto de correo certificado (Certipostal), llevaba la caja diaria y los ingresos y egresos del mes en
libros de Excel: «CONTROL CAJA DIARIA», con una hoja por día, e «INGRESOS Y EGRESOS» de cada mes. Los libros se
copiaban de un mes a otro y arrastraban restos del anterior, había hojas sin el mes en el nombre, la cartera (ventas a
crédito y abonos) se llevaba aparte y los saldos de efectivo, Nequi y bancos no salían solos. Cerrar un mes o saber
cuánto debe cada cliente tomaba tiempo y dependía de quien conocía los libros.

## Qué hace el programa

- **Caja del día:** cada venta se registra pasando la pistola por la guía; la forma de pago se elige con F1 a F9
  (efectivo, Nequi, bancos, crédito). Avisa las guías repetidas. Cuadre y cierre del día con conteo del efectivo.
- **Gastos** con su soporte (foto, PDF o escaneado en el computador principal) y comprobantes de egreso numerados.
- **Cartera:** ventas a crédito, pagos y abonos parciales, estado de cuenta por cliente y texto de recordatorio.
- **Cuentas:** efectivo, Nequi y bancos, con saldos calculados a partir de los movimientos y verificación contra el
  saldo real.
- **Informes y cierre de mes,** libros de Excel y documentos para imprimir.
- **Importación** de los libros de Excel antiguos y de los reportes de Certipostal, con vista previa y opción de
  deshacer.
- **Copias de seguridad** automáticas y recuperación.
- **Usuarios** con rol de administración o de caja. Quien administra decide qué ve el cajero: informes, bancos y Nequi,
  movimientos de otros días y cartera completa.
- **Manual de uso** en PDF y ayuda dentro del programa.

## Dónde está hoy

- La versión 1.1.0 está instalada en el portátil de la oficina, que hace de **computador principal**: guarda la base,
  los soportes y las copias.
- **La historia de los libros de Excel y de la memoria USB de la oficina quedó migrada** al programa.
- Los demás computadores se conectan como **cajas por la red local**. No guardan datos y no necesitan internet: basta
  el router.
- La propietaria creó las cuentas de usuario: dos con rol de administración y una de caja.
- El rol decide lo que cada persona puede hacer, no el computador desde el que entra. Lo único que funciona solo en el
  principal es escanear con el escáner, los cuadros de Windows para elegir carpetas o archivos, abrir carpetas del
  programa, recuperar una copia desde un archivo y «¿Olvidó su contraseña?».
- El portátil quedó configurado para no suspenderse (la pantalla sí se apaga), para seguir trabajando con la tapa
  cerrada y para abrir Contabilidad al entrar a Windows. El detalle está en
  [PLANES_A_FUTURO.md](PLANES_A_FUTURO.md#11-lo-que-quedó-configurado-el-10-de-diciembre-de-2026).

## Cómo está hecho

- Python 3.14 portátil (la versión embebida oficial, dentro de la carpeta del programa: no se instala nada en Windows),
  FastAPI y uvicorn, plantillas Jinja2 y Alpine.js sin compilación, y SQLite en modo WAL.
- No usa internet ni recursos externos: fuentes, íconos y librerías van dentro del programa.
- Instalador propio que se lleva en una memoria USB. En las cajas no pide permisos de administrador; en el principal
  pide permiso una vez, para la regla del firewall.
- Unas 2.000 pruebas automáticas (pytest).
- Se abre con un acceso directo a `pythonw.exe` (firmado por la Python Software Foundation) porque el Control
  inteligente de aplicaciones de Windows bloquea los `.exe` propios sin firma.

## Riesgos y cómo se cubren

| Riesgo | Cómo se cubre hoy | Qué falta |
|---|---|---|
| El principal se suspende, se apaga o alguien cierra su ventana | No se suspende; abre Contabilidad al entrar a Windows; tiene su propia batería | Horas activas de Windows Update; procedimiento escrito (PLANES_A_FUTURO.md, 1.5) |
| Se pierde o se daña el portátil | Copias automáticas, pero dentro del mismo portátil | **Configurar la segunda copia en OneDrive o en una memoria USB** (prioridad alta) |
| Corte de luz | El portátil sigue con batería e hiberna al 5 % | UPS para el router y el módem de fibra |
| Se cae el internet | No afecta: la red local no lo necesita | — |
| Apagado brusco | La base queda íntegra (SQLite WAL); puede perderse lo último guardado | Revisar las últimas ventas después de un corte |
| Envíos repetidos por una conexión inestable | Cada envío lleva una marca única (`token_envio`): no se guarda dos veces | — |
| Acceso indebido | Usuarios con clave y rol; el firewall solo deja entrar al programa y solo en redes privadas; lo delicado funciona solo en el principal | Claves robustas; repositorio privado |
| Todo depende de un solo computador | — | Plan de nube (PLANES_A_FUTURO.md, sección 2) |

## Próximos pasos

1. Configurar la segunda copia de seguridad (OneDrive o memoria USB).
2. Poner un UPS al router y al módem, y fijar las horas activas de Windows Update.
3. Decidir si la oficina maneja una sola caja de efectivo o varias: cambia cómo se cierra el día.
4. Evaluar el paso a la nube (entre 5 y 10 USD al mes) y, más adelante, el modo sin conexión.

El detalle, con costos, fases y decisiones pendientes, está en [PLANES_A_FUTURO.md](PLANES_A_FUTURO.md).
