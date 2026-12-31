import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from time import perf_counter

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.medicamentos import router as medicamentos_router
from app.cmed.pipeline import atualizar_cmed_do_site
from app.core.config import settings
from app.db.models import Medicamento
from app.db.session import SessionLocal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # A referencia evita que o coletor de lixo descarte a tarefa em andamento.
    tarefa = asyncio.create_task(_sincronizar_cmed_em_background()) if settings.cmed_auto_sync else None
    yield
    if tarefa:
        tarefa.cancel()


app = FastAPI(
    title="PharmaPrice API",
    description="Comparacao de precos de medicamentos com dados CMED/ANVISA",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_methods=["GET"],
)

app.include_router(medicamentos_router)


@app.middleware("http")
async def medir_tempo_requisicao(request: Request, call_next):
    inicio = perf_counter()
    response = await call_next(request)
    duracao_ms = (perf_counter() - inicio) * 1000
    response.headers["Server-Timing"] = f"app;dur={duracao_ms:.1f}"
    if request.url.path != "/health":
        logger.info(
            "%s %s -> %d em %.1f ms",
            request.method, request.url.path, response.status_code, duracao_ms,
        )
    return response


cmed_sync_status = {
    "em_andamento": False,
    "ultima_execucao_utc": None,
    "ultimo_resultado": None,
    "ultimo_erro": None,
}


async def _sincronizar_cmed_em_background() -> None:
    cmed_sync_status["em_andamento"] = True
    session = SessionLocal()
    try:
        stats = await atualizar_cmed_do_site(session)
        cmed_sync_status["ultimo_resultado"] = stats
        cmed_sync_status["ultimo_erro"] = None
        logger.info(f"Sincronizacao CMED concluida: {stats}")
    except Exception as exc:
        # A causa vai so para o log: /cmed/status e publico.
        cmed_sync_status["ultimo_erro"] = "Falha na sincronizacao. Consulte os logs do servidor."
        logger.error("Falha ao sincronizar dados da CMED", exc_info=exc)
    finally:
        session.close()
        cmed_sync_status["em_andamento"] = False
        cmed_sync_status["ultima_execucao_utc"] = datetime.now(UTC).isoformat()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready():
    """Confere tambem o banco; use para diagnosticar a implantacao."""
    try:
        with SessionLocal() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.error("Banco de dados indisponivel", exc_info=exc)
        return JSONResponse({"status": "indisponivel", "banco": "erro"}, status_code=503)
    return {"status": "ok", "banco": "ok"}


@app.get("/")
def root():
    return {"status": "ok", "versao": "0.1.0"}


@app.get("/cmed/status")
def cmed_status():
    session = SessionLocal()
    try:
        ultimo = (
            session.query(Medicamento)
            .order_by(Medicamento.data_coleta.desc())
            .first()
        )
    finally:
        session.close()

    return {
        "fonte": "ANVISA/CMED",
        "data_publicacao_cmed": ultimo.data_publicacao_cmed if ultimo else None,
        "ultima_coleta": ultimo.data_coleta.isoformat() if ultimo else None,
        "sincronizacao_automatica": cmed_sync_status,
    }
