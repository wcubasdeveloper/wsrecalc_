# Recolección de Datos para el Subsidio (KM Comercial) — Cómo funciona, reglas y consideraciones

> Documento explicativo para **usuarios y jefatura de la ATU**.
> Describe, en lenguaje claro, cómo el sistema recolecta la información GPS de los buses,
> cómo se valida, cómo se calcula el **KM Comercial** que sustenta el **subsidio**, y qué
> reglas y consideraciones se aplican para que la cifra sea confiable y auditable.
>
> Última actualización: 2026-06-09.

---

## 1. ¿Qué es el KM Comercial y para qué sirve?

El **KM Comercial** es la cantidad de kilómetros que un vehículo (bus) recorre **prestando servicio
sobre su ruta autorizada**. Es la base para calcular el **subsidio** que corresponde a cada operador:
a mayor kilometraje válido en ruta, mayor reconocimiento económico.

Por eso el cálculo debe ser:
- **Justo:** contar solo el recorrido real sobre la ruta autorizada.
- **Confiable:** sin inflar ni perder kilómetros.
- **Auditable:** que cualquier cifra pueda ser explicada y reconstruida desde el dato original.

---

## 2. ¿De dónde sale la información? (Recolección)

El flujo de datos es el siguiente:

```
[Dispositivo GPS del bus]  →  [Proveedor GPS]  →  [Sistema de la ATU (WebSocket)]  →  [Base de datos]
        trama                    reenvía              valida y almacena                 guarda el posteo
```

1. **El dispositivo GPS** instalado en el bus emite una **trama** (un "posteo") cada pocos segundos.
   Cada trama contiene: identificador del equipo (IMEI), placa, ruta, sentido, coordenadas
   (latitud/longitud), velocidad y la **fecha/hora**.
2. **El proveedor GPS** (empresa que opera los equipos) reenvía esas tramas al sistema de la ATU
   mediante una conexión segura (con un **token** que lo identifica).
3. **El sistema de la ATU** recibe cada trama, la **valida** (ver sección 3) y, si es correcta,
   la **almacena** como dato crudo.
4. Sobre ese dato crudo se ejecuta luego el **cálculo del KM Comercial** (ver sección 4).

> **Importante:** el sistema **guarda el dato original tal como llega**. El cálculo del subsidio
> nunca modifica la trama original; trabaja sobre una copia. Esto permite **reconstruir** o
> **recalcular** cualquier día las veces que sea necesario, partiendo siempre de la fuente.

---

## 3. Control de calidad de las tramas (qué se acepta y qué se rechaza)

No toda trama que llega es válida. El sistema aplica validaciones para evitar **data basura**.
Cada trama recibida se **clasifica** (aceptada o, si se rechaza, con un **motivo**). Esto se registra
para poder **conciliar con cada proveedor** y demostrar dónde está la falla.

Se **rechaza** una trama, por ejemplo, cuando:

| Situación | Responsable |
|---|---|
| Formato del mensaje inválido | Proveedor GPS |
| Fecha/hora inválida o incoherente (anterior al inicio del viaje, o muy desfasada) | Proveedor GPS |
| Token que no corresponde o ruta no autorizada en el token | Proveedor GPS |
| IMEI o placa con formato inválido | Proveedor GPS |
| Coordenadas o velocidad inválidas | Proveedor GPS |
| **IMEI no registrado / no activo** en el padrón | Proveedor GPS |
| **Placa no coincide con el IMEI** registrado | Proveedor GPS |

> La mayoría de rechazos son responsabilidad del **proveedor GPS** (equipo mal configurado, datos
> mal enviados, padrón desactualizado). El sistema **deja evidencia** de cada caso para sustentar
> la conciliación y proteger el cálculo del subsidio frente a reclamos.

Además, el sistema lleva una **bitácora de conexiones** (quién se conectó, cuándo, con qué token,
cuántas tramas envió y cuándo se desconectó) y un **latido de actividad** que confirma que el
servicio estuvo operativo. Todo esto sirve para auditoría y conciliación.

---

## 4. Reglas del cálculo del KM Comercial

El KM Comercial **no** es simplemente "sumar lo que diga el GPS". Se aplican reglas para contar
**solo el recorrido real sobre la ruta** y descartar ruido. Las reglas son:

### 4.1 Qué es un "viaje"
Un viaje se identifica por la combinación **placa + hora de inicio del viaje**
(la "hora de inicio de viaje" que reporta el equipo). Todos los posteos con la misma placa y la
misma hora de inicio pertenecen al **mismo viaje**, aunque el viaje cruce la medianoche.

### 4.2 El buffer de la ruta (1 km)
Cada ruta autorizada tiene un **recorrido oficial** (una línea con sus puntos). Alrededor de esa
línea se define un **buffer de 1 km a cada lado**. Un posteo "**cuenta**" para el subsidio solo si
cae **dentro de ese buffer**. Esto permite una tolerancia razonable (desvíos por tráfico, calles
paralelas, imprecisión del GPS) sin contar recorridos que nada tienen que ver con la ruta.

### 4.3 Cómo se mide la distancia
Entre dos posteos consecutivos del mismo viaje se calcula la **distancia geográfica real** (fórmula
de Haversine, que considera la curvatura de la Tierra). La **suma** de esas distancias —contando solo
los tramos válidos dentro del buffer— es el **KM Comercial** del viaje.

### 4.4 Filtros que evitan inflar o ensuciar la cifra
Se **descartan** del conteo los tramos cuando:
- Hay un **vacío de tiempo** entre dos posteos seguidos de **más de 5 minutos** (`GAP_TIEMPO`):
  el tramo es demasiado disperso para confiar en él (reemplaza al antiguo filtro de salto por
  distancia de 2 km).
- La trama llega **muy tarde**: el desfase entre la hora del GPS (`FECHA_HORA_TRACK`) y la hora en que
  el servidor la registró (`FECHA_REGISTRO`) supera los **20 minutos** (`DELAY_REGISTRO`).
- El vehículo está **detenido** o el movimiento es **microscópico** (menos de ~10 m → ruido del GPS,
  `VELOCIDAD_CERO`).
- El posteo cae **fuera del buffer** de 1 km de la ruta (`FUERA_BUFFER`).

### 4.5 El sentido (Ida / Vuelta) se fija en el despacho
El **sentido despachado** (Ida/Vuelta) se toma de la **foto del despacho**: el sentido con que inició
el viaje (primera trama en `FECHORA_INI_VIAJE`). Si a mitad del viaje las tramas reportan un
**sentido distinto** al despachado, esas tramas **no se contabilizan** (`CAMBIO_SENTIDO`). Consecuencia:
**un despacho equivocado reduce el KM reconocido**. El buffer de 1 km sigue evaluándose contra el
recorrido oficial de la ruta.

### 4.6 Se descartan los "viajes basura"
Un "viaje" con **una sola trama** o **0 km** (producto de reinicios o ruido del equipo) **no se
considera**. Solo se registran viajes con recorrido real.

### 4.7 Adherencia / % en ruta
El cálculo guarda, además del KM, **cuántos posteos cayeron dentro y fuera del buffer**. El
**porcentaje de adherencia a la ruta** se evalúa después, cruzando contra la longitud de la ruta
autorizada. El KM Comercial en sí cuenta únicamente lo recorrido **dentro** del buffer.

---

## 5. ¿Cuándo se calcula?

El KM Comercial se calcula **por lotes, una vez al día**, reprocesando el **día anterior completo**.

¿Por qué al día siguiente y no en vivo?
- Para tener **todos los posteos del día**, incluida la cola de viajes que cruzan la medianoche.
- Para que el cálculo sea **estable y reproducible** (no depende del orden en que lleguen las tramas).



---

## 6. Garantías de confiabilidad

| Garantía | Cómo se asegura |
|---|---|
| **Cuadre exacto** | El total de KM de cada viaje (cabecera) es **igual** a la suma de sus tramos (detalle). Se verifica en cada carga. |
| **Sin duplicados** | Un mismo viaje (placa + hora de inicio) aparece **una sola vez**, aunque cruce la medianoche. |
| **Auditable** | Cada carga deja bitácora; cada trama recibida queda clasificada (aceptada/rechazada y motivo). |
| **Conciliable con proveedores** | Conexiones, tramas y rechazos quedan registrados para evidenciar fallas del proveedor GPS. |

---

## 7. Consideraciones y responsabilidades

- **La calidad del subsidio depende de la calidad de la data del proveedor GPS.** Si un equipo
  envía mal el sentido, coordenadas erróneas, o no postea, el sistema lo **filtra y deja evidencia**,
  pero esos kilómetros **no se reconocen**. La corrección está del lado del proveedor.
- **Rutas sin recorrido oficial cargado** no pueden calcular buffer; esos viajes quedan sin KM
  hasta que la geometría de la ruta esté disponible.
- **El porcentaje de adherencia** (cumplimiento de la ruta) se evalúa por separado, cruzando contra
  la longitud autorizada de cada ruta.
- **Tolerancia de 1 km:** el buffer da margen para tráfico y desvíos menores; recorridos fuera de
  ese margen no cuentan como servicio en ruta.


---

## 8. Glosario

| Término | Significado |
|---|---|
| **Trama / posteo** | Mensaje que envía el GPS del bus con su posición y datos en un instante. |
| **IMEI** | Identificador único del equipo GPS. |
| **KM Comercial** | Kilómetros recorridos válidamente dentro de la ruta autorizada (base del subsidio). |
| **buffer / buffer** | Franja de 1 km a cada lado del recorrido oficial de la ruta. |
| **Haversine** | Fórmula para medir la distancia real entre dos coordenadas. |
| **Sentido (I/V)** | Ida o Vuelta del recorrido. Se fija en el despacho; si una trama reporta un sentido distinto al despachado, no cuenta. |
| **Idempotente** | Que volver a ejecutar el mismo día reemplaza el resultado sin duplicar. |
| **Cuadre** | Que el total de la cabecera coincide exactamente con la suma del detalle. |
| **Conciliación** | Cruce con el proveedor GPS para evidenciar y atribuir fallas de data. |

---

> **En una frase:** el sistema recibe el GPS de los buses, **valida y guarda** cada dato sin
> alterarlo, y **una vez al día** reconstruye el **KM Comercial** contando solo el recorrido real
> dentro del buffer de la ruta — con reglas que evitan inflar o ensuciar la cifra, y dejando
> **evidencia auditable** de todo el proceso.
