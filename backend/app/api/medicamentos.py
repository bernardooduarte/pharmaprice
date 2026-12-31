from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Annotated, Optional
from difflib import SequenceMatcher

import logging
from time import perf_counter

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from app.cmed.aliquotas import (
    CONSULTADO_EM,
    REGRAS_ICMS,
    ResultadoPmc,
    StatusPmc,
    resolver_pmc,
)
from app.core.seguranca import exigir_admin
from app.db.models import HistoricoPreco, Medicamento
from app.db.session import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/medicamentos", tags=["medicamentos"])

def _validar_uf(uf: str) -> str:
    uf = uf.upper()
    if uf not in REGRAS_ICMS:
        raise ValueError("UF invalida")
    return uf


Uf = Annotated[
    str,
    AfterValidator(_validar_uf),
    Query(min_length=2, max_length=2, description="Sigla da UF, por exemplo MG"),
]


class RegraPmcResponse(BaseModel):
    """Como o PMC foi escolhido: sem status "confirmado", nao ha teto a exibir."""

    status: StatusPmc
    aliquota_icms: Optional[float] = None
    base_legal: str
    fonte_url: str
    consultado_em: date = CONSULTADO_EM
    mensagem: Optional[str] = None


class MedicamentoResumoResponse(BaseModel):
    id: int
    produto: str
    substancia: str
    apresentacao: str
    laboratorio: Optional[str] = None
    tipo_produto: Optional[str] = None
    classe_terapeutica: Optional[str] = None
    pmc: Optional[float] = None
    campo_pmc_usado: Optional[str] = None
    regra_pmc: RegraPmcResponse
    uf: str
    data_publicacao_cmed: Optional[str] = None


class MedicamentoDetalheResponse(BaseModel):
    id: int
    produto: str
    substancia: str
    apresentacao: str
    laboratorio: Optional[str] = None
    cnpj: Optional[str] = None
    codigo_ggrem: str
    registro: Optional[str] = None
    ean1: Optional[str] = None
    classe_terapeutica: Optional[str] = None
    tipo_produto: Optional[str] = None
    regime_preco: Optional[str] = None
    tarja: Optional[str] = None
    pf_sem_impostos: Optional[float] = None
    pf_0: Optional[float] = None
    pmc_sem_impostos: Optional[float] = None
    pmc_0: Optional[float] = None
    pmc_12: Optional[float] = None
    pmc_17: Optional[float] = None
    pmc_17_5: Optional[float] = None
    pmc_18: Optional[float] = None
    pmc_19: Optional[float] = None
    pmc_19_5: Optional[float] = None
    pmc_20: Optional[float] = None
    pmc_20_5: Optional[float] = None
    pmc_21: Optional[float] = None
    pmc_22: Optional[float] = None
    pmc_22_5: Optional[float] = None
    pmc_23: Optional[float] = None
    fonte_url: Optional[str] = None
    data_publicacao_cmed: Optional[str] = None
    historico_precos_count: int


class HistoricoPrecoCreateRequest(BaseModel):
    preco: Decimal = Field(..., gt=0)
    pmc: Optional[Decimal] = Field(default=None, gt=0)
    uf: Annotated[str, AfterValidator(_validar_uf)]
    fonte: str = Field(..., min_length=2, max_length=255)
    tipo_fonte: str = Field(..., min_length=2, max_length=100)
    data_coleta: Optional[datetime] = None
    observacao: Optional[str] = None
    demonstrativo: bool = Field(
        default=True,
        description="Envie false somente para preco realmente coletado",
    )


class HistoricoPrecoResponse(BaseModel):
    id: int
    medicamento_id: int
    preco: float
    pmc: Optional[float] = None
    uf: str
    fonte: str
    tipo_fonte: str
    data_coleta: datetime
    observacao: Optional[str] = None
    demonstrativo: bool
    created_at: datetime


class ComparacaoPrecoItemResponse(BaseModel):
    preco: float
    fonte: str
    tipo_fonte: str
    data_coleta: datetime
    demonstrativo: bool
    acima_pmc: Optional[bool] = None
    diferenca_valor: Optional[float] = None
    diferenca_percentual: Optional[float] = None


class ComparacaoPrecosResponse(BaseModel):
    medicamento_id: int
    produto: str
    substancia: str
    apresentacao: str
    uf: str
    pmc: Optional[float] = None
    regra_pmc: RegraPmcResponse
    precos_encontrados: list[ComparacaoPrecoItemResponse]


def _to_float(value: Optional[Decimal]) -> Optional[float]:
    return float(value) if value is not None else None


def _regra_response(resultado: ResultadoPmc) -> RegraPmcResponse:
    return RegraPmcResponse(
        status=resultado.status,
        aliquota_icms=_to_float(resultado.aliquota),
        base_legal=resultado.base_legal,
        fonte_url=resultado.fonte_url,
        mensagem=resultado.mensagem,
    )


def _resumo(medicamento: Medicamento, uf: str) -> MedicamentoResumoResponse:
    resultado = resolver_pmc(medicamento, uf)
    return MedicamentoResumoResponse(
        id=medicamento.id,
        produto=medicamento.produto,
        substancia=medicamento.substancia,
        apresentacao=medicamento.apresentacao,
        laboratorio=medicamento.laboratorio,
        tipo_produto=medicamento.tipo_produto,
        classe_terapeutica=medicamento.classe_terapeutica,
        pmc=_to_float(resultado.valor),
        campo_pmc_usado=resultado.campo,
        regra_pmc=_regra_response(resultado),
        uf=uf,
        data_publicacao_cmed=medicamento.data_publicacao_cmed,
    )


def _buscar_medicamento_ou_404(db: Session, medicamento_id: int) -> Medicamento:
    medicamento = db.get(Medicamento, medicamento_id)
    if medicamento is None:
        raise HTTPException(status_code=404, detail="Medicamento nao encontrado")
    return medicamento


def _serializar_historico(historico: HistoricoPreco) -> HistoricoPrecoResponse:
    return HistoricoPrecoResponse(
        id=historico.id,
        medicamento_id=historico.medicamento_id,
        preco=float(historico.preco),
        pmc=_to_float(historico.pmc),
        uf=historico.uf,
        fonte=historico.fonte,
        tipo_fonte=historico.tipo_fonte,
        data_coleta=historico.data_coleta,
        observacao=historico.observacao,
        demonstrativo=historico.demonstrativo,
        created_at=historico.created_at,
    )


@router.get("/", response_model=list[MedicamentoResumoResponse])
def buscar_medicamentos(
    q: str = Query(..., min_length=2, description="Nome comercial ou principio ativo"),
    uf: Uf = "MG",
    limit: int = Query(20, le=100),
    db: Session = Depends(get_db),
):
    inicio = perf_counter()

    if db.get_bind().dialect.name == "sqlite":
        candidatos = db.query(Medicamento).all()

        def pontuacao(medicamento: Medicamento) -> float:
            produto = medicamento.produto or ""
            substancia = medicamento.substancia or ""
            return max(
                SequenceMatcher(None, produto.lower(), q.lower()).ratio(),
                SequenceMatcher(None, substancia.lower(), q.lower()).ratio(),
            )

        resultados = [
            medicamento
            for medicamento in candidatos
            if q.lower() in (medicamento.produto or "").lower()
            or q.lower() in (medicamento.substancia or "").lower()
            or pontuacao(medicamento) > 0.2
        ]
        resultados.sort(key=pontuacao, reverse=True)
        resultados = resultados[:limit]
    else:
        db.execute(text("SET LOCAL pg_trgm.similarity_threshold = 0.2"))
        resultados = (
            db.query(Medicamento)
            .filter(
                or_(
                    Medicamento.substancia.op("%")(q),
                    Medicamento.produto.op("%")(q),
                    Medicamento.substancia.ilike(f"%{q}%"),
                    Medicamento.produto.ilike(f"%{q}%"),
                )
            )
            .order_by(
                func.greatest(
                    func.similarity(Medicamento.produto, q),
                    func.similarity(Medicamento.substancia, q),
                ).desc()
            )
            .limit(limit)
            .all()
        )

    logger.info(
        "busca q=%r uf=%s resultados=%d db_ms=%.1f",
        q, uf, len(resultados), (perf_counter() - inicio) * 1000,
    )

    return [_resumo(m, uf) for m in resultados]


@router.get("/{medicamento_id}", response_model=MedicamentoDetalheResponse)
def detalhar_medicamento(
    medicamento_id: int,
    db: Session = Depends(get_db),
):
    medicamento = _buscar_medicamento_ou_404(db, medicamento_id)

    return MedicamentoDetalheResponse(
        id=medicamento.id,
        produto=medicamento.produto,
        substancia=medicamento.substancia,
        apresentacao=medicamento.apresentacao,
        laboratorio=medicamento.laboratorio,
        cnpj=medicamento.cnpj,
        codigo_ggrem=medicamento.codigo_ggrem,
        registro=medicamento.registro,
        ean1=medicamento.ean1,
        classe_terapeutica=medicamento.classe_terapeutica,
        tipo_produto=medicamento.tipo_produto,
        regime_preco=medicamento.regime_preco,
        tarja=medicamento.tarja,
        pf_sem_impostos=_to_float(medicamento.pf_sem_impostos),
        pf_0=_to_float(medicamento.pf_0),
        pmc_sem_impostos=_to_float(medicamento.pmc_sem_impostos),
        pmc_0=_to_float(medicamento.pmc_0),
        pmc_12=_to_float(medicamento.pmc_12),
        pmc_17=_to_float(medicamento.pmc_17),
        pmc_17_5=_to_float(medicamento.pmc_17_5),
        pmc_18=_to_float(medicamento.pmc_18),
        pmc_19=_to_float(medicamento.pmc_19),
        pmc_19_5=_to_float(medicamento.pmc_19_5),
        pmc_20=_to_float(medicamento.pmc_20),
        pmc_20_5=_to_float(medicamento.pmc_20_5),
        pmc_21=_to_float(medicamento.pmc_21),
        pmc_22=_to_float(medicamento.pmc_22),
        pmc_22_5=_to_float(medicamento.pmc_22_5),
        pmc_23=_to_float(medicamento.pmc_23),
        fonte_url=medicamento.fonte_url,
        data_publicacao_cmed=medicamento.data_publicacao_cmed,
        historico_precos_count=len(medicamento.historico_precos),
    )


@router.get("/{medicamento_id}/equivalentes", response_model=list[MedicamentoResumoResponse])
def listar_equivalentes(
    medicamento_id: int,
    uf: Uf = "MG",
    limit: int = Query(6, le=12),
    db: Session = Depends(get_db),
):
    """
    Retorna medicamentos com a mesma substancia e UF, excluindo o proprio medicamento.
    Usado para exibir equivalentes na tela de detalhes.
    """
    medicamento = _buscar_medicamento_ou_404(db, medicamento_id)

    equivalentes = (
        db.query(Medicamento)
        .filter(
            Medicamento.substancia == medicamento.substancia,
            Medicamento.id != medicamento_id,
        )
        .order_by(Medicamento.tipo_produto.asc(), Medicamento.produto.asc())
        .limit(limit)
        .all()
    )

    return [_resumo(m, uf) for m in equivalentes]


@router.get(
    "/{medicamento_id}/historico-precos",
    response_model=list[HistoricoPrecoResponse],
)
def listar_historico_precos(
    medicamento_id: int,
    uf: Uf | None = None,
    db: Session = Depends(get_db),
):
    _buscar_medicamento_ou_404(db, medicamento_id)

    query = (
        db.query(HistoricoPreco)
        .filter(HistoricoPreco.medicamento_id == medicamento_id)
        .order_by(HistoricoPreco.data_coleta.desc(), HistoricoPreco.id.desc())
    )

    if uf:
        query = query.filter(HistoricoPreco.uf == uf)

    return [_serializar_historico(item) for item in query.all()]


@router.post(
    "/{medicamento_id}/historico-precos",
    response_model=HistoricoPrecoResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(exigir_admin)],
)
def criar_historico_preco(
    medicamento_id: int,
    payload: HistoricoPrecoCreateRequest,
    db: Session = Depends(get_db),
):
    medicamento = _buscar_medicamento_ou_404(db, medicamento_id)
    uf = payload.uf
    pmc = payload.pmc if payload.pmc is not None else resolver_pmc(medicamento, uf).valor

    historico = HistoricoPreco(
        medicamento_id=medicamento.id,
        preco=payload.preco,
        pmc=pmc,
        uf=uf,
        fonte=payload.fonte,
        tipo_fonte=payload.tipo_fonte,
        data_coleta=payload.data_coleta or datetime.now(UTC).replace(tzinfo=None),
        observacao=payload.observacao,
        demonstrativo=payload.demonstrativo,
    )
    db.add(historico)
    db.commit()
    db.refresh(historico)

    return _serializar_historico(historico)


@router.get(
    "/{medicamento_id}/comparacao-precos",
    response_model=ComparacaoPrecosResponse,
)
def comparar_precos(
    medicamento_id: int,
    uf: Uf = "MG",
    db: Session = Depends(get_db),
):
    medicamento = _buscar_medicamento_ou_404(db, medicamento_id)
    resultado = resolver_pmc(medicamento, uf)
    pmc_referencia = resultado.valor

    historicos = (
        db.query(HistoricoPreco)
        .filter(
            HistoricoPreco.medicamento_id == medicamento_id,
            HistoricoPreco.uf == uf,
        )
        .order_by(HistoricoPreco.data_coleta.desc(), HistoricoPreco.id.desc())
        .all()
    )

    precos_encontrados = []
    for historico in historicos:
        pmc_item = historico.pmc if historico.pmc is not None else pmc_referencia
        acima_pmc = None
        diferenca_valor = None
        diferenca_percentual = None

        if pmc_item is not None:
            acima_pmc = historico.preco > pmc_item
            diferenca = historico.preco - pmc_item
            diferenca_valor = float(diferenca)
            if pmc_item != 0:
                diferenca_percentual = float((diferenca / pmc_item) * 100)

        precos_encontrados.append(
            ComparacaoPrecoItemResponse(
                preco=float(historico.preco),
                fonte=historico.fonte,
                tipo_fonte=historico.tipo_fonte,
                data_coleta=historico.data_coleta,
                demonstrativo=historico.demonstrativo,
                acima_pmc=acima_pmc,
                diferenca_valor=diferenca_valor,
                diferenca_percentual=diferenca_percentual,
            )
        )

    return ComparacaoPrecosResponse(
        medicamento_id=medicamento.id,
        produto=medicamento.produto,
        substancia=medicamento.substancia,
        apresentacao=medicamento.apresentacao,
        uf=uf,
        pmc=_to_float(pmc_referencia),
        regra_pmc=_regra_response(resultado),
        precos_encontrados=precos_encontrados,
    )
