import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main


@pytest.fixture
def client():
    return TestClient(main.app)


def test_health_nao_depende_do_banco(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_health_ready_com_banco_disponivel(client, monkeypatch):
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(create_engine("sqlite://")))
    assert client.get("/health/ready").status_code == 200


def test_health_ready_sem_banco_responde_503_sem_detalhes(client, monkeypatch):
    engine = create_engine("sqlite:///pasta/inexistente/segredo.db")
    monkeypatch.setattr(main, "SessionLocal", sessionmaker(engine))

    resposta = client.get("/health/ready")

    assert resposta.status_code == 503
    assert "segredo" not in resposta.text


@pytest.mark.asyncio
async def test_erro_da_sincronizacao_nao_expoe_detalhes_internos(monkeypatch):
    async def falhar(_sessao):
        raise RuntimeError("postgresql://usuario:senha@host-interno/db")

    monkeypatch.setattr(main, "atualizar_cmed_do_site", falhar)
    await main._sincronizar_cmed_em_background()

    assert "host-interno" not in str(main.cmed_sync_status)
    assert main.cmed_sync_status["ultimo_erro"]
