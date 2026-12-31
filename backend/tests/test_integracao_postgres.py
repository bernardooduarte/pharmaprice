"""
Integracao com PostgreSQL real: migracoes, UPSERT, busca com pg_trgm e seed.

Rode com TEST_DATABASE_URL apontando para um banco DESCARTAVEL: o schema public e recriado.
"""
import os
from decimal import Decimal

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.cmed.pipeline import _lista_ja_importada, salvar_no_banco
from app.db.models import Base, HistoricoPreco, Medicamento
from app.db.session import get_db
from app.main import app
from app.scripts.seed_historico_precos import popular

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL nao definida")

RAIZ = os.path.dirname(os.path.dirname(__file__))


def alembic_config() -> Config:
    config = Config(os.path.join(RAIZ, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(RAIZ, "alembic"))
    return config


@pytest.fixture(scope="module")
def engine():
    if not (make_url(URL).database or "").endswith("_test"):
        pytest.fail("O banco de TEST_DATABASE_URL precisa terminar em _test")
    engine = create_engine(URL, connect_args={"connect_timeout": 10})
    with engine.begin() as conexao:
        conexao.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    command.upgrade(alembic_config(), "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with Session(engine) as sessao:
        sessao.execute(text("TRUNCATE medicamentos, historico_precos RESTART IDENTITY CASCADE"))
        sessao.commit()
        yield sessao


@pytest.fixture
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def registro(codigo: str, produto: str, substancia: str, **extra) -> dict:
    return {
        "codigo_ggrem": codigo, "produto": produto, "substancia": substancia,
        "apresentacao": "500 MG COM CT BL X 10", "tipo_produto": "Similar",
        "restricao_hospitalar": False, "icms_0": False,
        "pmc_18": Decimal("20.00"), "pmc_19_5": Decimal("20.40"), "pmc_23": Decimal("21.00"),
        **extra,
    }


def importar(db, *registros, url="https://exemplo.gov.br/lista.xlsx"):
    return salvar_no_banco(db, list(registros), "24/12/2026", url)


def test_migracoes_geram_o_schema_dos_modelos(engine):
    inspetor = inspect(engine)
    for tabela in Base.metadata.sorted_tables:
        no_banco = {c["name"] for c in inspetor.get_columns(tabela.name)}
        assert no_banco == {c.name for c in tabela.columns}, tabela.name


def test_upsert_atualiza_sem_duplicar(db):
    importar(db, registro("1", "NOVALGINA", "DIPIRONA"))
    stats = importar(db, registro("1", "NOVALGINA", "DIPIRONA", pmc_18=Decimal("25.00")))

    assert stats["processados"] == 1 and stats["erros"] == 0
    assert [m.pmc_18 for m in db.query(Medicamento)] == [Decimal("25.00")]


def test_importacao_conta_registro_incompleto_como_erro(db):
    stats = importar(db, registro("1", "NOVALGINA", "DIPIRONA"), registro("2", None, "X"))
    assert (stats["processados"], stats["erros"]) == (1, 1)


def test_lista_ja_importada_evita_novo_download(db):
    importar(db, registro("1", "NOVALGINA", "DIPIRONA"), url="lista-a")
    assert _lista_ja_importada(db, "lista-a")
    assert not _lista_ja_importada(db, "lista-b")


def test_busca_aproximada_tolera_erro_de_digitacao(db, client):
    importar(
        db,
        registro("1", "NOVALGINA", "DIPIRONA MONOIDRATADA"),
        registro("2", "AMOXIL", "AMOXICILINA"),
    )
    resposta = client.get("/medicamentos/?q=novalgna&uf=MG")

    assert resposta.status_code == 200
    assert [m["produto"] for m in resposta.json()] == ["NOVALGINA"]
    assert resposta.json()[0]["pmc"] == 20.0


def test_seed_e_idempotente_e_preserva_preco_real(db):
    importar(db, registro("1", "NOVALGINA", "DIPIRONA"), registro("2", "AMOXIL", "AMOXICILINA"))
    assert popular(db) == 6
    assert popular(db) == 0

    medicamento = db.query(Medicamento).filter_by(codigo_ggrem="2").one()
    db.add(HistoricoPreco(medicamento_id=medicamento.id, preco=10, uf="BA", fonte="Real",
                          tipo_fonte="farmacia", demonstrativo=False))
    db.commit()

    assert popular(db, recriar=True) == 6
    assert db.query(HistoricoPreco).count() == 7
    assert db.query(HistoricoPreco).filter_by(demonstrativo=False).count() == 1
    ficticios = db.query(HistoricoPreco).filter_by(demonstrativo=True).all()
    assert all("Ficticia" in h.fonte and "ficticio" in h.observacao for h in ficticios)


def test_migracao_descarta_pmc_calculado_com_o_mapa_antigo(engine, db):
    config = alembic_config()
    command.downgrade(config, "d5e6f7a8b901")
    try:
        with engine.begin() as conexao:
            conexao.execute(text(
                "INSERT INTO medicamentos (id, substancia, produto, apresentacao, codigo_ggrem, data_coleta)"
                " VALUES (1, 'X', 'X', 'X', '1', now());"
                "INSERT INTO historico_precos (medicamento_id, preco, pmc, uf, fonte, tipo_fonte, data_coleta, created_at)"
                " VALUES (1, 10, 9, 'SP', 'F', 'farmacia', now(), now())"
            ))
    finally:
        command.upgrade(config, "head")
    antigo = db.query(HistoricoPreco).one()
    assert antigo.pmc is None and antigo.demonstrativo is True
