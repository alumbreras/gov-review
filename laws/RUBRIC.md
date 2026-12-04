# Rúbrica (igual para todas las normas, sea quien sea el proponente)

## Reglas
- Mismo criterio para todos los partidos y mandatos. La rúbrica se aplica sin cambios.
- Cada afirmación lleva una de tres etiquetas: **[HECHO]** (con fuente y enlace), **[INFERENCIA]**
  (deducción explícita desde hechos) o **[VALORACIÓN]** (juicio, marcado como tal).
- «Indicios» y «efectos probables», nunca certezas. Si falta evidencia: «no se sabe».
- No reproducir textos de prensa: enlace, medio, orientación y un resumen propio de una o dos frases.
- No nombrar personas físicas privadas. Cargos públicos solo por su cargo y su acto público.
- Si no puedes verificar algo en una fuente, dilo. Prohibido inventar cifras, votaciones o citas.

## Ficha: esquema
Fichero `fichas/<id>.md` con frontmatter YAML:

```yaml
id: es-lo-1-2026
titulo: ...
ambito: estatal | autonomico | municipal
tipo: ley organica | ley | real decreto-ley | ordenanza | otro
estado: propuesta | en tramite | aprobada | publicada | derogada
fecha: AAAA-MM-DD
fuente_oficial: URL (BOE, Congreso, BOP, acta de pleno)
relevancia_clase: alta | media | baja
efecto_clase_trabajadora: -2 | -1 | 0 | 1 | 2 | incierto
confianza: baja | media | alta
verificado_por_humano: false
```

### A. Hechos
Qué dice la norma (puntos clave del texto, no la prensa), quién la promueve, estado y calendario, votación por
grupos (si consta). Solo [HECHO] con enlace.

### B. Argumentos
Tabla con columnas: posición (a favor / en contra) · argumento · fuente · medio · **orientación del medio** ·
tipo (dato / opinión / institucional). Mínimo: 2 medios de orientación distinta por cada lado y 1 fuente
técnica o institucional (AIReF, Banco de España, INE, CGPJ, universidades, etc.). Orientación según
`fuentes/medios.md`; si el medio no está, añádelo con justificación breve.

### C. Análisis de clase (redactar describiendo la medida SIN mencionar el partido proponente)
1. ¿Quién paga el coste (directo e indirecto)?
2. ¿Quién se beneficia?
3. Efecto sobre: trabajo asalariado · precarios/desempleados · autónomos y pequeños propietarios ·
   gran propiedad y capital · administración pública.
4. Efecto en la distribución de renta, riqueza y poder de negociación.
5. Corto frente a largo plazo, con la **mejor versión del argumento liberal/contrario** (steelman) y
   «qué evidencia lo refutaría».
6. Efecto sobre derechos o libertades y sobre quién los sufre en la práctica.
Si la norma tiene poca relevancia de clase, dilo (`relevancia_clase: baja`) y no fuerces el análisis.
Cierra con: puntuación `efecto_clase_trabajadora` (-2..+2 o «incierto»), confianza y las 2-3 cosas que
cambiarían la conclusión.

### C2. Efecto esperado: horizontes, escuelas y rango (formato piloto)
La puntuación de C no es un punto: es un **rango** que recoge el desacuerdo real sobre el futuro.
1. **Filas por horizonte** (inmediato 0-12 meses · medio 1-5 años · largo más de 5 años) y, en cada una, la
   predicción de **cada escuela relevante** (la que espera efecto favorable a la clase trabajadora y la que
   espera efecto contrario, con sus mecanismos reales, no caricaturas). Por fila: mecanismo, evidencia a
   favor, evidencia en contra, **qué dato futuro la confirmaría** y **qué dato la refutaría**.
2. **Rango** `efecto_rango: [mínimo, máximo]` en la escala -2..+2, más `efecto_central`. Si la evidencia no
   permite estimarlo: «no estimable». El ancho del rango expresa la incertidumbre; no se estrecha para dar
   una impresión de precisión.
3. **Predicción guardada**: indicador concreto, valor o dirección esperada y fecha de revisión (12 y 24 meses),
   para comparar luego con los datos y medir si el método acierta.
No se mezclan en una sola cifra el efecto inmediato y el de largo plazo.

### C3. Tres capas: diseño, aplicabilidad y efecto real (formato piloto, 02-12-2026)
Una nota única mezcla tres preguntas distintas. Se separan y se muestran juntas, nunca sumadas.

| Capa | Pregunta | Cuándo se puede valorar | Qué la alimenta |
|---|---|---|---|
| **1. Diseño** | Si se aplica tal como está escrita, ¿qué efecto tiene sobre la clase trabajadora? | Al aprobarse | El texto (A), la evidencia comparada (B) y C/C2. Es lo que hoy mide `efecto_rango` |
| **2. Aplicabilidad** | ¿Puede llegar a aplicarse y a cumplir su fin? | Al aprobarse; se actualiza | Dependencias, salidas y resistencias previsibles (abajo) |
| **3. Efecto real** | ¿Qué ha pasado, y dónde? | A los 12 y 24 meses | Datos por territorio: donde se aplica frente a donde no |

**Capa 2: qué se registra.**
1. **Dependencias.** Qué parte depende de otra administración (comunidad autónoma, ayuntamiento), de un
   reglamento, de financiación o de un índice que no existe aún. Plazos y si hay consecuencias por no actuar.
2. **Salidas previsibles.** Qué conducta permite eludir el fin de la norma (por ejemplo, pasar del alquiler
   habitual al de temporada). Una salida es **fallo de diseño** si estaba advertida en la tramitación
   (enmiendas, informes del Consejo de Estado, CGPJ, CNMC, AIReF, comparecencias) o en la evidencia publicada
   de otros lugares, y la norma no la cerró.
3. **Resistencias.** Quién tiene incentivos y capacidad para no aplicarla o frenarla: administraciones,
   recursos al Tribunal Constitucional, reacción del mercado.
4. **Mapa de aplicación.** Por territorio: aplica / no aplica / parcial, desde cuándo, quién gobierna allí,
   con la fuente oficial de cada declaración.

Escala de la capa 2 (sin número): **alta** (se aplica sola o con desarrollo ya hecho, sin salidas
conocidas) · **media** · **baja** (depende de terceros con incentivos contrarios o deja salidas advertidas).

**Atribución: se distingue el fallo de la norma del bloqueo ajeno.**
- Que una administración no aplica la norma es un [HECHO] con cita. Por qué no lo hace es [INFERENCIA] o
  [VALORACIÓN] y se marca como tal. Se recogen sus razones declaradas, con fuente.
- Fallo de diseño (salida advertida y no cerrada) baja la capa 1. El bloqueo ajeno no baja la capa 1, pero sí
  la capa 2, y se explica en la ficha quién bloquea.
- **Prueba de inversión aplicada a la capa 2:** «la ley era buena pero la boicotearon» es una excusa cómoda
  para cualquier bando. Pregunta obligatoria: si la norma fuera del bando contrario y el bloqueo del propio,
  ¿lo describiría igual?

**Capa 3: el bloqueo como experimento natural.** Cuando unos territorios aplican y otros no, se compara la
evolución de ambos (antes y después). Se anota el método (descriptivo, diferencias en diferencias,
control sintético) y sus límites: los territorios no son iguales en otras cosas, y quien decide aplicar la
norma no es aleatorio.

**Titular de la ficha.** Al aprobarse, se muestra la capa 1 y la capa 2. Cuando hay datos, se añade la
capa 3 a su lado. No se calcula una media de las tres.

Frontmatter añadido:
```yaml
capa_diseno: {rango: [min, max], central: x, confianza: baja|media|alta}
capa_aplicabilidad: alta | media | baja
capa_efecto_real: no evaluado | {rango: [min, max], central: x, confianza: ..., fecha: AAAA-MM-DD}
```

### D. Auditoría de sesgo
- **Prueba de inversión:** si la misma medida la propusiera el bando contrario, ¿escribirías lo mismo en C?
- Qué diría de esta ficha un lector de derechas y uno de izquierdas, y cuál de sus críticas es justa.
- Qué datos buscaste y no encontraste.
- Qué parte de C depende de tu marco (clase) y no de los hechos.

### E. Qué habría que comprobar
Preguntas abiertas o datos a pedir. Esto alimenta a un humano o a una solicitud de acceso.
