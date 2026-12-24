"""Controlled isolation & referential integrity tests for RAG project/session scoping."""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from api.project_models import Project, ProjectBase, ProjectChat, ProjectDocument
from api.rag_models import Base as RAGBase, RAGDocument, RAGDocumentChunk
from api.rag_service import BaseRAGPipeline


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:")
    RAGBase.metadata.create_all(engine)
    ProjectBase.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _make_pipeline():
    # Keyword-only mode tests strict SQLite scoping without loading neural embedder
    return BaseRAGPipeline(chunker=None, embedder=None, vector_store=None, context_builder=None)


def _seed_doc(db, doc_id, filename, session_id, text):
    doc = RAGDocument(
        id=doc_id,
        filename=filename,
        file_type="txt",
        content=text,
        session_id=session_id,
    )
    chunk = RAGDocumentChunk(
        id=f"{doc_id}-c0",
        document_id=doc_id,
        chunk_index=0,
        text=text,
    )
    db.add(doc)
    db.add(chunk)
    db.commit()


def test_case1_same_project_shares_project_document():
    db = _make_memory_db()
    pipe = _make_pipeline()
    db.add(Project(id="pA", name="Proyecto A", slug="proyecto-a"))
    db.add(ProjectChat(id="c1", session_id="sA1", project_id="pA"))
    db.add(ProjectChat(id="c2", session_id="sA2", project_id="pA"))
    _seed_doc(db, "dA", "contrato_alfa.txt", "sA1", "Contrato exclusivo proyecto alfa clausula confidencial 2026")
    db.add(ProjectDocument(project_id="pA", document_id="dA"))
    db.commit()

    hits_s2 = pipe.retrieve("clausula confidencial contrato alfa", db=db, mode="keyword", alpha=0.0, session_id="sA2")
    assert [h.document_id for h in hits_s2] == ["dA"]


def test_case2_different_projects_do_not_leak_documents():
    db = _make_memory_db()
    pipe = _make_pipeline()
    db.add(Project(id="pA", name="Proyecto A", slug="proyecto-a"))
    db.add(Project(id="pB", name="Proyecto B", slug="proyecto-b"))
    db.add(ProjectChat(id="cA", session_id="sA", project_id="pA"))
    db.add(ProjectChat(id="cB", session_id="sB", project_id="pB"))
    _seed_doc(db, "dA", "secreto_A.txt", "sA", "Informe confidencial proyecto alfa balances 2026")
    db.add(ProjectDocument(project_id="pA", document_id="dA"))
    db.commit()

    hits_a = pipe.retrieve("informe confidencial proyecto alfa", db=db, mode="keyword", alpha=0.0, session_id="sA")
    hits_b = pipe.retrieve("informe confidencial proyecto alfa", db=db, mode="keyword", alpha=0.0, session_id="sB")
    assert [h.document_id for h in hits_a] == ["dA"]
    assert hits_b == []


def test_case3_different_unlinked_sessions_are_isolated():
    db = _make_memory_db()
    pipe = _make_pipeline()
    _seed_doc(db, "dX", "nota_x.txt", "sX", "Presupuesto interno octubre compras oficina 2026")

    hits_x = pipe.retrieve("presupuesto interno octubre compras", db=db, mode="keyword", alpha=0.0, session_id="sX")
    hits_y = pipe.retrieve("presupuesto interno octubre compras", db=db, mode="keyword", alpha=0.0, session_id="sY")
    assert [h.document_id for h in hits_x] == ["dX"]
    assert hits_y == []


def test_case5_sessionless_retrieval_returns_empty():
    db = _make_memory_db()
    pipe = _make_pipeline()
    _seed_doc(db, "dZ", "doc.txt", "sZ", "Texto prueba cualquier consulta relevante")

    assert pipe.retrieve("texto prueba consulta relevante", db=db, mode="keyword", alpha=0.0, session_id=None) == []
