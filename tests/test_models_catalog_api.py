"""Unit tests for Fase C: backward-compatible dynamic /v1/models catalog."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from api.main import app


def test_models_endpoint_exposes_declared_capabilities_separately_from_measured():
    settings = SimpleNamespace(
        models={
            "chat": {
                "provider": "litert_embedded",
                "context_size": 8192,
                "capabilities": ["conversation", "planning"],
                "reasoning": {"thinking": "off"},
            },
            "olmoe": {
                "provider": "llamacpp",
                "context_size": 4096,
                "capabilities": ["conversation", "coding"],
            },
        }
    )
    engine = MagicMock()
    engine.get_registered_models.return_value = [
        {"id": "chat", "owned_by": "as-code"},
        {"id": "olmoe", "owned_by": "as-code"},
    ]
    app.state.settings = settings
    app.state.engine = engine

    client = TestClient(app)
    resp = client.get("/v1/models")
    assert resp.status_code == 200
    body = resp.json()
    assert body["object"] == "list"
    by_id = {m["id"]: m for m in body["data"]}
    assert by_id["chat"]["provider"] == "litert_embedded"
    assert by_id["chat"]["context_size"] == 8192
    assert by_id["chat"]["supports_thinking"] is True
    assert by_id["chat"]["declared_capabilities"] == ["conversation", "planning"]
    assert by_id["chat"]["measured_metrics"] is None
    assert by_id["olmoe"]["supports_thinking"] is False
    assert by_id["olmoe"]["context_size"] == 4096
