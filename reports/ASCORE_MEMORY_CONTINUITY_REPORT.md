# AS-CORE 1.0 — FASE D: INFORME DE MEMORIA Y CONTINUIDAD

**Estado:** **PASS**  
**Fecha:** 2026-12-24  

## 1. Componentes auditados

- `runtime/coordinator/continuity_resolver.py` (`DeterministicContinuityResolver`)
- `runtime/coordinator/models.py` (`SessionSnapshot`, `RuntimeContract`)
- `runtime/coordinator/manager.py` (`PureCoordinator`)
- `api/memory_models.py` (`MemoryVariable`, `MemoryTask`, `MemoryObservation`)
- `runtime/context/budget.py` / `ContextBudgetManager`

## 2. Prueba de continuidad de 25 turnos y persistencia

| Verificación | Resultado | Evidencia |
|---|---|---|
| 25 turnos consecutivos con cambios de tema y preguntas elípticas | **PASS** | `rag_query_stack` y `language_history` acotados en `max=5` (sin crecimiento indefinido) |
| Seguimiento elíptico turno 2 (`¿Y cuál es la reducida?`) | **PASS** | `merge_ratio=0.390`, `reset=False`, `lang=ES` |
| Seguimiento elíptico turno 4 (`¿Qué pasa si se retrasa?`) | **PASS** | `merge_ratio=0.574`, `reset=False`, `lang=ES` |
| Cambio de tema turno 6 (`Cambiemos de tema: FAISS`) | **PASS** | `merge_ratio=0.0`, `reset=True`, `lang=ES` |
| Persistencia de idioma (`sticky`) | **PASS** | 25/25 turnos en `ES` |
| Aislamiento entre sesiones (`sess-A` vs `sess-B`) | **PASS** | `sess-B` intacta tras 25 turnos en `sess-A` |
| Persistencia de Memoria de Trabajo tras cierre y reapertura de SQLite (reinicio simulado) | **PASS** | Variables `cliente` y `wf_skill` recuperadas sin pérdida y sin fuga entre sesiones |

## 3. Regresión automatizada ejecutada

- `test_deterministic_continuity.py` + `test_context_budget_manager.py` + `test_hardening_4e_budget_policy.py` + `test_resource_budget_resolver.py` + `test_phase_2_1s_core_simplification.py` + `test_phase_2_1t_language_anchor.py` + `test_graph_failure_isolation_hardening.py` + `test_rag_isolation_integrity.py` → incluidos en la corrida de **108 passed, 0 failed (18.26 s)**.

## 4. Defecto encontrado y corregido

- **`runtime/coordinator/continuity_resolver.py` (línea 28):** `contract.turn_number` lanzaba `AttributeError` cuando `contract.snapshot` era `None`. **Corregido** con `getattr(contract, "turn_number", 0)`.

## 5. Veredicto

**PASS** — Continuidad multi-turno, límites de memoria, aislamiento entre sesiones y persistencia ante reinicio verificados.
