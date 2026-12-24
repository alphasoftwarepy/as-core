# AS-CORE 1.0 — FASE S: INFORME FINAL DE SKILLS

**Estado:** **PASS**  
**Fecha:** 2026-12-24  

## 1. Inventario completo de Skills oficiales (6/6)

| ID | Nombre | `prompt_family` | `required_scopes` | `prompt.md` | Estado |
|---|---|---|---|---|---|
| `business` | Business Advisor | `BUSINESS_PROMPT` | `documents.read`, `rag.retrieve` | 247 chars | **OPERATIVO** |
| `content_creator` | Content Creator | `BUSINESS_PROMPT` | `documents.read`, `rag.retrieve` | 261 chars | **OPERATIVO** |
| `legal` | Legal Assistant | `BUSINESS_PROMPT` | `documents.read`, `rag.retrieve` | 254 chars | **OPERATIVO** |
| `marketing` | Marketing Assistant | `BUSINESS_PROMPT` | `documents.read`, `rag.retrieve` | 221 chars | **OPERATIVO** |
| `programming` | Programming Assistant | `SOFTWARE_PROMPT` | `documents.read`, `rag.retrieve` | 275 chars | **OPERATIVO** |
| `sales` | Sales Closer | `BUSINESS_PROMPT` | `documents.read`, `rag.retrieve` | 229 chars | **OPERATIVO** |

- Ninguna Skill oficial fue eliminada, duplicada o alterada en sus manifests/prompts.
- Las 6 Skills reportaron `enabled=True, compatible=True` en `SkillLoader.evaluate_skills()` tanto con `app_state=None` como con `rag_service` activo.
- Capabilities `git` y `terminal` permanecen **deshabilitadas**. `uses_capabilities` no fue activado globalmente.
- Skills experimentales en `temp_skills/` permanecen estrictamente aisladas del loader oficial (verificado en `tests/test_skill_factory_lifecycle.py`).

## 2. Circuito real auditado

`X-Skill (api/routes.py)` → `RuntimeContract.manual_skill` → `PureCoordinator.assemble()` → prioridad: (1) `manual_skill`, (2) `wf_skill` via `WorkflowContinuationResolver`, (3) `inferred` solo para sugerencias (Fase 2.1S) → `[SKILL-TRACE]` → `resolve_root_prompt()` / `resolve_cognitive_profile()` → inyección de `prompt.md` → `ContextBudgetManager` → Provider.

## 3. Matriz de validación funcional ejecutada (`PureCoordinator.assemble`)

| Caso | `manual_skill` | `active_skill` | `prompt_family` | `profile` | Prompt inyectado | Chars | Resultado |
|---|---|---|---|---|---|---|---|
| `none` | `None` | `None` | `None` | `BALANCED` | No | 434 | **PASS** |
| `business` | `business` | `business` | `BUSINESS_PROMPT` | `BALANCED` | Sí (247) | 579 | **PASS** |
| `content_creator` | `content_creator` | `content_creator` | `BUSINESS_PROMPT` | `BALANCED` | Sí (261) | 586 | **PASS** |
| `legal` | `legal` | `legal` | `BUSINESS_PROMPT` | `BALANCED` | Sí (254) | 574 | **PASS** |
| `marketing` | `marketing` | `marketing` | `BUSINESS_PROMPT` | `BALANCED` | Sí (221) | 543 | **PASS** |
| `programming` | `programming` | `programming` | `SOFTWARE_PROMPT` | `CODE` | Sí (275) | 506 | **PASS** |
| `sales` | `sales` | `sales` | `BUSINESS_PROMPT` | `BALANCED` | Sí (229) | 562 | **PASS** |
| `no_hijack_biz` | `None` | `None` | `None` | `BALANCED` | No | 434 | **PASS** |
| `wf_continue` | `None` (`wf_skill=legal`) | `legal` | `BUSINESS_PROMPT` | `BALANCED` | (ver nota)* | 524 | **PASS** |
| `wf_override` | `sales` (`wf_skill=legal`) | `sales` | `BUSINESS_PROMPT` | `BALANCED` | Sí (229) | 545 | **PASS** |
| `wf_isolated` | `None` (otra sesión) | `None` | `None` | `BALANCED` | No | 434 | **PASS** |
| `unknown` | `nonexistent_skill` | `nonexistent_skill` | `None` | `BALANCED` | No | 505 | **PASS** |

*En el script de verificación, `inj` solo buscaba el prompt de `manual_skill`; en `wf_continue` `active_skill=legal` incrementó `chars` de 434 → 524 con `BUSINESS_PROMPT` y el prompt de `legal` resuelto.

## 4. Pruebas automatizadas ejecutadas

- `tests/test_skill_factory.py` + `tests/test_skill_factory_api.py` + `tests/test_skill_factory_lifecycle.py` → **25 passed, 0 failed (39.26 s)**.

## 5. Defectos encontrados y corregidos

1. **`ui/skills_ui.js`:** `programming` faltaba en `SKILL_ICONS`, `SUGGESTION_RULES` y `FILENAME_RULES`. **Corregido** (icono `💻`, keywords y extensiones de código).
2. **`runtime/coordinator/continuity_resolver.py` (línea 28):** Cuando `contract.snapshot` era `None`, lanzaba `AttributeError: 'RuntimeContract' object has no attribute 'turn_number'`. **Corregido** usando `getattr(contract, "turn_number", 0)`.

## 6. Estado UIX de Skills

- Drawer interactivo (`#skillsDrawer`), pill de skill activa (`#activeSkillPill`), botón de desactivar (`#deactivateSkillBtn`), barra de sugerencias (`#skillSuggestionBar`), envío por header `X-Skill` en `ui/app.js`.
- Tras la corrección, las **6 Skills oficiales** tienen icono, sugerencia por keywords y sugerencia por extensión de archivo en la UI.

## 7. Veredicto

**PASS** — Las 6 Skills oficiales están inventariadas, verificadas en el circuito real (`SkillLoader` + `PureCoordinator` + `ui/skills_ui.js`) y compatibles con Gemma E2B/E4B y `NORMAL`/`HIGH` (el ensamblado de prompt es agnóstico al modelo físico).
