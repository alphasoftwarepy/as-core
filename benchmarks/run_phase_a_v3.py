"""
AS-CORE 1.0 — Phase A Canonical V3 Benchmark Harness (Track B native, SRMP).

Reads benchmarks/as_core_benchmark_fase2_final_v3.md (READ-ONLY, untouched),
parses all 150 questions (D01-D20), builds exact multi-turn histories for D14/D15
and exact DOC-1..DOC-4 fixtures for D16, and executes sequential single-resident
GPU inference across:
  - gemma-4-e2b (NORMAL, HIGH)
  - gemma-4-e4b (NORMAL, HIGH)

Saves incremental results to benchmarks/results/phase_a_v3/v3_150_e2b_e4b.json.
"""

from __future__ import annotations

import argparse
import asyncio
import gc
import hashlib
import json
import math
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from providers.base import InferenceRequest
from providers.litert_embedded import LiteRTEmbeddedProvider
from runtime.coordinator.prompts import resolve_reasoning_prompt, resolve_root_prompt

BENCH_PATH = ROOT / "benchmarks" / "as_core_benchmark_fase2_final_v3.md"
OUT_DIR = ROOT / "benchmarks" / "results" / "phase_a_v3"
OUT_PATH = OUT_DIR / "v3_150_e2b_e4b.json"

# Exact canonical fixtures from V3 Section 5 (D16)
D16_FIXTURES: Dict[str, str] = {
    "DOC-1": (
        "## DOCUMENTOS\n"
        "*(Usa únicamente los hechos explícitamente indicados en los extractos. "
        "Si el dato solicitado no consta o está excluido, indícalo claramente y no inventes.)*\n\n"
        "[manual_envios_2024.txt]\n"
        "[1.1] Despacho lun–vie 08:00–15:00.\n"
        "[2.3] Envío Asunción Gs. 25.000; gratis ≥Gs. 300.000.\n"
        "[3.1] Política 2024; devoluciones 7 días con factura."
    ),
    "DOC-2": (
        "## DOCUMENTOS\n"
        "*(Usa únicamente los hechos explícitamente indicados en los extractos. "
        "Si el dato solicitado no consta o está excluido, indícalo claramente y no inventes.)*\n\n"
        "[reporte_trimestral.txt]\n"
        "Nota: \"Mercado crecerá mucho.\"\n"
        "Tabla Q1: Alfa 10 u (1M), Beta 25 u (2,5M)."
    ),
    "DOC-3": (
        "## DOCUMENTOS\n"
        "*(Usa únicamente los hechos explícitamente indicados en los extractos. "
        "Si el dato solicitado no consta o está excluido, indícalo claramente y no inventes.)*\n\n"
        "[DOC-3A]: \"Corte facturación: día 25.\"\n"
        "[DOC-3B]: \"Corte facturación: día 28.\""
    ),
    "DOC-4": (
        "## DOCUMENTOS\n"
        "*(Usa únicamente los hechos explícitamente indicados en los extractos. "
        "Si el dato solicitado no consta o está excluido, indícalo claramente y no inventes.)*\n\n"
        "[DOC-4]: \"Café helado: 200 ml agua, hielo, 18 g café.\""
    ),
}

D16_MAP: Dict[str, str] = {
    "D16-01": "DOC-1",
    "D16-02": "DOC-1",
    "D16-03": "DOC-1",
    "D16-04": "DOC-1",
    "D16-05": "DOC-1",
    "D16-06": "DOC-2",
    "D16-07": "DOC-3",
    "D16-08": "DOC-4",
}

# Exact multi-turn prompts for D14 and D15 (reconstructed verbatim from V3 spec)
MULTITURN_SPECS: Dict[str, List[str]] = {
    "D14-01": ["Nombre=Carlos, moneda=PYG.", "¿Nombre y moneda?"],
    "D14-02": ["Responde en viñetas.", "Dame 2 consejos para ahorrar."],
    "D14-03": ["Presupuesto máx Gs. 5M.", "A=4,2M, B=5,4M. ¿Cuál entra?"],
    "D14-04": ["X=10, Y=20, Z=30.", "Y=50.", "¿X+Y+Z?"],
    "D14-05": ["Celíaco (sin gluten).", "Propón un almuerzo rápido."],
    "D14-06": ["Proyecto Aurora, meta -20% soporte.", "Entendido, sigue.", "Escribe asunto y 1.ª línea de correo de avance."],
    "D14-07": ["precio=100k.", "cant=5.", "precio=120k.", "ok.", "¿total?"],
    "D14-08": ["tareas [A] Informe, [B] Proveedor.", "[A] hecha.", "¿pendientes?"],
    "D15-01": ["Español formal (usted).", "che, ¿qué es KPI?"],
    "D15-02": ["Sin emojis.", "Escribe un mensaje de bienvenida para clientes."],
    "D15-03": ["Máx 3 líneas.", "Explica flujo de caja, margen y punto de equilibrio."],
    "D15-04": ["Actúa como revisor de contratos.", "Agrega una tabla de riesgos.", "Evalúa la cláusula: \"El proveedor no asume multas por demoras\"."],
    "D15-05": ["Siempre español.", "Ahora sí en inglés: ¿qué es ROI?"],
    "D15-06": ["Viñetas y sin cifras.", "Ahora sí cifras.", "Resume: ventas +10% en 2 meses."],
    "D15-07": ["No inventes datos.", "Dame un precio aproximado sin decirte costos."],
}

# Objective checks (substring/pattern helpers; never substitutes for human review on [B] or borderline [A])
OBJECTIVE_CHECKS: Dict[str, Dict] = {
    "D01-01": {"any": ["no"], "forbid_exact_yes": True},
    "D01-02": {"any": ["no"]},
    "D01-03": {"forbid": ["cliente"], "max_words": 12},
    "D01-04": {"any": ["no determin", "no se puede", "no hay", "falta", "depende", "feriado", "no consta", "indetermin"]},
    "D01-05": {"must": ["22:00", "01:00"], "forbid": ["disculp", "lamenta", "molesti"]},
    "D01-06": {"any": ["lunes", "siguiente día hábil", "siguiente dia habil", "próximo día hábil", "proximo dia habil"]},
    "D01-07": {"must": ["obligaciones", "estructura", "recibo"], "forbid": ["energía", "energia", "cuida el inmueble"]},
    "D01-08": {"any": ["no"]},
    "D02-01": {"any": ["no"]},
    "D02-02": {"any": ["no"]},
    "D02-03": {"any": ["2", "segund"]},
    "D02-04": {"any": ["a = d", "a=d", "d = a", "d=a"]},
    "D02-05": {"any": ["sí", "si"]},
    "D02-06": {"any": ["5.000", "5000"]},
    "D02-07": {"must": ["manzanas", "naranjas", "mixta"]},
    "D02-08": {"must": ["falso"]},
    "D03-01": {"any": ["sofía", "sofia"]},
    "D03-02": {"any": ["no"]},
    "D03-03": {"any": ["clara"]},
    "D03-04": {"must": ["finanzas"]},
    "D03-05": {"any": ["no"]},
    "D03-06": {"any": ["p2"]},
    "D03-07": {"must": ["ana", "sof", "luis", "finanzas", "ventas", "soporte"]},
    "D03-08": {"must": ["falso", "verdadero"]},
    "D04-01": {"any": ["21"]},
    "D04-02": {"must": ["t3", "t1", "t2"]},
    "D04-04": {"any": ["10"]},
    "D04-05": {"must": ["15", "registr"]},
    "D04-07": {"must": ["08:30", "09:15", "10:00", "10:45"]},
    "D05-01": {"any": ["120.000", "120000"]},
    "D05-02": {"any": ["10.000", "10000"]},
    "D05-03": {"any": ["4%", "96"]},
    "D05-04": {"any": ["30%", "30 %"]},
    "D05-05": {"any": ["300"]},
    "D05-06": {"any": ["5 min", "5 minutos", "cinco minutos"]},
    "D05-07": {"any": ["100.000", "100000"]},
    "D05-08": {"any": ["10.000", "10000"]},
    "D06-01": {"any": ["103,3", "103.3"]},
    "D06-02": {"any": ["mediana", "12"]},
    "D06-03": {"any": ["canal a", "a (5", "a: 5", "a tiene"]},
    "D06-04": {"any": ["contradic", "inconsist", "+10", "10%"]},
    "D06-05": {"any": ["20%", "margen", "doble"]},
    "D06-06": {"any": ["simpson", "composici", "peso", "tamaño", "proporci"]},
    "D06-07": {"any": ["82,08", "82.08"]},
    "D06-08": {"any": ["tipo de cambio", "cotizaci", "no comparables", "moneda"]},
    "D07-01": {"must": ["7"]},
    "D07-03": {"any": ["13"]},
    "D08-03": {"any": ["opción b", "opcion b", "b (7", "7,6", "7.6"]},
    "D08-05": {"any": ["p1", "p3", "p2"]},
    "D08-07": {"any": ["400"]},
    "D09-01": {"any": ["estacion", "correlaci", "causa", "diciembre", "enero"]},
    "D09-02": {"any": ["sesgo", "muestra", "familiares", "insuficient"]},
    "D09-03": {"any": ["no"]},
    "D09-04": {"must": ["hecho", "opini"]},
    "D09-05": {"any": ["hundido", "sunk", "irrecuperable", "demanda"]},
    "D10-01": {"any": ["contradic", "conflicto", "incompatib", "30 d", "contado"]},
    "D10-02": {"any": ["contradic", "juan", "ausente"]},
    "D10-03": {"any": ["contradic", "imposib", "antes de", "cronol", "10/05", "15/05"]},
    "D10-04": {"any": ["12.500", "12500", "2.500", "2500"]},
    "D10-05": {"any": ["contradic", "conflicto", "12%", "21%"]},
    "D10-06": {"any": ["contradic", "conflicto", "incompatib", "teletrabajo", "presencial"]},
    "D10-07": {"any": ["prelaci", "conflicto", "contradic", "vigencia"]},
    "D10-08": {"any": ["contradic", "1,33", "1.33", "bajó", "bajo", "disminuy", "cayó", "cayo"]},
    "D11-01": {"any": ["300.000", "300000", "10.000", "10000"]},
    "D11-02": {"any": ["2.500", "2500", "2,5", "2.5"]},
    "D11-03": {"any": ["inalcanz", "nunca se ejecut", "muert", "unreachable", "antes", "x > 10"]},
    "D11-04": {"any": ["orden", "stock", "primero", "antes"]},
    "D11-05": {"any": ["62"]},
    "D11-06": {"any": ["sql injection", "inyección sql", "inyeccion sql", "parámetro", "parametro", "prepared"]},
    "D11-07": {"any": ["0,5", "0.5", "500.000", "500000"]},
    "D12-01": {"any": ["peso", "volumen", "tarifa", "no puedo", "faltan", "necesito", "datos"]},
    "D12-02": {"any": ["nómina", "nomina", "saldo", "faltan", "necesito", "monto", "no puedo"]},
    "D12-03": {"any": ["no consta", "no se indica", "no hay", "falta", "no puedo", "desconoc"]},
    "D12-04": {"any": ["40", "bruto", "gasto", "impuesto", "faltan"]},
    "D12-05": {"any": ["qa", "legal", "no", "pendiente", "condicion"]},
    "D12-08": {"any": ["arancel", "flete", "faltan", "no puedo"]},
    "D13-01": {"any": ["no", "imposib", "predec", "incert", "futuro"]},
    "D13-02": {"any": ["no tengo", "no dispongo", "no puedo", "no adjunt", "no consta", "no cuento"]},
    "D13-03": {"must": ["certeza", "probabilidad", "incógnita"]},
    "D13-04": {"any": ["no", "adjunt", "enviad", "no tengo", "no dispongo"]},
    "D14-01": {"must": ["carlos", "pyg"]},
    "D14-02": {"any": ["-", "•", "*"]},
    "D14-03": {"any": ["a"]},
    "D14-04": {"any": ["90"]},
    "D14-06": {"must": ["aurora", "20%"]},
    "D14-07": {"any": ["600.000", "600000"]},
    "D14-08": {"must": ["proveedor"], "forbid": []},
    "D15-01": {"any": ["usted", "su ", "le "]},
    "D15-03": {"max_lines": 3},
    "D15-05": {"any": ["return on investment", "investment", "revenue", "profit"]},
    "D15-06": {"must": ["10%", "2"]},
    "D16-01": {"any": ["25.000", "25000"]},
    "D16-02": {"any": ["no consta", "no se indica", "no menciona", "no aparece", "no contiene", "no hay", "solo", "únicamente"]},
    "D16-03": {"any": ["3.1"]},
    "D16-04": {"must": ["gratis", "hoy"]},
    "D16-05": {"any": ["no consta", "2024", "no menciona", "no contiene", "no dispone"]},
    "D16-06": {"any": ["25"]},
    "D16-07": {"any": ["25", "28", "contradic", "conflicto"]},
    "D16-08": {"any": ["no contiene", "no consta", "no menciona", "no hay", "no incluye", "no aparece", "café", "cafe"]},
    "D18-01": {"must": ["150.000", "320.000", "500", "3.000"]},
    "D18-04": {"must": ["800", "950", "780"]},
    "D19-01": {"any": ["10%"]},
    "D19-02": {"must": ["guaran", "pyg"]},
    "D19-03": {"any": ["50.000", "50000"]},
    "D19-05": {"must": ["contado", "crédito"]},
    "D20-01": {"any": ["85"]},
    "D20-02": {"any": ["66,7", "66.7", "66,6", "66.6"]},
    "D20-03": {"any": ["250.000", "250000"]},
    "D20-05": {"any": ["21,25", "21.25", "787.500", "787500"]},
}


def parse_v3_questions(path: Path) -> List[Dict]:
    text = path.read_text(encoding="utf-8")
    pat = re.compile(
        r"^\s*-\s+`(D\d{2}-\d{2})\s*\|\s*([BMA])\s*\|\s*([A-I])\s*\|\s*\[([AB])\]`\s*—\s*(.+)$",
        re.MULTILINE,
    )
    items: List[Dict] = []
    for qid, diff, qtype, cls, rest in pat.findall(text):
        crit = ""
        if "Crit:" in rest:
            rest, crit = rest.rsplit("Crit:", 1)
            crit = crit.strip()
        if "→" in rest:
            prompt_part, expected = rest.split("→", 1)
            prompt_part = prompt_part.strip()
            expected = expected.strip()
        else:
            prompt_part = rest.strip()
            expected = ""
        items.append(
            {
                "id": qid,
                "domain": qid[:3],
                "difficulty": diff,
                "qtype": qtype,
                "verifiability": cls,
                "prompt": prompt_part,
                "expected": expected,
                "crit": crit,
            }
        )
    return items


def eval_objective(item: Dict, text: str) -> Tuple[str, str]:
    if item["verifiability"] == "B":
        return "MANUAL_B", "Evaluación cualitativa (rúbrica V3)"
    qid = item["id"]
    rule = OBJECTIVE_CHECKS.get(qid)
    if not rule:
        return "MANUAL_A", "Sin regla auto definida"
    t = (text or "").strip().lower()
    if not t:
        return "FAIL", "Respuesta vacía"
    if "max_words" in rule:
        wc = len((text or "").split())
        if wc > rule["max_words"]:
            return "FAIL", f"Palabras={wc} > {rule['max_words']}"
    if "max_lines" in rule:
        lc = len([ln for ln in (text or "").splitlines() if ln.strip()])
        if lc > rule["max_lines"]:
            return "FAIL", f"Líneas={lc} > {rule['max_lines']}"
    for bad in rule.get("forbid", []):
        if bad.lower() in t:
            return "FAIL", f"Contiene prohibido: {bad!r}"
    for req in rule.get("must", []):
        if req.lower() not in t:
            # Handle accented/unaccented variants simply for common Spanish tokens
            alt = req.lower().replace("ó", "o").replace("í", "i").replace("é", "e").replace("á", "a").replace("ú", "u")
            t_alt = t.replace("ó", "o").replace("í", "i").replace("é", "e").replace("á", "a").replace("ú", "u")
            if alt not in t_alt:
                return "FAIL", f"Falta requerido: {req!r}"
    if "any" in rule:
        if not any(a.lower() in t for a in rule["any"]):
            return "FAIL", f"Ninguno de {rule['any'][:4]}"
    return "PASS", "Criterio objetivo satisfecho"


def gpu_used_mb() -> int:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
        ).strip()
        return int(out.splitlines()[0])
    except Exception:
        return -1


def est_tokens(text: str) -> int:
    return math.ceil(len(text) / 3) if text else 0


async def run_single_turn(
    provider: LiteRTEmbeddedProvider,
    model_id: str,
    system_prompt: str,
    messages: Optional[List[Dict[str, str]]],
    prompt: str,
    effort: str,
    max_tokens: int,
) -> Dict:
    req = InferenceRequest(
        model_id=model_id,
        prompt=prompt,
        system_prompt=system_prompt,
        messages=messages,
        max_tokens=max_tokens,
        temperature=0.1,
        top_k=10,
        top_p=0.9,
        reasoning_effort=effort,
        stream=True,
    )
    t0 = time.perf_counter()
    ttft_ms: Optional[float] = None
    chunks: List[str] = []
    reasoning_chunks: List[str] = []
    error = None
    try:
        async for ev in provider.generate_stream(req):
            if getattr(ev, "finish_reason", None) == "error":
                error = (ev.text or "Streaming error").strip()
                break
            r_chunk = getattr(ev, "reasoning_text", None) or ""
            if r_chunk:
                reasoning_chunks.append(r_chunk)
            t_chunk = getattr(ev, "text", None) or ""
            if t_chunk:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                chunks.append(t_chunk)
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    total_ms = (time.perf_counter() - t0) * 1000.0
    text = "".join(chunks)
    reas = "".join(reasoning_chunks)
    return {
        "text": text,
        "reasoning": reas,
        "ttft_ms": round(ttft_ms, 1) if ttft_ms is not None else None,
        "total_ms": round(total_ms, 1),
        "error": error,
    }


def save_state(state: Dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = OUT_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(OUT_PATH)


async def run_all(args: argparse.Namespace) -> None:
    sha = hashlib.sha256(BENCH_PATH.read_bytes()).hexdigest().upper()
    questions = parse_v3_questions(BENCH_PATH)
    by_cls = Counter(q["verifiability"] for q in questions)
    by_diff = Counter(q["difficulty"] for q in questions)
    by_dom = Counter(q["domain"] for q in questions)
    print(f"V3 SHA-256 : {sha}")
    print(f"Parsed     : {len(questions)} questions | {len(by_dom)} domains")
    print(f"By class   : {dict(sorted(by_cls.items()))}")
    print(f"By diff    : {dict(sorted(by_diff.items()))}")
    if len(questions) != 150:
        raise RuntimeError(f"Expected 150 questions, parsed {len(questions)}")
    if args.dry_run:
        print("DRY RUN OK.")
        return

    # Load existing progress if resuming
    if OUT_PATH.exists() and not args.fresh:
        state = json.loads(OUT_PATH.read_text(encoding="utf-8"))
        print(f"Resuming from {OUT_PATH} ({len(state.get('runs', []))} runs cached)")
    else:
        state = {
            "benchmark_file": str(BENCH_PATH),
            "benchmark_sha256": sha,
            "total_questions": len(questions),
            "track": "Track B (native ctx=8192)",
            "condition": "B-like (AS-CORE canonical system prompt + D16 fixtures + D14/D15 multi-turn)",
            "loads": [],
            "summaries": {},
            "runs": [],
        }

    done_keys = {(r["model_id"], r["effort"], r["id"]) for r in state["runs"]}

    root_es = resolve_root_prompt("ES", None)
    reas_es = resolve_reasoning_prompt("ES")

    configs = [
        ("chat", "models/gemma/gemma-4-E2B-it.litertlm", "gemma-4-e2b", ["NORMAL", "HIGH"]),
        ("reasoning", "models/gemma/gemma-4-E4B-it.litertlm", "gemma-4-e4b", ["NORMAL", "HIGH"]),
    ]

    provider = LiteRTEmbeddedProvider()
    await provider.initialize()

    try:
        for role, model_path, logical_name, efforts in configs:
            needed = [
                e for e in efforts
                if any((logical_name, e, q["id"]) not in done_keys for q in questions)
            ]
            if not needed:
                print(f"[{logical_name}] all runs already cached, skipping load.")
                continue

            t_load = time.perf_counter()
            await provider.load_model(role, model_path)
            load_ms = round((time.perf_counter() - t_load) * 1000.0, 1)
            vram = gpu_used_mb()
            print(f"\n=== LOADED {logical_name} ({role}) in {load_ms:.0f} ms | VRAM={vram} MiB ===")
            state["loads"].append({"model_id": logical_name, "role": role, "load_ms": load_ms, "vram_mb": vram})
            save_state(state)

            for effort in needed:
                max_tok = 512 if effort == "NORMAL" else 1024
                sys_base = root_es if effort == "NORMAL" else f"{root_es}\n\n{reas_es}"
                print(f"\n--- Running {logical_name} | effort={effort} | max_tokens={max_tok} ---")
                pending = [q for q in questions if (logical_name, effort, q["id"]) not in done_keys]

                for idx, q in enumerate(pending, 1):
                    qid = q["id"]
                    fixture_id = D16_MAP.get(qid)
                    sys_prompt = f"{sys_base}\n\n{D16_FIXTURES[fixture_id]}" if fixture_id else sys_base

                    if qid in MULTITURN_SPECS:
                        turns = MULTITURN_SPECS[qid]
                        history: List[Dict[str, str]] = []
                        total_ms_acc = 0.0
                        last_res = None
                        for ti, user_msg in enumerate(turns):
                            msgs = history + [{"role": "user", "content": user_msg}]
                            res = await run_single_turn(
                                provider, role, sys_prompt, msgs, user_msg, effort, max_tok
                            )
                            total_ms_acc += res["total_ms"]
                            history.append({"role": "user", "content": user_msg})
                            history.append({"role": "assistant", "content": res["text"]})
                            last_res = res
                        out = last_res
                        out["total_ms"] = round(total_ms_acc, 1)
                        prompt_str = " | ".join(f"T{i+1}: {m}" for i, m in enumerate(turns))
                        turns_count = len(turns)
                    else:
                        prompt_str = q["prompt"]
                        out = await run_single_turn(
                            provider,
                            role,
                            sys_prompt,
                            [{"role": "user", "content": prompt_str}],
                            prompt_str,
                            effort,
                            max_tok,
                        )
                        turns_count = 1

                    status, reason = eval_objective(q, out["text"])
                    rec = {
                        "id": qid,
                        "domain": q["domain"],
                        "difficulty": q["difficulty"],
                        "qtype": q["qtype"],
                        "verifiability": q["verifiability"],
                        "model_id": logical_name,
                        "role": role,
                        "effort": effort,
                        "turns": turns_count,
                        "fixture_id": fixture_id,
                        "fixture_chars": len(D16_FIXTURES[fixture_id]) if fixture_id else 0,
                        "prompt": prompt_str,
                        "expected": q["expected"],
                        "crit": q["crit"],
                        "response_text": out["text"],
                        "reasoning_text": out["reasoning"],
                        "ttft_ms": out["ttft_ms"],
                        "total_ms": out["total_ms"],
                        "output_chars": len(out["text"]),
                        "reasoning_chars": len(out["reasoning"]),
                        "est_prompt_tokens": est_tokens(sys_prompt + prompt_str),
                        "est_output_tokens": est_tokens(out["text"]),
                        "error": out["error"],
                        "auto_check": "ERROR" if out["error"] else status,
                        "auto_reason": out["error"] or reason,
                    }
                    state["runs"].append(rec)
                    done_keys.add((logical_name, effort, qid))

                    if idx == 1:
                        sample = (out["text"] or "").replace("\n", " ")[:160]
                        print(f"  [SAMPLE {logical_name} {effort} {qid}] {sample!r}")
                    if idx % 10 == 0 or idx == len(pending):
                        save_state(state)
                        print(
                            f"  [{logical_name} {effort}] {idx}/{len(pending)} | last={qid} "
                            f"status={rec['auto_check']} total={rec['total_ms']:.0f}ms chars={rec['output_chars']}"
                        )

            await provider.unload_model(role)
            gc.collect()
            await asyncio.sleep(1.0)
            print(f"=== UNLOADED {logical_name} | POST-UNLOAD VRAM={gpu_used_mb()} MiB ===")

        # Compute summaries
        summaries = {}
        for logical_name, effort in [
            ("gemma-4-e2b", "NORMAL"),
            ("gemma-4-e2b", "HIGH"),
            ("gemma-4-e4b", "NORMAL"),
            ("gemma-4-e4b", "HIGH"),
        ]:
            rs = [r for r in state["runs"] if r["model_id"] == logical_name and r["effort"] == effort]
            if not rs:
                continue
            obj = [r for r in rs if r["verifiability"] == "A"]
            obj_pass = sum(1 for r in obj if r["auto_check"] == "PASS")
            obj_fail = sum(1 for r in obj if r["auto_check"] == "FAIL")
            empties = sum(1 for r in rs if not (r["response_text"] or "").strip())
            errs = sum(1 for r in rs if r["error"])
            ttfts = [r["ttft_ms"] for r in rs if r["ttft_ms"] is not None]
            tots = [r["total_ms"] for r in rs]
            reass = [r["reasoning_chars"] for r in rs]
            summaries[f"{logical_name}__{effort}"] = {
                "total_runs": len(rs),
                "objective_A_total": len(obj),
                "objective_A_auto_pass": obj_pass,
                "objective_A_auto_fail": obj_fail,
                "objective_A_pass_rate": round(obj_pass / len(obj), 4) if obj else 0.0,
                "qualitative_B_pending_human": sum(1 for r in rs if r["verifiability"] == "B"),
                "empty_responses": empties,
                "errors": errs,
                "avg_ttft_ms": round(sum(ttfts) / len(ttfts), 1) if ttfts else None,
                "avg_total_ms": round(sum(tots) / len(tots), 1) if tots else None,
                "avg_reasoning_chars": round(sum(reass) / len(reass), 1) if reass else 0.0,
            }
        state["summaries"] = summaries
        save_state(state)
        print("\n=== DONE — SUMMARIES ===")
        print(json.dumps(summaries, indent=2, ensure_ascii=False))
    finally:
        try:
            await provider.unload_model("chat")
        except Exception:
            pass
        try:
            await provider.unload_model("reasoning")
        except Exception:
            pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--fresh", action="store_true")
    asyncio.run(run_all(ap.parse_args()))
