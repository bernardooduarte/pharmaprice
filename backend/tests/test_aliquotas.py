"""Regra de PMC por UF. Os valores esperados vem das fontes citadas em app/cmed/aliquotas.py."""
from decimal import Decimal

import pytest

from app.cmed.aliquotas import (
    CAMPO_POR_ALIQUOTA,
    REGRAS_ICMS,
    StatusPmc,
    resolver_pmc,
)
from app.db.models import Medicamento

CONFIRMADAS = {
    "AC": "19", "AL": "20.5", "AM": "20", "AP": "18", "BA": "20.5", "CE": "20",
    "DF": "17", "ES": "17", "GO": "19", "MG": "18", "MT": "17", "PA": "19",
    "PB": "20", "PE": "20.5", "PI": "22.5", "PR": "19.5", "RN": "20", "RO": "19.5",
    "RR": "20", "RS": "17", "SC": "17", "SP": "18", "TO": "20",
}
NAO_CONFIRMADAS = {"MA", "MS", "RJ", "SE"}


def medicamento(**extra) -> Medicamento:
    # Cada coluna recebe um valor proprio: ler a coluna errada sempre falha o teste.
    precos = {campo: 100 + aliquota for aliquota, campo in CAMPO_POR_ALIQUOTA.items()}
    return Medicamento(**{"tipo_produto": "Similar", **precos, **extra})


def test_tabela_cobre_as_27_ufs():
    assert len(REGRAS_ICMS) == 27
    assert set(CONFIRMADAS) | NAO_CONFIRMADAS == set(REGRAS_ICMS)


@pytest.mark.parametrize("uf", sorted(REGRAS_ICMS))
def test_toda_uf_tem_base_legal_e_fonte_oficial(uf):
    regra = REGRAS_ICMS[uf]
    assert regra.base_legal
    assert any(d in regra.fonte_url for d in (".gov.br", ".leg.br")), regra.fonte_url


@pytest.mark.parametrize("uf, aliquota", sorted(CONFIRMADAS.items()))
def test_uf_confirmada_usa_a_coluna_da_sua_aliquota(uf, aliquota):
    resultado = resolver_pmc(medicamento(), uf)

    assert resultado.status is StatusPmc.CONFIRMADO
    assert resultado.aliquota == Decimal(aliquota)
    assert resultado.valor == 100 + Decimal(aliquota)


@pytest.mark.parametrize("uf", sorted(NAO_CONFIRMADAS))
def test_uf_nao_confirmada_nao_devolve_preco(uf):
    resultado = resolver_pmc(medicamento(), uf)

    assert resultado.status is StatusPmc.ALIQUOTA_NAO_CONFIRMADA
    assert resultado.valor is None
    assert resultado.mensagem


@pytest.mark.parametrize("uf", ["MG", "SP"])
def test_generico_tem_aliquota_reduzida_em_mg_e_sp(uf):
    assert resolver_pmc(medicamento(tipo_produto="Genérico"), uf).aliquota == 12


def test_generico_segue_a_regra_geral_nas_demais_ufs():
    assert resolver_pmc(medicamento(tipo_produto="Genérico"), "RS").aliquota == 17


@pytest.mark.parametrize("uf", ["MG", "RJ"])
def test_isento_de_icms_usa_pmc_zero_em_qualquer_uf(uf):
    resultado = resolver_pmc(medicamento(icms_0=True), uf)

    assert resultado.status is StatusPmc.CONFIRMADO
    assert resultado.campo == "pmc_0"


def test_restricao_hospitalar_nao_tem_pmc():
    resultado = resolver_pmc(medicamento(restricao_hospitalar=True), "MG")

    assert resultado.status is StatusPmc.RESTRICAO_HOSPITALAR
    assert resultado.valor is None


def test_preco_ausente_na_planilha_e_informado():
    assert resolver_pmc(medicamento(pmc_18=None), "MG").status is StatusPmc.NAO_PUBLICADO


def test_uf_desconhecida_nao_cai_em_valor_padrao():
    with pytest.raises(KeyError):
        resolver_pmc(medicamento(), "XX")
