# Manual de uso — Contabilidad Prontoenvíos

El manual de uso es un PDF con las pantallas del programa y, en cada paso, dónde hacer clic:

* **`Manual de uso.pdf`**, en la carpeta del programa (y en `docs\Manual de uso.pdf`).
* Dentro del programa: **Ayuda → Manual de uso (PDF)**, que lo abre en su propia ventana.

Este archivo solo deja por escrito, para quien mantenga el programa, las reglas con que se leen los libros de Excel.

## Cómo se leen los libros de Excel (reglas confirmadas con el negocio el 6 de diciembre de 2026)

No cambiarlas sin preguntarle a la dueña.

* **Caja diaria:** cada hoja es un día. EFECTIVO, NEQUI 1, NEQUI 2 y CRÉDITOS son la forma de pago de cada guía; si la
  hoja tiene una sola columna NEQUI, se toma como Nequi 1. **ENTREGAS** es dinero entregado a la propietaria: no cuenta
  como gasto.
* **Libro mensual:** lo de **CONTADOS** es venta en efectivo; las transferencias se toman de *control bancos* y los
  créditos de *CUENTAS POR COBRAR* (no se repiten en CONTADOS). Los totales de la hoja *ingresos y egresos* solo se
  comparan, para avisar si no cuadran.
* Una hoja de varios días (por ejemplo «3-4») se registra en el primer día.
* Una venta cuya guía ya está en el programa no se vuelve a importar.
* Un crédito queda como pagado solo si aparece su pago con la misma guía y el mismo valor; los demás quedan pendientes
  en Cartera.

## Volver a generar el manual

Después de cambiar el programa: `runtime\python\python.exe docs\manual\generar.py` (ver `docs\manual\LEEME.md`).
