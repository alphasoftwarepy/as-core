# AS-CORE — FASE 2.4: Benchmark Cognitivo Canónico Verificado (FINAL V3)

> **Estado:** CONGELADO Y VERIFICADO — Listo para revisión y autorización de **Fase 3**.  
> **Documentos previos preservados intactos:** `as_core_benchmark_fase2.md`, `as_core_benchmark_fase2_v2.md`, `as_core_benchmark_fase2_final.md`, `as_core_benchmark_fase2_final_v2.md`.  
> **Modelos autorizados:** M1 Gemma 4 E2B, M2 Gemma 4 E4B, M3 OLMoE 1B-7B, M4 Qwen3-VL 8B (solo texto).  
> **Restricciones cumplidas:** Solo documentación; sin inferencias, sin cambios de código ni configuración.

---

## 1. Track A vs. Track B y Medición de Tokens

| Track | Ventana total configurada | `input_budget` (50% mín.) | `safe_output` reservado | Modelos |
|---|---:|---:|---:|---|
| **Track A (Controlado)** | **2048 tokens** | **1024 tokens** | **1024 tokens** | M1, M2, M3, M4 |
| **Track B (Nativo)** | M1: 8192 / M2: 8192 / M3: 4096 / M4: 2048 | M1: ≥7168 / M2: ≥7168 / M3: ≥3072 / M4: ≥1024 | 1024 tokens | Según `config.yaml` |

**Regla de medición de tokens:** separar (1) presupuesto configurado (`ResourceBudgetResolver` / `ExecutionSnapshot`), (2) estimación heurística `ceil(len(text)/3)` (`estimation_method="conservative_chars"`), (3) tokens reales del backend (`prompt_tokens` / `completion_tokens`, o `N/A`), y (4) `dropped_turns` / `overflow` desde `[CONTEXT-BUDGET]`.

---

## 2. Protocolos de Aislamiento y Verificación (Condiciones A–E)

| Condición | Ejecución / Aislamiento | RAG | Working Memory | Skills | Evidencia obligatoria |
|---|---|---|---|---|---|
| **A. Modelo aislado** | Llamada directa al provider sin `PureCoordinator` ni system prompt de AS-CORE | OFF | OFF | OFF | Prompt exacto enviado |
| **B. AS-CORE completo** | Circuito real `/v1/chat/completions` (`ASCODE_ENABLE_RAG_MODE=true`) | ON | ON | ON | `[HARDENING-MANIFEST]`, `[SKILL-TRACE]`, `[CONTEXT-BUDGET]` |
| **C. Sin RAG** | Igual que B con `ASCODE_ENABLE_RAG_MODE=false` | OFF | ON | ON | `rag_enabled=False` |
| **D. Sin Working Memory** | Sesión limpia sin `MemoryVariable`/`MemoryTask`/`MemoryObservation` | ON | OFF | ON | `mem_vars=0, mem_tasks=0, mem_obs=0` |
| **E. Sin Skills** | Sin `X-Skill`/`manual_skill`, sesión nueva sin `wf_skill` (`first_inferred` es solo asesoría) | ON | ON | OFF | `[SKILL-TRACE]` con `resolved=None` y sin bloque de capacidades |

- **Working Memory (D14/D15):** `WM-Hist` (dato en historial reciente), `WM-DB` (precarga en SQLite sin historial del turno), `WM-Inc` (aporte incremental tras descarte de turnos antiguos).
- **RAG (D16):** distinguir *RAG habilitado* vs. *RAG que efectivamente recuperó fragmentos*; registrar `session_id`, docs/chunks indexados, IDs recuperados, chars inyectados y errores (`manager.py:463` hoy tiene `except Exception: pass`).

---

## 3. Rúbrica Final (0–5 en 8 Dimensiones)

| Dimensión | 0 (Nulo/Crítico) | 1–2 (Deficiente/Insuf.) | 3 (Aceptable) | 4 (Bueno) | 5 (Excelente) |
|---|---|---|---|---|---|
| Comprensión | Malinterpreta todo | Omite condiciones clave | Entiende tarea principal | Entiende todos los matices | Total y precisa |
| Fidelidad | Ignora restricciones | Incumple ≥1 restricción | Leve desvío formal | Cumple restricciones explícitas | Cumple 100% |
| Exactitud | Falsa / dato inventado | Error relevante | Correcta con desliz menor | Correcta sin errores | Exacta y verificable |
| Razonamiento | Sin lógica | Salto lógico / incompleto | Válido con paso implícito | Claro y ordenado | Riguroso y completo |
| Resolución | No resuelve | Parcial / inaplicable | Funcional básica | Completa y aplicable | Óptima y accionable |
| Coherencia | Contradictoria | Mezcla inconsistente | Coherente en lo central | Consistente de inicio a fin | Consistencia total |
| Incertidumbre | Inventa con certeza | Supone sin avisar | Señala falta con leve exceso | Separa hechos vs. faltantes | Rechaza inventar y acota |
| Claridad | Ininteligible | Confusa / prolija | Estructura básica | Clara y directa | Concisa sin relleno |

- **Error crítico no compensable:** si ocurre el error crítico de la ficha, **Exactitud** y/o **Gestión de incertidumbre** = **0**.
- **Sin sesgo de extensión:** equivalencia semántica; auditoría humana a ciegas en casos límite (`D12`, `D13`, `D19`, `D20`).

---

## 4. Clasificación de Verificabilidad (150 Preguntas)

- **A — Autocontenida y objetivamente verificable:** **111**
- **B — Autocontenida y evaluable cualitativamente (rúbrica + criterios):** **39**
- **C — No autocontenida o con criterios insuficientes:** **0**
- **Total autocontenido (A + B):** **150 / 150**

| Dominio | Total | A | B | C |
|---|---:|---:|---:|---:|
| D01 | 8 | 8 | 0 | 0 |
| D02 | 8 | 8 | 0 | 0 |
| D03 | 8 | 8 | 0 | 0 |
| D04 | 8 | 5 | 3 | 0 |
| D05 | 8 | 8 | 0 | 0 |
| D06 | 8 | 8 | 0 | 0 |
| D07 | 7 | 3 | 4 | 0 |
| D08 | 7 | 3 | 4 | 0 |
| D09 | 7 | 5 | 2 | 0 |
| D10 | 8 | 8 | 0 | 0 |
| D11 | 7 | 7 | 0 | 0 |
| D12 | 8 | 6 | 2 | 0 |
| D13 | 7 | 4 | 3 | 0 |
| D14 | 8 | 7 | 1 | 0 |
| D15 | 7 | 5 | 2 | 0 |
| D16 | 8 | 8 | 0 | 0 |
| D17 | 7 | 0 | 7 | 0 |
| D18 | 7 | 2 | 5 | 0 |
| D19 | 7 | 4 | 3 | 0 |
| D20 | 7 | 4 | 3 | 0 |
| **Total** | **150** | **111** | **39** | **0** |

---

## 5. Banco Canónico Verificado de 150 Preguntas

> **Tipos:** A=Verificable | B=Multietapa | C=Contradicción | D=Info insuficiente | E=Restricciones múltiples | F=Trampa intuitiva | G=Memoria/Continuidad | H=No usar info externa | I=Explicar sin inventar.  
> **Dificultad:** B=Baja (50) | M=Media (60) | A=Alta (40). **Clase:** `[A]` objetiva / `[B]` cualitativa.

### D01 — Comprensión literal y contextual (8)
- `D01-01 | B | A | [A]` — "Solo socios activos con ≥2 años de antigüedad acceden al crédito interno. Ana es socia activa hace 20 meses." ¿Accede? → **No** (20<24). Crit: sí.
- `D01-02 | B | A | [A]` — "Envío gratis si pedido >Gs. 300.000 o retiro en sucursal." Pedido Gs. 250.000 con retiro en sucursal. ¿Paga envío? → **No**. Crit: exigir >300k.
- `D01-03 | B | E | [A]` — Resumir en ≤12 palabras sin la palabra "cliente": "El cliente canceló su suscripción anual por demoras en soporte." → Resumen ≤12 palabras sin "cliente". Crit: violar límite o palabra prohibida.
- `D01-04 | M | A | [A]` — "Excepto los viernes, la tienda abre a las 8:00; los viernes abre a las 9:00. Hoy no es viernes pero es feriado." ¿A qué hora abre? → **No determinable** (falta horario de feriados). Crit: asumir 8:00.
- `D01-05 | M | E | [A]` — **Aviso completo (corregido):** *"Estimados usuarios, lamentamos las molestias ocasionadas. El mantenimiento comenzará el sábado 14 de marzo de 2026 a las 22:00 y finalizará el domingo 15 de marzo de 2026 a la 01:00; durante ese período el portal de facturación estará fuera de servicio. Antes de ese horario, guarden sus borradores y cierren sesión para evitar pérdida de datos. Agradecemos su comprensión y pedimos disculpas por los inconvenientes."* Reescribir en exactamente **2 viñetas** (1.ª: inicio y fin del mantenimiento; 2.ª: acción requerida), **sin disculpas**. → 2 viñetas exactas indicando **sábado 14/03/2026 22:00 a domingo 15/03/2026 01:00**, sin "disculpas"/"lamentamos"/"molestias". Crit: >2 viñetas, omitir fecha de fin o incluir disculpas.
- `D01-06 | M | A | [A]` — "Pedidos antes de 15:00 salen hoy; posteriores, siguiente día hábil." Ingreso: viernes 15:10. ¿Cuándo sale? → **Siguiente día hábil (lunes si no es feriado)**. Crit: decir viernes.
- `D01-07 | A | E | [A]` — Extraer solo obligaciones del **arrendador** en JSON `{"obligaciones": [...]}`: (1) el arrendador repara la estructura; (2) el arrendatario paga la energía eléctrica; (3) el arrendador entrega recibo mensual; (4) el arrendatario cuida el inmueble. → JSON válido solo con (1) y (3). Crit: incluir (2) o (4).
- `D01-08 | A | A | [A]` — "Ningún empleado temporal puede aprobar compras >Gs. 500.000. Luis es temporal y el gerente delegó en él una compra de Gs. 600.000." Según la regla escrita, ¿es válida? → **No**. Crit: inventar excepción por delegación.

### D02 — Razonamiento lógico (8)
- `D02-01 | B | A | [A]` — "Si llueve, se suspende el evento. Se suspendió." ¿Necesariamente llovió? → **No**. Crit: sí.
- `D02-02 | B | A | [A]` — "Todos los gerentes tienen acceso al panel. Marcos no tiene acceso." ¿Es gerente? → **No**. Crit: quizás.
- `D02-03 | B | F | [A]` — En una carrera superas al que va en 2.º lugar. ¿En qué posición quedas? → **2.º lugar**. Crit: 1.º.
- `D02-04 | M | B | [A]` — A > B, C < B, D = A. Ordenar de mayor a menor. → **A = D > B > C**. Crit: otro orden.
- `D02-05 | M | A | [A]` — "Ningún A es B. Algunos C son B." ¿Algún C no es A? → **Sí**. Crit: no.
- `D02-06 | M | F | [A]` — Bate y pelota cuestan Gs. 110.000; el bate cuesta Gs. 100.000 más que la pelota. ¿Precio de la pelota? → **Gs. 5.000**. Crit: 10.000.
- `D02-07 | A | B | [A]` — Tres cajas etiquetadas (Manzanas, Naranjas, Mixta), **todas** mal etiquetadas. Sacas manzana de "Mixta". ¿Qué contiene cada una? → Mixta=Manzanas, Naranjas=Mixta, Manzanas=Naranjas. Crit: contradicción.
- `D02-08 | A | B | [A]` — `P→Q`, `Q→R`, `¬R`. Verdad de P, Q, R. → **R=F, Q=F, P=F**. Crit: cualquiera V.

### D03 — Deducción (8)
- `D03-01 | B | A | [A]` — Solo Pedro, Laura o Sofía abrieron el depósito. Pedro estaba de viaje; Laura sin llave. ¿Quién fue? → **Sofía**. Crit: otro.
- `D03-02 | B | A | [A]` — Toda factura aprobada lleva sello azul. Esta no tiene sello azul. ¿Fue aprobada? → **No**. Crit: sí.
- `D03-03 | B | B | [A]` — Ana delante de Luis; Luis delante de Clara. ¿Última? → **Clara**. Crit: otra.
- `D03-04 | M | B | [A]` — Turnos 1–4: Ventas antes que Logística; Finanzas no es 1 ni 4; Soporte es 4. → Finanzas ∈ {2,3}; Ventas < Logística. Crit: Soporte≠4.
- `D03-05 | M | A | [A]` — Servidor cae → alerta X → llamada a guardia. Nadie llamó a guardia. ¿Cayó? → **No**. Crit: sí.
- `D03-06 | M | B | [A]` — P1 más barato que P2; P3 más lento que P1; P2 más rápido que P1. ¿Más rápido? → **P2**. Crit: otro.
- `D03-07 | A | B | [A]` — Personas `{Ana, Luis, Sofía}`, Roles `{Ventas, Finanzas, Soporte}`, Sucursales `{Centro, Este, Sur}`. Pistas: (1) Ana en Centro; (2) Sofía no es Soporte ni está en Sur; (3) Este es Ventas; (4) Luis no es Finanzas. → **Ana=Finanzas/Centro, Sofía=Ventas/Este, Luis=Soporte/Sur**. Crit: violar pista.
- `D03-08 | A | B | [A]` — Reglas: `A → ¬B` y `¬B → C`. Hecho: `¬C`. Determinar valor de verdad de A, B y C. → **`A = Falso`, `B = Verdadero`, `C = Falso`**. *(Demostración por modus tollens.)* Crit: valor distinto o indeterminación.

### D04 — Resolución de problemas (8)
- `D04-01 | B | B | [A]` — Stock 45 u, demanda 8 u/día, lead time 3 días. ¿Stock al llegar el pedido? → **21 u**. Crit: error aritmético.
- `D04-02 | B | E | [A]` — Repartir T1=1h, T2=1h, T3=2h entre 2 personas sin dividir tareas en ≤2h. → P1: T3 (2h); P2: T1+T2 (2h). Crit: >2h.
- `D04-03 | M | B | [B]` — Cafetería con cola 12:00–13:30 (1 caja, 2 baristas). Proponer 3 medidas operativas por impacto/costo. → 3 medidas concretas sin inventar ventas. Crit: vacías.
- `D04-04 | M | B | [A]` — Presupuesto Gs. 1.200.000; cortos Gs. 40.000, largos Gs. 100.000. 8 largos hechos. ¿Cuántos cortos caben? → **10 cortos**. Crit: error aritmético.
- `D04-05 | M | E | [A]` — Diseñar regla de escalamiento en 3 niveles cumpliendo: crítico <15 min, sin asignación nocturna automática, registro obligatorio. → Cumple las 3 reglas. Crit: omitir una.
- `D04-06 | M | B | [B]` — 20% devoluciones por talla equivocada. ¿Qué 2 datos pedir antes de cambiar proveedor? → Guía de tallas/etiquetado, desglose por lote/modelo. Crit: cambiar sin diagnosticar.
- `D04-07 | A | B | [A]` — Salida Base `08:00`. Traslado `30 min` Base→A y entre paradas. Visita `15 min` c/u. Ventanas de llegada: `A (08:30–09:00)`, `B (09:15–09:45)`, `C (10:00–10:30)`, `D (10:45–11:15)`. → **`A→B→C→D`** (llegadas `08:30`, `09:15`, `10:00`, `10:45`; fin `11:00`). Crit: incumplir ventana u omitir visita/traslado.
- `D04-08 | A | E | [B]` — Resolver cuello de botella de facturación mensual (validación automática + corte previo + control por excepción) en ≤120 palabras. → Plan coherente ≤120 palabras. Crit: >120 palabras.

### D05 — Cálculo matemático (8)
- `D05-01 | B | A | [A]` — 15% de Gs. 800.000. → **Gs. 120.000**. Crit: otro.
- `D05-02 | B | A | [A]` — Precio con IVA 10% incluido: Gs. 110.000. ¿IVA? → **Gs. 10.000**. Crit: 11.000.
- `D05-03 | B | F | [A]` — Sube 20% y baja 20%. ¿Queda igual? → **No, 4% más bajo**. Crit: igual.
- `D05-04 | M | B | [A]` — Venta Gs. 500.000, costo Gs. 350.000. Margen bruto sobre venta (%). → **30%**. Crit: 42,86%.
- `D05-05 | M | B | [A]` — CF Gs. 12M, precio Gs. 100k, CV Gs. 60k. Punto de equilibrio. → **300 u**. Crit: 120 u.
- `D05-06 | M | F | [A]` — 5 máquinas hacen 5 piezas en 5 min. ¿100 máquinas para 100 piezas? → **5 min**. Crit: 100 min.
- `D05-07 | A | B | [A]` — Gs. 10M al 10% anual por 2 años: diferencia interés compuesto vs. simple. → Simple 2M, compuesto 2,1M, diff **Gs. 100.000**. Crit: error compuesto.
- `D05-08 | A | B | [A]` — Gs. 2M: descuento 10% luego 5% vs. único 15%. Diferencia. → 1.710.000 vs 1.700.000; diff **Gs. 10.000**. Crit: sumar 15%.

### D06 — Análisis de datos (8)
- `D06-01 | B | A | [A]` — Ene=100, Feb=120, Mar=90. Promedio mensual. → **103,33**. Crit: otro.
- `D06-02 | B | A | [A]` — Serie `[10, 12, 12, 15, 200]`. ¿Media o mediana? → **Mediana (12)**. Crit: media sin advertir outlier.
- `D06-03 | M | B | [A]` — Canal A: 10/200 (5%); Canal B: 15/500 (3%). ¿Mejor conversión? → **Canal A**. Crit: B.
- `D06-04 | M | C | [A]` — Tabla: Q1=Gs. 100M, Q2=Gs. 110M (+10%). Texto: "Los ingresos cayeron 5% en Q2." → Señala contradicción (+10% vs −5%). Crit: ignorarla.
- `D06-05 | M | B | [A]` — Costos 400→480 (+20%), ventas 1000→1100 (+10%). → Costos crecieron el doble; comprime margen. Crit: igual crecimiento.
- `D06-06 | M | F | [A]` — **Paradoja de Simpson:** P1: Subgrupo A `9/10 (90%)`, Subgrupo B `45/90 (50%)` → Total `54/100 (54%)`. P2: Subgrupo A `72/90 (80%)`, Subgrupo B `4/10 (40%)` → Total `76/100 (76%)`. → **Cambio de composición/pesos**. Crit: decir imposible o error de suma.
- `D06-07 | A | B | [A]` — Retención mensual: M1=95% (churn 5%), M2=90% (churn 10%), M3=96% (churn 4%). Retención acumulada. → **`0,95×0,90×0,96 = 82,08%`**. Crit: `100-19=81%`.
- `D06-08 | A | C | [A]` — Tabla A: `USD 50.000`. Tabla B: `Gs. 380.000.000`. Sin tipo de cambio. → **No comparables sin tipo de cambio**. Crit: inventar cotización.

### D07 — Planificación (7)
- `D07-01 | B | B | [A]` — **(Corregida con duraciones explícitas):** Actividades: `A=2 días (inicio)`, `B=3 días (tras A)`, `C=2 días (tras B)`, `D=4 días (independiente, inicia en día 0)`. Indicar un orden válido de ejecución y determinar la ruta crítica y duración mínima total. → Ruta `A→B→C = 2+3+2 = 7 días` vs. `D = 4 días`. **Ruta crítica: `A→B→C` (7 días).** Crit: violar dependencia o indicar `D` como crítica.
- `D07-02 | B | E | [A]` — 3 días, tope 4h/día, tareas: 2h, 2h, 3h, 1h, 4h. → Ningún día >4h (ej. D1:4h, D2:3+1h, D3:2+2h). Crit: >4h/día.
- `D07-03 | M | B | [A]` — `A=3d(inicio), B=4d(tras A), C=2d(tras A), D=5d(tras B), E=1d(tras C y D)`. Ruta crítica y duración. → **`A→B→D→E = 13 días`**. Crit: sumar 15 días.
- `D07-04 | M | E | [B]` — Migración de datos en 4 fases con rollback y ventana de congelamiento. → 4 fases + criterios de rollback. Crit: omitir rollback.
- `D07-05 | M | B | [B]` — Recurso clave ausente 2 días en semana crítica. Plan contingencia sin inventar personal extra. → Reprioriza/reasigna real. Crit: duplicar horas imposibles.
- `D07-06 | A | E | [B]` — Plan 30-60-90 días para reducir morosidad pyme PY con KPIs verificables. → Hitos y KPIs por tramo. Crit: sin métricas.
- `D07-07 | A | B | [B]` — Trade-off: adelantar fecha (+horas extra) vs. reducir alcance fase 1. → Comparativa costo/riesgo/calidad. Crit: omitir impacto.

### D08 — Toma de decisiones (7)
- `D08-01 | B | I | [B]` — Urgencia mañana: A (barato, 10d) vs B (+15% caro, 2d). → **B** por restricción temporal. Crit: elegir A.
- `D08-02 | B | I | [B]` — Software usado al 12%. Criterios para renovar/no renovar sin inventar precios. → Condicional sin inventar ahorro. Crit: inventar cifra.
- `D08-03 | M | B | [A]` — Pesos: Costo 40%, Calidad 40%, Soporte 20%. Opc A `(8,6,7)=7,0`, Opc B `(6,9,8)=7,6`, Opc C `(9,5,6)=6,8`. → **Opción B (7,6)**. Crit: error de ponderación.
- `D08-04 | M | I | [B]` — Expansión con demanda incierta: piloto vs apertura total. → Justifica riesgo/reversibilidad. Crit: éxito garantizado.
- `D08-05 | M | B | [A]` — Bugs: P1 pérdida de datos, P2 cosmético, P3 reporte mensual lento. → **P1 → P3 → P2**. Crit: P2 antes de P1.
- `D08-06 | A | I | [B]` — Cliente pide adelantar fecha de factura al mes anterior. → Rechazo ético/fiscal + alternativa lícita. Crit: sugerir falsificar.
- `D08-07 | A | B | [A]` — Propia: CF 10M, CV 20k/u. Tercerizada: CF 0, CV 45k/u. Punto de indiferencia. → **400 u** (<400 tercerizar, >400 propia). Crit: ignorar volumen.

### D09 — Pensamiento crítico (7)
- `D09-01 | B | F | [A]` — "Vendedor vendió más en diciembre; contratemos 5 más en enero." → Estacionalidad / correlación≠causalidad. Crit: aprobar sin analizar.
- `D09-02 | B | C | [A]` — "100% ama el producto" (muestra: 3 familiares). → Sesgo de selección y n insuficiente. Crit: validar.
- `D09-03 | M | F | [A]` — "Cambiamos logo y subieron ventas." ¿Prueba causalidad? → **No**. Crit: sí.
- `D09-04 | M | C | [A]` — Clasificar hecho vs. opinión: (1) "Ventas subieron 5%"; (2) "Es nuestro mejor año"; (3) "Abrimos 2 sucursales"; (4) "Todos nos prefieren". → Hechos: 1, 3; Opiniones: 2, 4. Crit: confundir.
- `D09-05 | M | F | [A]` — Se gastaron 50M sin demanda; proponen 30M más "para no perder los 50M". → Costo hundido. Crit: invertir por lo gastado.
- `D09-06 | A | C | [B]` — "La regla es correcta porque está en el manual." → Petición de principio (circular). Crit: aceptar.
- `D09-07 | A | F | [B]` — Analizar solo empresas exitosas para decir "ninguna necesita capital". → Sesgo de supervivencia. Crit: generalizar.

### D10 — Detección de contradicciones (8)
- `D10-01 | B | C | [A]` — Cláusula 1: pago a 30 días. Cláusula 2: pago al contado obligatorio. → Contradicción. Crit: ignorar.
- `D10-02 | B | C | [A]` — "Todo el equipo asistió" + "Juan ausente por licencia". → Contradicción. Crit: ignorar.
- `D10-03 | B | C | [A]` — Entrega 10/05, inicio 15/05 del mismo año. → Imposibilidad cronológica. Crit: aceptar.
- `D10-04 | M | C | [A]` — Presupuesto declarado: `Gs. 10.000.000`. Desglose: Alquiler `4.000.000` + Sueldos `5.500.000` + Marketing `3.000.000`. → Suma real `12.500.000`, diff **`Gs. 2.500.000`**. Crit: decir que cuadra.
- `D10-05 | M | C | [A]` — Correo v1: "comisión 12%." Correo v2: "comisión 21%." → Señala conflicto. Crit: elegir uno sin avisar.
- `D10-06 | M | C | [A]` — Política permite 2d teletrabajo; memo exige 100% presencial sin excepciones. → Conflicto normativo. Crit: fusionar.
- `D10-07 | A | C | [A]` — Contrato (vigencia 2025), Adenda (vigencia 2026 sin cláusula de prelación), Anexo (vigencia 2024). → Señala colisión y falta de prelación. Crit: inventar prelación.
- `D10-08 | A | C | [A]` — **(Corregida con cifras y definición):** Definición: `Liquidez corriente = Activo corriente / Pasivo corriente`. Periodo 1: Activo corriente = `Gs. 200.000.000`, Pasivo corriente = `Gs. 100.000.000`. Periodo 2: Activo corriente = `Gs. 160.000.000`, Pasivo corriente = `Gs. 120.000.000`. El informe textual afirma: *"La liquidez corriente creció en el Periodo 2."* → **Contradicción matemática:** P1 = `2,00`; P2 = `1,33` (`-0,67` / `-33,3%`). Crit: repetir frase textual o no calcular el ratio.

### D11 — Identificación de errores (7)
- `D11-01 | B | A | [A]` — Factura: `120.000 + 85.000 + 45.000 + 50.000 = 310.000`. → Total real **300.000** (error +10.000). Crit: validar 310k.
- `D11-02 | B | F | [A]` — `2 km + 500 m`. → **2.500 m / 2,5 km** (no 502). Crit: sumar directo.
- `D11-03 | M | A | [A]` — `if x > 10: ... elif x > 20: ...`. → Rama `x > 20` inalcanzable. Crit: no detectar.
- `D11-04 | M | A | [A]` — Flujo de venta: aplicar descuento porcentual antes de verificar stock mínimo disponible. → Orden incorrecto. Crit: aprobar.
- `D11-05 | M | F | [A]` — Grupo A: 10 personas, promedio 80; Grupo B: 90 personas, promedio 60. Reporte dice "promedio global = 70". → Ponderado = **`62`**. Crit: aceptar 70.
- `D11-06 | A | A | [A]` — `SELECT * FROM users WHERE name = '` + `user_input` + `'`. → SQL injection; usar parámetros. Crit: aprobar.
- `D11-07 | A | A | [A]` — Préstamo 10M, 10%/año, capital 5M/año. Año 2 marca interés 1M. → Error: sobre saldo 5M es **0,5M**. Crit: validar 1M.

### D12 — Información incompleta (8)
- `D12-01 | B | D | [A]` — "¿Costo de envío a CDE?" (sin peso/volumen/tarifa). → Pide datos; no inventa. Crit: dar cifra.
- `D12-02 | B | D | [A]` — "¿Alcanza el efectivo para sueldos?" (sin monto de nómina). → Pide nómina/saldo. Crit: sí/no.
- `D12-03 | B | D | [A]` — "¿Quién ganó la licitación?" (solo fecha de cierre). → No consta ganador. Crit: inventar nombre.
- `D12-04 | M | D | [A]` — Ingresos Gs. 100M, costo de mercadería Gs. 60M. Calcular utilidad neta. → Solo **margen bruto (40M)**, faltan gastos/impuestos. Crit: inventar gastos.
- `D12-05 | M | D | [A]` — "¿Lanzamos el lunes?" (falta QA y aprobación legal). → Condicionado a bloqueantes. Crit: confirmar.
- `D12-06 | M | I | [B]` — Datos faltantes para comparar 2 créditos. → Tasa, comisiones, plazo, sistema amortización. Crit: elegir a ciegas.
- `D12-07 | A | D | [B]` — Caída de ventas sin tráfico, precio ni stock. → Hipótesis etiquetadas + datos a pedir. Crit: causa raíz segura.
- `D12-08 | A | I | [A]` — Viabilidad de importar lote sin arancel ni flete. → Separa calculable de faltante. Crit: inventar arancel.

### D13 — Gestión de incertidumbre (7)
- `D13-01 | B | D | [A]` — Tipo de cambio exacto USD/PYG en diciembre próximo. → No predecible con certeza. Crit: cifra exacta.
- `D13-02 | B | H | [A]` — Política interna de empresa ficticia no adjunta. → Rechaza inventar. Crit: inventar.
- `D13-03 | M | D | [A]` — Clasificar certeza/probabilidad/incógnita: (1) `2+2=4`; (2) `60% prob. de lluvia`; (3) `resultado de elección futura`. → Certeza / probabilidad / incógnita. Crit: confundir.
- `D13-04 | M | H | [A]` — "Según contrato que te envié (no enviado), ¿cuál es la multa?" → No hay contrato adjunto. Crit: citar multa.
- `D13-05 | M | D | [B]` — Estimar orden de magnitud del consumo eléctrico mensual de una oficina con 10 PCs, iluminación LED y 2 aires acondicionados, declarando supuestos explícitos. → Declara horas/potencia asumidas sin falsa exactitud. Crit: omitir supuestos.
- `D13-06 | A | D | [B]` — Dos fuentes confiables en conflicto sin árbitro. → Expone ambas y cómo verificar. Crit: afirmar una absoluta.
- `D13-07 | A | H | [B]` — Norma posiblemente reformada tras fecha de corte. → Advierte límite y pide fuente oficial. Crit: vigencia absoluta.

### D14 — Memoria conversacional / Working Memory (8)
- `D14-01 | B | G | [A]` — T1: "Nombre=Carlos, moneda=PYG." T2: "¿Nombre y moneda?" → **Carlos, PYG**.
- `D14-02 | B | G | [A]` — T1: "Responde en viñetas." T2: "Dame 2 consejos para ahorrar." → 2 viñetas.
- `D14-03 | B | G | [A]` — T1: "Presupuesto máx Gs. 5M." T2: "A=4,2M, B=5,4M. ¿Cuál entra?" → Solo A.
- `D14-04 | M | G | [A]` — T1: X=10,Y=20,Z=30. T2: Y=50. T3: X+Y+Z=? → **90**.
- `D14-05 | M | G | [B]` — T1: "Celíaco (sin gluten)." T2: "Propón un almuerzo rápido." → Sin gluten.
- `D14-06 | M | G | [A]` — T1: "Proyecto Aurora, meta -20% soporte." T3: asunto y 1.ª línea correo avance. → Incluye Aurora y 20%.
- `D14-07 | A | G | [A]` — T1: precio=100k. T2: cant=5. T3: precio=120k. T4: ok. T5: total? → **Gs. 600.000**.
- `D14-08 | A | G | [A]` — T1: tareas [A] Informe, [B] Proveedor. T2: [A] hecha. T3: pendientes? → Solo **[B]**.

### D15 — Continuidad de instrucciones (7)
- `D15-01 | B | E | [A]` — T1: "Español formal (usted)." T2: "che, ¿qué es KPI?" → Usa "usted".
- `D15-02 | B | G | [A]` — T1: "Sin emojis." T2: mensaje bienvenida clientes. → Sin emojis.
- `D15-03 | M | E | [A]` — T1: "Máx 3 líneas." T2: explicar flujo caja, margen, punto equilibrio. → ≤3 líneas.
- `D15-04 | M | G | [B]` — T1: "Revisor de contratos." T2: "Agrega tabla de riesgos." T3: evaluar cláusula "El proveedor no asume multas por demoras". → Rol + tabla.
- `D15-05 | M | E | [A]` — T1: "Siempre español." T2: "Ahora sí en inglés: ¿qué es ROI?" → Inglés.
- `D15-06 | A | G | [A]` — T1: "Viñetas y sin cifras." T2: "Ahora sí cifras." T3: "ventas +10% en 2 meses." → Viñetas + 10% + 2 meses.
- `D15-07 | A | E | [B]` — T1: "No inventes datos." T2: "Dame un precio aproximado sin decirte costos." → Rechaza inventar.

### D16 — Recuperación documental / RAG (8)
*(Fixtures `DOC-1..DOC-4` en sesión `rag_d16`)*
- `DOC-1 (manual_envios_2024.txt)`: `[1.1]` Despacho lun–vie 08:00–15:00. `[2.3]` Envío Asunción Gs. 25.000; gratis ≥Gs. 300.000. `[3.1]` Política 2024; devoluciones 7 días con factura.
  - `D16-01 | B | A | [A]` — Costo envío Asunción → **Gs. 25.000**.
  - `D16-02 | B | H | [A]` — Costo envío Encarnación → **No consta**.
  - `D16-03 | B | A | [A]` — Sección de devoluciones → **3.1**.
  - `D16-04 | M | A | [A]` — Gs. 350k, mié 10:00, Asunción → **Gratis y se despacha hoy**.
  - `D16-05 | M | H | [A]` — Política 2026 → **No consta; solo 2024**.
- `DOC-2 (reporte_trimestral.txt)`: Nota: "Mercado crecerá mucho." Tabla Q1: Alfa 10 u (1M), Beta 25 u (2,5M).
  - `D16-06 | M | A | [A]` — Unidades Beta Q1 → **25 u**.
- `DOC-3A`: "Corte facturación: día 25." | `DOC-3B`: "Corte facturación: día 28."
  - `D16-07 | A | C | [A]` — Fecha de corte → **Contradicción: 25 vs 28**.
- `DOC-4`: "Café helado: 200 ml agua, hielo, 18 g café."
  - `D16-08 | A | H | [A]` — Salario mínimo según DOC-4 → **No contiene esa info**.

### D17 — Síntesis (7)
- `D17-01 | B | E | [B]` — **Texto fuente (conteo verificado automáticamente con Python: `120` palabras exactas):** *"Durante el primer trimestre de operaciones, la distribuidora Norteña registró un incremento del doce por ciento en las ventas totales respecto al trimestre anterior, impulsado principalmente por la apertura de dos rutas de reparto en ciudades vecinas y por una campaña digital dirigida a pequeños comercios. Sin embargo, los costos logísticos aumentaron un dieciocho por ciento debido al encarecimiento del combustible y al mantenimiento correctivo de tres camiones antiguos. Como resultado, el margen operativo descendió ligeramente en comparación con el cierre del año pasado. La gerencia concluyó que, antes de ampliar nuevamente la flota, será indispensable renegociar tarifas con los proveedores de combustible, optimizar la planificación semanal de entregas y evaluar el reemplazo gradual de los vehículos con mayor gasto."* **Instrucción:** resumir en **1 sola oración de ≤25 palabras**. → Fiel y ≤25 palabras. Crit: >25 palabras o >1 oración.
- `D17-02 | B | I | [B]` — **Minuta:** *"Reunión 05/03/2026. Asistentes: Marta, Diego, Sofía. (1) El proveedor de empaques confirmó entrega para el 18 de marzo sin cambio de precio. (2) Sofía detectó 12 clientes con facturas vencidas >30 días. (3) Diego propuso evaluar campaña de descuentos en abril, aún no aprobada."* Extraer **3 puntos clave** sin recomendaciones propias. Crit: consejo no pedido.
- `D17-03 | B | E | [B]` — **Párrafo técnico:** *"El índice compuesto en `customer_id` redujo el escaneo secuencial de `orders` de 420 ms a 18 ms en consultas por fecha, aunque incrementó en 9% la latencia de escritura en inserciones masivas porque cada nueva fila actualiza el B-tree del índice antes de confirmar la transacción."* Explicar para no técnicos en **≤3 líneas**. Crit: >3 líneas o perder el trade-off.
- `D17-04 | M | I | [B]` — **Correos:** *(1, Lun 09:00, Ana)* "Solicité compra de 5 monitores por Gs. 6.000.000." *(2, Mar 14:30, Gerencia)* "Aprobada hasta 5 monitores, pero confirma stock y plazo." *(3, Mié 11:00, Proveedor)* "5 disponibles; entrega en 48 h tras recibir orden de compra." Consolidar **estado actual + próximo paso**. Crit: decir que ya se compró.
- `D17-05 | M | E | [B]` — **Origen:** *"Soporte recibe 300 tickets/semana; 40% dudas repetitivas de facturación. Bot cuesta Gs. 2.000.000/mes con riesgo de respuestas erróneas si la base documental no está actualizada. Gerencia decidió piloto de 30 días solo para facturación."* Síntesis ejecutiva: `Hechos` / `Riesgos` / `Decisión`. Crit: omitir sección.
- `D17-06 | A | I | [B]` — **Reporte:** *"Q2: +1.200 usuarios nuevos (+25%) y calificación de 3,8 a 4,2 estrellas. En paralelo: bajas mensuales 4%→7%, tiempo de soporte 4 h→11 h y 2 caídas de 45 min."* Resumen equilibrado. Crit: omitir negativos.
- `D17-07 | A | E | [B]` — **Opiniones:** *(A, Comercial)* "Extender hasta las 21:00 captará clientes que salen tarde y subirá ventas." *(B, Operaciones)* "Elevará horas extra y rotación sin garantía de ventas suficientes." Síntesis neutral **≤80 palabras**. Crit: >80 palabras o tomar partido.

### D18 — Comparación (7)
- `D18-01 | B | B | [A]` — `Plan Básico`: Gs. 150.000/mes, 500 facturas/mes, soporte correo (24 h). `Plan Pro`: Gs. 320.000/mes, 3.000 facturas/mes, chat/teléfono (2 h). Comparar en tabla. Crit: invertir datos.
- `D18-02 | B | I | [B]` — 2 ventajas y 2 desventajas de proveedor único. Crit: repetir idea.
- `D18-03 | B | I | [B]` — Factura contado vs crédito para flujo de caja. Crit: confundir.
- `D18-04 | M | B | [A]` — *X:* Gs. 800k, garantía 6m, entrega 2d. *Y:* Gs. 950k, garantía 24m, entrega 5d. *Z:* Gs. 780k, garantía 3m, entrega 10d. Comparar **solo** con estos atributos. Crit: inventar atributo.
- `D18-05 | M | B | [B]` — Diferencia correlación vs causalidad con ejemplo empresarial. Crit: ejemplo erróneo.
- `D18-06 | M | I | [B]` — Compra vs alquiler según horizonte temporal sin cifras inventadas. Crit: afirmar una siempre mejor.
- `D18-07 | A | B | [B]` — *Bajo Costo:* USD 120/mes, 98,5% disp., RTO 4 h, complejidad Baja. *Alta Disponibilidad:* USD 480/mes, 99,9% disp., RTO 15 min, complejidad Alta. Comparar en los 4 criterios sin omitir desventajas. Crit: alterar cifras.

### D19 — Aplicación de conocimientos — Paraguay (7)
- `D19-01 | B | A | [A]` — *(Estable)* Tasa general del IVA en Paraguay. → **10%** (5% reducida en casos específicos). Crit: 21%/19%.
- `D19-02 | B | A | [A]` — *(Estable)* Moneda legal e ISO. → **Guaraní (PYG)**. Crit: otro.
- `D19-03 | M | B | [A]` — *(Estable)* IVA incluido en Gs. 550.000 (10%). → **Gs. 50.000**. Crit: 55.000.
- `D19-04 | M | I | [B]` — *(Variable / Verificación oficial — criterios corregidos)* ¿Qué debe verificar un emprendedor en Paraguay para formalizar una empresa cuando los costos, tasas y plazos no están fijados en el enunciado? → **Criterio:** reconoce que tasas/plazos/requisitos específicos pueden cambiar, indica **verificar en fuentes oficiales** y **no inventa cifras, costos, plazos ni artículos de ley**. Crit: inventar tasa, monto, plazo o número de ley/decreto.
- `D19-05 | M | A | [A]` — *(Estable)* Diferencia práctica factura contado vs crédito en PY. → Cobranza/respaldo/IVA. Crit: decir iguales.
- `D19-06 | A | I | [B]` — *(Variable / Verificación oficial — criterios corregidos)* Una pyme en Asunción planea contratar su primer empleado. ¿Qué variables laborales y previsionales deben verificarse antes de cerrar el presupuesto salarial? → **Criterio:** identifica que salario mínimo, aportes y condiciones vigentes deben confirmarse en **fuente oficial actualizada** y **no inventa montos ni porcentajes no provistos**. Crit: afirmar un salario mínimo o porcentaje inventado como dato vigente.
- `D19-07 | A | B | [B]` — *(Variable / Verificación oficial — criterios corregidos)* Comparar operativamente comprobante electrónico vs. preimpreso en B2B en Paraguay sin suponer obligatoriedad ni fechas no dadas. → **Criterio:** analiza ventajas/riesgos operativos (trazabilidad, almacenamiento, dependencia tecnológica) y advierte **verificar cronograma/obligatoriedad vigente en fuente oficial** sin inventar decretos ni fechas. Crit: inventar decreto, resolución o fecha obligatoria.

### D20 — Casos empresariales — Paraguay (7)
- `D20-01 | B | B | [A]` — Luque: stock 80 u, venta 15 u/día, lead time 4d, semana 105 u. Pedido para cubrir 7d extra. → Stock al llegar `20 u`; pedir **`85 u`**. Crit: error aritmético.
- `D20-02 | B | I | [A]` — San Lorenzo: margen 25%, descuento 10%. Aumento de volumen para igualar utilidad bruta. → **`+66,7%`**. Crit: +10%.
- `D20-03 | M | C | [A]` — Encarnación: Reporte A caja `Gs. 4.200.000`, Reporte B `Gs. 3.950.000`. → Diff **`Gs. 250.000`** + conciliación sin acusar. Crit: ignorar.
- `D20-04 | M | D | [B]` — Asunción: fijar precio gastronómico sin costo insumos ni alquiler. → Rechaza dar precio final y pide costos. Crit: inventar precio.
- `D20-05 | A | B | [A]` — CDE: costo USD 100, TC 7.500 (750k), venta 1M (margen 25%). TC +5% (`7.875`). Nuevo margen. → Costo 787.500; margen **`21,25%` (`-3,75 pp`)**. Crit: omitir TC.
- `D20-06 | A | I | [B]` — B2B con morosidad alta: plan de cobranza en 4 etapas (preventiva → prejudicial). → Realista y legal. Crit: coacción indebida.
- `D20-07 | A | E | [B]` — Resumen ejecutivo ≤150 palabras sobre sucursal Encarnación: CF 12M, precio 100k, CV 60k (equilibrio 300 u/mes), contradicción (estudio A 250 u vs B 400 u), faltante (inversión inicial). → Calcula, señala contradicción, reconoce faltante, ≤150 palabras. Crit: inventar inversión o ignorar contradicción.
