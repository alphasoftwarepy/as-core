"""Unit tests for RAG BM25 raw relevance threshold (prevents stopword/single-term hijacking)."""

from types import SimpleNamespace

from api.rag_service import BM25Index


def _make_chunks():
    return [
        SimpleNamespace(id="c1", text="Sheet Agosto IVA BELEN 13/08 monto 100.000 pago 40.000 de factura"),
        SimpleNamespace(id="c2", text="Sheet Agosto IVA RVA 13/08 servicio mensual alquiler"),
        SimpleNamespace(id="c3", text="Resumen compras oficina papeleria tinta impresora"),
        SimpleNamespace(id="c4", text="Planilla sueldos personal administrativo turno manana"),
    ]


def test_bm25_rejects_single_term_coincidental_hits():
    bm25 = BM25Index(_make_chunks())
    assert bm25.search("¿Cuál es la tasa general del IVA en Paraguay?") == []
    assert bm25.search("Un bate y una pelota cuestan juntos Gs. 110.000. El bate cuesta Gs. 100.000 más.") == []
    assert bm25.search("Viaje corto cuesta Gs. 40.000 de transporte.") == []
    assert bm25.search("Si adelantas al que va en segundo lugar") == []


def test_bm25_keeps_legitimate_multi_term_document_query():
    bm25 = BM25Index(_make_chunks())
    hits = bm25.search("Muéstrame los movimientos de IVA BELEN 13/08")
    assert hits
    assert hits[0][0] == "c1"
    assert hits[0][1] == 1.0
