# Reasoning Channel & Provider Sampling Contract

> **Status:** IMPLEMENTED (`main`, commit `6df80ae`). All new flags default to `false` / `"off"`.

## Overview

AS-Core separates model-internal reasoning from user-facing output using the existing `InferenceResult.reasoning_text` contract ([providers/base.py](../providers/base.py)). No reasoning text is ever appended to `delta.content`, `assistant_buffer`, SQLite chat history, or Working Memory.

## Provider Controls

| Provider | Flag in `config.yaml` | Default | Behavior when enabled |
|---|---|---:|---|
| `litert_embedded` | `providers.litert_embedded.apply_sampling` | `false` | Passes `litert_lm.SamplerConfig(temperature, top_k, top_p)` and `max_output_tokens=request.max_tokens`. Invalid values log `[PARAM-APPLY] ... applied=false` and fall back without crashing. |
| `litert_embedded` | `models.<role>.reasoning.thinking` | `"off"` | Passes `ThinkingConfig(enable_thinking=True, thinking_token_budget=...)` and `filter_channel_content_from_kv_cache=True`. Extracts `Message.channels['thought']` into `InferenceResult.reasoning_text`. |
| `llamacpp` | `providers.llamacpp.send_top_k` | `false` | Includes `top_k` in `/v1/chat/completions` JSON payload when `top_k` is a positive integer. Existing `reasoning_content` extraction remains active. |

## SSE Visibility Modes (`reasoning_visibility`)

Configured at top level in `config.yaml` (default `"off"`) and passed to `stream_inference_results()` in [api/streaming.py](../api/streaming.py):

- **`off` (default):** Drops `reasoning_text`. Output SSE JSON is byte-identical to legacy behavior (`reasoning_content` key omitted).
- **`trace`:** Logs `[REASONING-TRACE] model=<id> chars=<N> sha256=<prefix>` in `finally`. Never logs raw reasoning text; SSE output is unchanged.
- **`stream`:** Emits a dedicated SSE chunk containing only `delta.reasoning_content` (omitting `content`). Never touches `assistant_buffer` or SQLite.

## Known Limitations

- In LiteRT-LM (`0.21.0`), `max_output_tokens` counts both thinking and final answer tokens.
- In our Phase 0.1 probe against `llama-server b10649`, `OLMoE-1B-7B-0924-Instruct` and `Qwen3VL-8B-Instruct` returned `reasoning_content` of 0 chars under both default flags and `--jinja --reasoning-format deepseek`.
- The agent/non-leased streaming calls in `api/routes.py` (`L608`, `L628`) currently rely on the safe `"off"` default rather than forwarding `reasoning_visibility`.

## Verification

```powershell
pytest tests/test_litert_stream_api.py tests/test_llamacpp_payload_topk.py tests/test_litert_sampling.py tests/test_reasoning_channel_providers.py tests/test_streaming_reasoning.py -v
```
