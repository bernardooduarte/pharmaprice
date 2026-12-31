"""
Escolha da coluna de PMC da CMED conforme a UF e o medicamento.

A CMED publica o PMC em todas as aliquotas nominais internas de ICMS, mas nao diz
qual vale em cada estado: segundo as notas da propria lista, "cabe ao comerciante e
adquirente do produto checar a aliquota aplicavel ao estado de destino". Por isso a
tabela abaixo vem da legislacao de cada UF, sempre com a fonte oficial consultada.

Criterio (o mesmo da CMED): aliquota NOMINAL interna. Reducoes de base de calculo,
creditos presumidos e isencoes estaduais especificas nao sao modelados.

UF sem confirmacao em fonte oficial fica com ``aliquota=None``: o sistema informa que
nao ha PMC confirmado, em vez de exibir um teto possivelmente errado.
"""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Optional

CONSULTADO_EM = date(2026, 12, 31)

PORTAL_DIFAL = "https://dfe-portal.svrs.rs.gov.br/Difal/aliquotas"
LISTA_CMED = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"

# Aliquota de ICMS -> campo do modelo que guarda o PMC correspondente.
CAMPO_POR_ALIQUOTA: dict[Decimal, str] = {
    Decimal("0"): "pmc_0",
    Decimal("12"): "pmc_12",
    Decimal("17"): "pmc_17",
    Decimal("17.5"): "pmc_17_5",
    Decimal("18"): "pmc_18",
    Decimal("19"): "pmc_19",
    Decimal("19.5"): "pmc_19_5",
    Decimal("20"): "pmc_20",
    Decimal("20.5"): "pmc_20_5",
    Decimal("21"): "pmc_21",
    Decimal("22"): "pmc_22",
    Decimal("22.5"): "pmc_22_5",
    Decimal("23"): "pmc_23",
}


class StatusPmc(StrEnum):
    CONFIRMADO = "confirmado"
    ALIQUOTA_NAO_CONFIRMADA = "aliquota_nao_confirmada"
    RESTRICAO_HOSPITALAR = "restricao_hospitalar"
    NAO_PUBLICADO = "nao_publicado"


@dataclass(frozen=True)
class RegraIcms:
    aliquota: Optional[Decimal]
    base_legal: str
    fonte_url: str
    aliquota_generico: Optional[Decimal] = None
    observacao: Optional[str] = None


def _regra(aliquota: str, base_legal: str, fonte_url: str, **extra) -> RegraIcms:
    return RegraIcms(Decimal(aliquota), base_legal, fonte_url, **extra)


REGRAS_ICMS: dict[str, RegraIcms] = {
    "AC": _regra("19", "LC 55/1997, art. 18, I", PORTAL_DIFAL),
    "AL": _regra(
        "20.5",
        "Lei 5.900/1996, art. 17, I, b (red. Lei 9.776/2025)",
        "https://sapl.al.al.leg.br/norma/3699",
        observacao="O adicional do FECOEP nao se aplica a medicamentos de uso humano.",
    ),
    "AM": _regra(
        "20",
        "LC 19/1997, art. 12, I, b (red. LC 244/2023)",
        "https://sistemas.sefaz.am.gov.br/get/Normas.do?metodo=viewDoc&uuidDoc=ac5497ab-4fbd-4bc8-a51b-32405f61dc30",
    ),
    "AP": _regra(
        "18",
        "Lei 400/1997, art. 37, III, i (red. Lei 1.949/2015)",
        "http://www.al.ap.gov.br/ver_texto_consolidado.php?iddocumento=10488",
    ),
    "BA": _regra("20.5", "Regra geral informada pela SEFAZ-BA em 07/02/2024", PORTAL_DIFAL),
    "CE": _regra(
        "20",
        "Lei 18.665/2023, art. 65, I, g",
        "https://www2.al.ce.gov.br/legislativo/legislacao5/leis2023/18665.htm",
    ),
    "DF": _regra(
        "17",
        "Lei 1.254/1996, art. 18, II, i (incl. Lei 5.548/2015)",
        "https://www.sinj.df.gov.br/sinj/Norma/49208/Lei_1254_08_11_1996.html",
        observacao="Aliquota especifica de medicamentos; a regra geral do DF e 20%.",
    ),
    "ES": _regra("17", "Lei 7.000/2001, art. 20, I", PORTAL_DIFAL),
    "GO": _regra("19", "Lei 11.651/1991, art. 27, I (red. Lei 22.460/2023)", PORTAL_DIFAL),
    "MA": RegraIcms(
        None,
        "Lei 7.799/2002, art. 23",
        PORTAL_DIFAL,
        observacao="Fontes oficiais divergem (22% e 23%) e o texto vigente nao foi localizado.",
    ),
    "MG": _regra(
        "18",
        "Decreto 48.589/2023, Anexo I, Parte 1, itens 4.4 e 7.1",
        "https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/ricms2023/sumario2023.html",
        aliquota_generico=Decimal("12"),
    ),
    "MS": RegraIcms(
        None,
        "Lei 1.810/1997",
        "https://al.ms.gov.br/Noticias/146116/projeto-altera-aliquota-do-icms-reduz-multas-e-preve-isencao-de-taxas-estaduais",
        observacao="Era 17%; o PL 174/2026 eleva para 19% e a vigencia nao foi confirmada.",
    ),
    "MT": _regra("17", "Lei 7.098/1998, art. 14, I, a", PORTAL_DIFAL),
    "PA": _regra(
        "19",
        "Lei 5.530/1989, art. 12, VII (red. Lei 9.755/2022)",
        "https://bancodeleis.alepa.pa.gov.br/arquivos/lei9755_2022_29351.pdf",
        observacao="Parte dos medicamentos tem carga efetiva menor por beneficio fiscal.",
    ),
    "PB": _regra("20", "Regra geral informada pela SEFAZ-PB em 01/01/2024", PORTAL_DIFAL),
    "PE": _regra(
        "20.5",
        "Lei 15.730/2016, art. 15; tabela de produtos farmaceuticos da SEFAZ-PE",
        "https://www.sefaz.pe.gov.br/Legislacao/Tributaria/Documents/Legislacao/Tabelas/Tabela%20MVA%20Produtos%20Farmac%C3%AAuticos.pdf",
    ),
    "PI": _regra("22.5", "Lei 4.257/1989, art. 23 (red. Lei 8.558/2024)", PORTAL_DIFAL),
    "PR": _regra(
        "19.5",
        "Lei 11.580/1996, art. 14, VIII (red. Lei 21.850/2023)",
        "https://www.sefanet.pr.gov.br/dados/SEFADOCUMENTOS/107202321850.pdf",
    ),
    "RJ": RegraIcms(
        None,
        "Lei 2.657/1996, art. 14, I (red. Lei 10.253/2023); LC 210/2023 (FECP)",
        "https://portal.fazenda.rj.gov.br/icms/fecp/",
        observacao="A regra geral e 20%, mas nao foi confirmado se os 2% do FECP incidem "
        "sobre medicamentos (20% ou 22%).",
    ),
    "RN": _regra(
        "20",
        "Lei 11.999/2024",
        "https://www.al.rn.leg.br/storage/legislacao/2025/stqpzaxnkhj8e1efdy6wnsk815m85v.pdf",
    ),
    "RO": _regra(
        "19.5",
        "Lei 688/1996, art. 27, I (red. Lei 5.634/2023)",
        "https://www.sefin.ro.gov.br/portalsefin/anexos/L23-5634---Altera-e-acresce-dispositivos-a-L96_688.pdf",
    ),
    "RR": _regra("20", "Lei 59/1993, art. 32, I, d (red. Lei 1.767/2022)", PORTAL_DIFAL),
    "RS": _regra(
        "17",
        "RICMS/RS, Livro I, art. 27, X; guia de produtos farmaceuticos da Receita Estadual (jan/2026)",
        "https://atendimento.receita.rs.gov.br/upload/arquivos/202601/12090753-mini-ricms-produtos-farmaceuticos-v09012026.pdf",
        observacao="Medicamentos da cesta basica tem carga efetiva menor por reducao de base.",
    ),
    "SC": _regra(
        "17",
        "Lei 10.297/1996, art. 19, I",
        "https://leis.alesc.sc.gov.br/ato-normativo/11810/compilado",
    ),
    "SE": RegraIcms(
        None,
        "Lei 3.796/1996, art. 18",
        "https://al.se.leg.br/aprovado-projeto-que-atualiza-aliquota-geral-do-icms-em-sergipe/",
        observacao="Era 19%; o PL 246/2026 atualiza para 20,5% e a vigencia nao foi confirmada.",
    ),
    "SP": _regra(
        "18",
        "RICMS/2000, arts. 52, I, e 54, XIX",
        "https://legislacao.fazenda.sp.gov.br/Paginas/art052.aspx",
        aliquota_generico=Decimal("12"),
    ),
    "TO": _regra(
        "20",
        "Lei 1.287/2001, art. 27, II (red. Lei 4.141/2023)",
        "https://www.al.to.leg.br/arquivos/lei_4141-2023_62676.PDF",
    ),
}


@dataclass(frozen=True)
class ResultadoPmc:
    status: StatusPmc
    valor: Optional[Decimal]
    campo: Optional[str]
    aliquota: Optional[Decimal]
    base_legal: str
    fonte_url: str
    mensagem: Optional[str] = None


def _eh_generico(tipo_produto: Optional[str]) -> bool:
    return (tipo_produto or "").strip().lower() in ("genérico", "generico")


def resolver_pmc(medicamento, uf: str) -> ResultadoPmc:
    """PMC aplicavel ao medicamento na UF. Levanta KeyError se a UF nao existir."""
    regra = REGRAS_ICMS[uf.upper()]

    if medicamento.restricao_hospitalar:
        return ResultadoPmc(
            StatusPmc.RESTRICAO_HOSPITALAR, None, None, None,
            "Resolucao CMED 3/2009", LISTA_CMED,
            "Medicamento de uso hospitalar: nao pode ser vendido pelo PMC.",
        )

    if medicamento.icms_0:
        # Nota da lista CMED: item isento "somente deve ser comercializado pela
        # aliquota ICMS 0%"; as demais colunas (com asterisco) sao so referencia.
        aliquota = Decimal("0")
        base_legal, fonte_url = "Lista CMED, coluna ICMS 0%", LISTA_CMED
        mensagem = "Medicamento isento de ICMS segundo a CMED."
    elif regra.aliquota is None:
        return ResultadoPmc(
            StatusPmc.ALIQUOTA_NAO_CONFIRMADA, None, None, None,
            regra.base_legal, regra.fonte_url, regra.observacao,
        )
    else:
        aliquota = regra.aliquota
        if regra.aliquota_generico is not None and _eh_generico(medicamento.tipo_produto):
            aliquota = regra.aliquota_generico
        base_legal, fonte_url, mensagem = regra.base_legal, regra.fonte_url, regra.observacao

    campo = CAMPO_POR_ALIQUOTA[aliquota]
    valor = getattr(medicamento, campo)
    if valor is None:
        return ResultadoPmc(
            StatusPmc.NAO_PUBLICADO, None, campo, aliquota, base_legal, fonte_url,
            "A CMED nao publicou PMC para esta apresentacao.",
        )
    return ResultadoPmc(
        StatusPmc.CONFIRMADO, valor, campo, aliquota, base_legal, fonte_url, mensagem
    )
