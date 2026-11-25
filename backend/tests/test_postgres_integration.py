"""
Testes de integração contra PostgreSQL (com a extensão pg_trgm).

Só rodam quando a variável TEST_DATABASE_URL aponta para um banco PostgreSQL
descartável, pois o teste apaga o schema public e recria as tabelas pelas
migrações Alembic. Exemplo, com o banco do docker-compose:

    TEST_DATABASE_URL=postgresql+psycopg://pharmaprice:pharmaprice@127.0.0.1:5434/pharmaprice_test \
        pytest tests/test_postgres_integration.py

O objetivo é exercitar o mesmo caminho de busca usado em produção (similaridade
por trigramas) e o upsert do pipeline, que a suíte com SQLite não consegue cobrir.
"""
import os
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.cmed import pipeline
from app.cmed.pipeline import ErroLayoutPlanilha, atualizar_cmed_do_site, salvar_no_banco
from app.db.models import Base, Medicamento
from app.db.session import get_db
from app.main import app
from tests.test_cmed_pipeline import criar_xlsx_minimo, linha_medicamento_valida

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="defina TEST_DATABASE_URL para rodar os testes de integração com PostgreSQL",
)

BACKEND_DIR = Path(__file__).resolve().parent.parent

CATALOGO = [
    ("DIPIRONA MONOIDRATADA", "NOVALGINA", "Referência", "15.00"),
    ("DIPIRONA MONOIDRATADA", "DIPIRONA SÓDICA", "Genérico", "14.20"),
    ("DIPIRONA MONOIDRATADA", "DORFLEX", "Similar", "16.10"),
    ("AMOXICILINA", "AMOXICILINA 500MG", "Genérico", "26.00"),
    ("AMOXICILINA", "AMOXIL", "Referência", "39.90"),
    ("LOSARTANA POTÁSSICA", "LOSARTANA POTÁSSICA", "Genérico", "11.40"),
    ("LOSARTANA POTÁSSICA", "CozAAR", "Referência", "48.70"),
    ("OMEPRAZOL", "OMEPRAZOL 20MG", "Genérico", "9.80"),
    ("PARACETAMOL", "TYLENOL", "Referência", "21.30"),
    ("PARACETAMOL", "PARACETAMOL 750MG", "Genérico", "8.90"),
]

CONSULTAS = [
    "dipirona",
    "novalgina",
    "amoxicilina",
    "amox",
    "losartana",
    "omeprazol",
    "paracetamol",
    "tylenol",
]

CONSULTAS_COM_ERRO_DE_DIGITACAO = {
    "dipirna": "DIPIRONA MONOIDRATADA",
    "amoxicilna": "AMOXICILINA",
    "lozartana": "LOSARTANA POTÁSSICA",
    "paracetmol": "PARACETAMOL",
}


def _medicamentos() -> list[Medicamento]:
    itens = []
    for i, (substancia, produto, tipo, pmc18) in enumerate(CATALOGO, start=1):
        itens.append(
            Medicamento(
                substancia=substancia,
                produto=produto,
                apresentacao="500 MG COM 10 COMPRIMIDOS",
                laboratorio="LAB TESTE",
                cnpj="00.000.000/0001-00",
                codigo_ggrem=f"{i:015d}",
                classe_terapeutica="TESTE",
                tipo_produto=tipo,
                regime_preco="Regulado",
                pmc_18=Decimal(pmc18),
                data_publicacao_cmed="10/06/2026 13h30min",
            )
        )
    return itens


@pytest.fixture(scope="module")
def engine_pg():
    engine = create_engine(TEST_DATABASE_URL, pool_pre_ping=True)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    ambiente = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL}
    resultado = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env=ambiente,
        capture_output=True,
        text=True,
    )
    assert resultado.returncode == 0, resultado.stderr
    yield engine
    engine.dispose()


@pytest.fixture()
def sessao_pg(engine_pg):
    with engine_pg.begin() as conn:
        conn.execute(text("TRUNCATE historico_precos, medicamentos RESTART IDENTITY CASCADE"))
    fabrica = sessionmaker(bind=engine_pg, expire_on_commit=False)
    sessao = fabrica()
    yield sessao
    sessao.close()


def _fabrica_sqlite():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(bind=engine)
    fabrica = sessionmaker(bind=engine, expire_on_commit=False)
    with fabrica() as sessao:
        sessao.add_all(_medicamentos())
        sessao.commit()
    return fabrica


def _fabrica_pg(engine_pg, sessao_pg):
    sessao_pg.add_all(_medicamentos())
    sessao_pg.commit()
    return sessionmaker(bind=engine_pg, expire_on_commit=False)


def _buscar(fabrica_sessoes, consulta: str, **params) -> list[dict]:
    """Faz a busca usando o banco da fábrica informada (cada chamada troca o override)."""

    def override_get_db():
        sessao = fabrica_sessoes()
        try:
            yield sessao
        finally:
            sessao.close()

    app.dependency_overrides[get_db] = override_get_db
    resposta = TestClient(app).get(
        "/medicamentos/", params={"q": consulta, "uf": "MG", "limit": 50, **params}
    )
    assert resposta.status_code == 200
    return resposta.json()


def _produtos(fabrica_sessoes, consulta: str) -> list[str]:
    return [item["produto"] for item in _buscar(fabrica_sessoes, consulta)]


def teardown_module():
    app.dependency_overrides.clear()


def test_migracoes_criam_extensao_e_indices_trigram(engine_pg):
    with engine_pg.connect() as conn:
        extensao = conn.execute(
            text("SELECT count(*) FROM pg_extension WHERE extname = 'pg_trgm'")
        ).scalar()
        indices = {
            linha[0]
            for linha in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'medicamentos'")
            )
        }

    assert extensao == 1
    assert "ix_medicamentos_produto_trgm" in indices
    assert "ix_medicamentos_substancia_trgm" in indices


@pytest.mark.parametrize("consulta", CONSULTAS)
def test_busca_postgres_encontra_consultas_exatas_e_parciais(engine_pg, sessao_pg, consulta):
    fabrica = _fabrica_pg(engine_pg, sessao_pg)

    assert _produtos(fabrica, consulta), f"nenhum resultado para {consulta!r}"


@pytest.mark.parametrize("consulta,substancia", CONSULTAS_COM_ERRO_DE_DIGITACAO.items())
def test_busca_postgres_tolera_erro_de_digitacao(engine_pg, sessao_pg, consulta, substancia):
    fabrica = _fabrica_pg(engine_pg, sessao_pg)

    substancias = {item["substancia"] for item in _buscar(fabrica, consulta)}

    assert substancia in substancias


def test_busca_postgres_nao_devolve_ruido_para_consulta_sem_relacao(engine_pg, sessao_pg):
    assert _produtos(_fabrica_pg(engine_pg, sessao_pg), "xyz") == []


@pytest.mark.parametrize("consulta", CONSULTAS + list(CONSULTAS_COM_ERRO_DE_DIGITACAO))
def test_busca_sqlite_e_postgres_concordam_no_primeiro_resultado(
    engine_pg, sessao_pg, consulta
):
    """
    O caminho de teste (difflib, SQLite) e o de produção (pg_trgm, PostgreSQL)
    devem apontar o mesmo medicamento como melhor resultado. O SQLite devolve
    mais itens que o PostgreSQL (limiar mais permissivo), então a equivalência
    exigida aqui é de primeiro resultado e de inclusão, não de conjunto idêntico.
    """
    em_sqlite = _produtos(_fabrica_sqlite(), consulta)
    em_postgres = _produtos(_fabrica_pg(engine_pg, sessao_pg), consulta)

    assert em_postgres
    assert em_sqlite[0] == em_postgres[0]
    assert set(em_postgres) <= set(em_sqlite)


def test_comparacao_com_pmc_por_uf_no_postgres(engine_pg, sessao_pg):
    fabrica = _fabrica_pg(engine_pg, sessao_pg)
    medicamento_id = sessao_pg.query(Medicamento).filter_by(produto="NOVALGINA").one().id
    _buscar(fabrica, "novalgina")  # fixa o override do banco PostgreSQL
    cliente = TestClient(app)

    resposta = cliente.post(
        f"/medicamentos/{medicamento_id}/historico-precos",
        json={
            "preco": 18.0,
            "uf": "MG",
            "fonte": "Farmácia de teste",
            "tipo_fonte": "farmacia",
            "data_coleta": datetime.now(UTC).replace(tzinfo=None).isoformat(),
        },
    )
    assert resposta.status_code in (200, 201)

    comparacao = cliente.get(f"/medicamentos/{medicamento_id}/comparacao-precos?uf=MG").json()

    assert comparacao["uf"] == "MG"
    assert comparacao["precos_encontrados"][0]["acima_pmc"] is True
    assert comparacao["precos_encontrados"][0]["diferenca_valor"] == pytest.approx(3.0)


def test_salvar_no_banco_faz_upsert_sem_duplicar(sessao_pg):
    registro = {
        "codigo_ggrem": "000000000000099",
        "substancia": "DIPIRONA MONOIDRATADA",
        "produto": "NOVALGINA",
        "apresentacao": "500 MG COM 10",
        "pmc_18": Decimal("15.00"),
    }

    primeira = salvar_no_banco(sessao_pg, [registro], "10/06/2026", "http://teste")
    segunda = salvar_no_banco(
        sessao_pg, [{**registro, "pmc_18": Decimal("16.00")}], "11/07/2026", "http://teste"
    )

    assert primeira["processados"] == 1 and primeira["erros"] == 0
    assert segunda["processados"] == 1 and segunda["erros"] == 0
    linhas = sessao_pg.query(Medicamento).filter_by(codigo_ggrem="000000000000099").all()
    assert len(linhas) == 1
    assert linhas[0].pmc_18 == Decimal("16.00")
    assert linhas[0].data_publicacao_cmed == "11/07/2026"


def test_salvar_no_banco_conta_registros_sem_campos_obrigatorios_como_erro(sessao_pg):
    validos = {
        "codigo_ggrem": "000000000000100",
        "substancia": "AMOXICILINA",
        "produto": "AMOXIL",
        "apresentacao": "500 MG",
    }
    sem_produto = {**validos, "codigo_ggrem": "000000000000101", "produto": None}

    stats = salvar_no_banco(sessao_pg, [validos, sem_produto], "10/06/2026", "http://teste")

    assert stats["processados"] == 1
    assert stats["erros"] == 1
    assert sessao_pg.query(Medicamento).count() == 1


def test_salvar_no_banco_com_lote_invalido_faz_rollback_e_segue(sessao_pg):
    bom = {
        "codigo_ggrem": "000000000000102",
        "substancia": "OMEPRAZOL",
        "produto": "OMEPRAZOL 20MG",
        "apresentacao": "20 MG",
    }
    estoura_coluna = {**bom, "codigo_ggrem": "x" * 500}  # excede o tamanho da coluna

    stats = salvar_no_banco(sessao_pg, [estoura_coluna], "10/06/2026", "http://teste")
    depois = salvar_no_banco(sessao_pg, [bom], "10/06/2026", "http://teste")

    assert stats["processados"] == 0 and stats["erros"] == 1
    assert depois["processados"] == 1
    assert sessao_pg.query(Medicamento).count() == 1


def _transporte_cmed(conteudo_xlsx: bytes, pagina_ok: bool = True) -> httpx.MockTransport:
    def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/precos"):
            if not pagina_ok:
                return httpx.Response(500)
            html = '<a href="/anvisa/lista_pmc_2026.xlsx/@@download/file">PMC</a>'
            return httpx.Response(200, text=html, request=request)
        return httpx.Response(200, content=conteudo_xlsx, request=request)

    return httpx.MockTransport(responder)


def _com_transporte(monkeypatch, transporte):
    original = httpx.AsyncClient

    def fabrica(*args, **kwargs):
        return original(transport=transporte)

    monkeypatch.setattr(pipeline.httpx, "AsyncClient", fabrica)


@pytest.mark.asyncio
async def test_atualizar_cmed_do_site_baixa_parseia_e_grava(sessao_pg, monkeypatch):
    conteudo = criar_xlsx_minimo(
        [linha_medicamento_valida(codigo_ggrem="000000000000200", pmc_18="20,00")]
    )
    _com_transporte(monkeypatch, _transporte_cmed(conteudo))

    stats = await atualizar_cmed_do_site(sessao_pg)

    assert stats["processados"] == 1
    assert sessao_pg.query(Medicamento).filter_by(codigo_ggrem="000000000000200").count() == 1


@pytest.mark.asyncio
async def test_atualizar_cmed_do_site_com_layout_alterado_nao_grava_nada(sessao_pg, monkeypatch):
    import openpyxl
    from io import BytesIO

    wb = openpyxl.Workbook()
    wb.active.cell(row=1, column=1, value="sem a linha de cabeçalho esperada")
    buf = BytesIO()
    wb.save(buf)
    _com_transporte(monkeypatch, _transporte_cmed(buf.getvalue()))

    with pytest.raises(ErroLayoutPlanilha):
        await atualizar_cmed_do_site(sessao_pg)

    assert sessao_pg.query(Medicamento).count() == 0


@pytest.mark.asyncio
async def test_atualizar_cmed_do_site_com_pagina_fora_do_ar_propaga_erro_http(
    sessao_pg, monkeypatch
):
    _com_transporte(monkeypatch, _transporte_cmed(b"", pagina_ok=False))

    with pytest.raises(httpx.HTTPStatusError):
        await atualizar_cmed_do_site(sessao_pg)

    assert sessao_pg.query(Medicamento).count() == 0
