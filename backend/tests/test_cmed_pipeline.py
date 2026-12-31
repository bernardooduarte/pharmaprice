"""
Testes unitários do pipeline CMED — PharmaPrice
================================================
Testa parsing, conversão de tipos e tratamento de edge cases
sem depender do banco de dados ou da URL da ANVISA.
"""
import pytest
from decimal import Decimal
from unittest.mock import MagicMock, AsyncMock
import openpyxl
from io import BytesIO


from app.cmed.pipeline import (
    parsear_xlsx,
    _parse_decimal,
    _parse_bool_flag,
    _row_to_dict,
    localizar_url_xlsx_atual,
    HEADER_ROW,
    COLUMN_MAP,
    LayoutCmedInvalido,
    _montar_mapa_colunas,
)


ALIQUOTAS = ("12", "17", "17,5", "18", "19", "19,5", "20", "20,5", "21", "22", "22,5", "23")

# Titulos copiados da lista PMC de 24/12/2026.
CABECALHO_REAL = [
    "SUBSTÂNCIA", "CNPJ", "LABORATÓRIO", "CÓDIGO GGREM", "REGISTRO", "EAN 1", "EAN 2",
    "EAN 3", "PRODUTO", "APRESENTAÇÃO", "CLASSE TERAPÊUTICA",
    "TIPO DE PRODUTO (STATUS DO PRODUTO)", "REGIME DE PREÇO",
    "PF Sem Impostos", "PF 0%",
    *(f"PF {a} %{alc}" for a in ALIQUOTAS for alc in ("", "  ALC")),
    "PMC Sem Impostos", "PMC 0 %",
    *(f"PMC {a} %{alc}" for a in ALIQUOTAS for alc in ("", "  ALC")),
    "RESTRIÇÃO HOSPITALAR", "CAP", "CONFAZ 87", "ICMS 0%", "ANÁLISE RECURSAL",
    "LISTA DE CONCESSÃO DE CRÉDITO TRIBUTÁRIO (PIS/COFINS)", "COMERCIALIZAÇÃO 2025",
    "TARJA", "DESTINAÇÃO COMERCIAL\xa0",
]


def criar_xlsx_minimo(linhas_dados: list[tuple], cabecalho: list[str] | None = None) -> bytes:
    """
    Cria um XLSX mínimo com cabeçalho na linha HEADER_ROW e dados logo após.
    Útil para testes sem depender do arquivo real da ANVISA.
    """
    wb = openpyxl.Workbook()
    ws = wb.active

    ws.cell(row=1, column=1, value="Secretaria Executiva - CMED")
    ws.cell(row=3, column=1, value="Publicada em 10/06/2026 13h30min.")

    for j, h in enumerate(cabecalho or CABECALHO_REAL):
        ws.cell(row=HEADER_ROW, column=j + 1, value=h)

    for i, linha in enumerate(linhas_dados):
        for j, valor in enumerate(linha):
            ws.cell(row=HEADER_ROW + 1 + i, column=j + 1, value=valor)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def linha_medicamento_valida(
    substancia="DIPIRONA MONOIDRATADA",
    produto="NOVALGINA",
    apresentacao="500 MG COM CT BL AL PLAS INC X 10",
    codigo_ggrem="000000000000001",
    pmc_18="12,50",
) -> tuple:
    """Retorna uma tupla de 74 posições com um medicamento válido."""
    row = ["    -     "] * 74
    row[0] = substancia
    row[1] = "00.000.000/0001-00"
    row[2] = "LABORATÓRIO TESTE"
    row[3] = codigo_ggrem
    row[4] = "1234567890000"
    row[5] = "7891234567890"
    row[8] = produto
    row[9] = apresentacao
    row[10] = "N1 - ANALGÉSICOS"
    row[11] = "Referência"
    row[12] = "Regulado"
    row[13] = "10,00"
    row[14] = "11,00"
    row[39] = "11,00"
    row[40] = "12,00"
    row[47] = pmc_18
    row[65] = "Não"
    row[66] = "Não"
    row[67] = "Não"
    row[68] = "Não"
    row[72] = "TARJA VERMELHA"
    return tuple(row)


class TestParseDecimal:
    def test_valor_com_virgula(self):
        assert _parse_decimal("12,50") == Decimal("12.50")

    def test_valor_com_ponto(self):
        assert _parse_decimal("12.50") == Decimal("12.50")

    def test_valor_none(self):
        assert _parse_decimal(None) is None

    def test_valor_vazio(self):
        assert _parse_decimal("") is None

    def test_valor_tracinho(self):
        assert _parse_decimal("-") is None
        assert _parse_decimal("    -     ") is None

    def test_valor_inteiro(self):
        assert _parse_decimal("100") == Decimal("100")

    def test_valor_float_python(self):
        result = _parse_decimal(12.5)
        assert result is not None
        assert float(result) == pytest.approx(12.5)

    def test_valor_invalido(self):
        assert _parse_decimal("abc") is None

    def test_valor_grande(self):
        assert _parse_decimal("6662,98") == Decimal("6662.98")


class TestParseBoolFlag:
    def test_sim(self):
        assert _parse_bool_flag("Sim") is True

    def test_s(self):
        assert _parse_bool_flag("S") is True

    def test_nao(self):
        assert _parse_bool_flag("Não") is False

    def test_none(self):
        assert _parse_bool_flag(None) is False

    def test_vazio(self):
        assert _parse_bool_flag("") is False

    def test_x(self):
        assert _parse_bool_flag("X") is True

    def test_case_insensitive(self):
        assert _parse_bool_flag("sim") is True
        assert _parse_bool_flag("SIM") is True


class TestRowToDict:
    def test_campos_obrigatorios_presentes(self):
        row = linha_medicamento_valida()
        result = _row_to_dict(row)
        assert result["substancia"] == "DIPIRONA MONOIDRATADA"
        assert result["produto"] == "NOVALGINA"
        assert result["codigo_ggrem"] == "000000000000001"

    def test_pmc_18_convertido_para_decimal(self):
        row = linha_medicamento_valida(pmc_18="12,50")
        result = _row_to_dict(row)
        assert result["pmc_18"] == Decimal("12.50")

    def test_tracinho_vira_none(self):
        row = linha_medicamento_valida()
        result = _row_to_dict(row)

        assert result.get("restricao_hospitalar") is False

    def test_pmc_none_quando_ausente(self):
        row = linha_medicamento_valida(pmc_18="    -     ")
        result = _row_to_dict(row)
        assert result["pmc_18"] is None


class TestParsearXlsx:
    def test_retorna_lista_e_data(self):
        xlsx_bytes = criar_xlsx_minimo([linha_medicamento_valida()])
        medicamentos, data_pub = parsear_xlsx(xlsx_bytes)
        assert isinstance(medicamentos, list)
        assert isinstance(data_pub, str)

    def test_um_medicamento_valido(self):
        xlsx_bytes = criar_xlsx_minimo([linha_medicamento_valida()])
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        assert len(medicamentos) == 1
        assert medicamentos[0]["produto"] == "NOVALGINA"

    def test_multiplos_medicamentos(self):
        linhas = [
            linha_medicamento_valida(codigo_ggrem="000000000000001", produto="PRODUTO A"),
            linha_medicamento_valida(codigo_ggrem="000000000000002", produto="PRODUTO B"),
            linha_medicamento_valida(codigo_ggrem="000000000000003", produto="PRODUTO C"),
        ]
        xlsx_bytes = criar_xlsx_minimo(linhas)
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        assert len(medicamentos) == 3

    def test_linha_sem_codigo_ggrem_ignorada(self):
        row_invalida = list(linha_medicamento_valida())
        row_invalida[3] = None
        xlsx_bytes = criar_xlsx_minimo([tuple(row_invalida)])
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        assert len(medicamentos) == 0

    def test_linha_completamente_vazia_ignorada(self):
        row_vazia = tuple([None] * 74)
        xlsx_bytes = criar_xlsx_minimo([linha_medicamento_valida(), row_vazia])
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        assert len(medicamentos) == 1

    def test_data_publicacao_extraida(self):
        xlsx_bytes = criar_xlsx_minimo([linha_medicamento_valida()])
        _, data_pub = parsear_xlsx(xlsx_bytes)
        assert "2026" in data_pub

    def test_pmc_18_correto(self):
        xlsx_bytes = criar_xlsx_minimo([
            linha_medicamento_valida(pmc_18="25,99")
        ])
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        assert medicamentos[0]["pmc_18"] == Decimal("25.99")

    def test_substancias_diferentes(self):
        linhas = [
            linha_medicamento_valida(
                codigo_ggrem="001", substancia="DIPIRONA", produto="NOVALGINA"
            ),
            linha_medicamento_valida(
                codigo_ggrem="002", substancia="IBUPROFENO", produto="ADVIL"
            ),
        ]
        xlsx_bytes = criar_xlsx_minimo(linhas)
        medicamentos, _ = parsear_xlsx(xlsx_bytes)
        substancias = {m["substancia"] for m in medicamentos}
        assert "DIPIRONA" in substancias
        assert "IBUPROFENO" in substancias


class TestColunasDeAliquota:
    def test_titulos_reais_batem_com_o_layout_documentado(self):
        assert len(CABECALHO_REAL) == 74
        assert _montar_mapa_colunas(tuple(CABECALHO_REAL)) == COLUMN_MAP

    def test_importa_todas_as_aliquotas_sem_confundir_com_alc(self):
        linha = list(linha_medicamento_valida())
        for i, titulo in enumerate(CABECALHO_REAL):
            if titulo.startswith("PMC") and "Sem" not in titulo:
                aliquota = titulo.split()[1]
                linha[i] = "999,99" if "ALC" in titulo else f"1{aliquota.zfill(2)}"

        medicamentos, _ = parsear_xlsx(criar_xlsx_minimo([tuple(linha)]))

        lidos = {c: v for c, v in medicamentos[0].items()
                 if c.startswith("pmc_") and c != "pmc_sem_impostos"}
        assert lidos == {
            "pmc_0": 100, "pmc_12": 112, "pmc_17": 117, "pmc_17_5": Decimal("117.5"),
            "pmc_18": 118, "pmc_19": 119, "pmc_19_5": Decimal("119.5"), "pmc_20": 120,
            "pmc_20_5": Decimal("120.5"), "pmc_21": 121, "pmc_22": 122,
            "pmc_22_5": Decimal("122.5"), "pmc_23": 123,
        }

    def test_coluna_nova_no_meio_nao_desloca_os_precos(self):
        linha = list(linha_medicamento_valida(pmc_18="25,99"))
        cabecalho = CABECALHO_REAL.copy()
        cabecalho.insert(41, "PMC 7 %")
        linha.insert(41, "1,11")

        medicamentos, _ = parsear_xlsx(criar_xlsx_minimo([tuple(linha)], cabecalho))

        assert medicamentos[0]["pmc_18"] == Decimal("25.99")

    def test_planilha_sem_coluna_de_aliquota_e_recusada(self):
        cabecalho = ["OUTRA" if t == "PMC 18 %" else t for t in CABECALHO_REAL]
        with pytest.raises(LayoutCmedInvalido, match="pmc_18"):
            parsear_xlsx(criar_xlsx_minimo([linha_medicamento_valida()], cabecalho))

    def test_planilha_sem_cabecalho_e_recusada(self):
        with pytest.raises(LayoutCmedInvalido):
            parsear_xlsx(criar_xlsx_minimo([], ["X"] * 74))

    def test_preco_de_item_isento_tem_asterisco(self):
        """Regressao: '13441,96*' virava None e o medicamento ficava sem preco."""
        assert _parse_decimal("13441,96*") == Decimal("13441.96")


class TestLocalizarUrlXlsxAtual:
    @pytest.mark.asyncio
    async def test_encontra_link_pmc_no_html(self):
        html = """
        <a href="https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos/arquivos/xls_conformidade_site_20260909_222937320.xlsx/@@download/file">PMC - xls</a>
        <a href="https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos/arquivos/xls_conformidade_gov_20260909_222937320.xlsx/@@download/file">PMVG - xls</a>
        """
        resposta_mock = MagicMock()
        resposta_mock.text = html
        resposta_mock.url = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"
        resposta_mock.raise_for_status = MagicMock()

        cliente_mock = MagicMock()
        cliente_mock.get = AsyncMock(return_value=resposta_mock)

        url = await localizar_url_xlsx_atual(cliente_mock)

        assert url == (
            "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos/"
            "arquivos/xls_conformidade_site_20260909_222937320.xlsx/@@download/file"
        )

    @pytest.mark.asyncio
    async def test_resolve_link_relativo_contra_url_da_pagina(self):

        html = (
            '<a href="/anvisa/pt-br/assuntos/medicamentos/cmed/precos/arquivos/'
            'xls_conformidade_site_20260909_222937320.xlsx/@@download/file">PMC - xls</a>'
        )
        resposta_mock = MagicMock()
        resposta_mock.text = html
        resposta_mock.url = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"
        resposta_mock.raise_for_status = MagicMock()

        cliente_mock = MagicMock()
        cliente_mock.get = AsyncMock(return_value=resposta_mock)

        url = await localizar_url_xlsx_atual(cliente_mock)

        assert url == (
            "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos/"
            "arquivos/xls_conformidade_site_20260909_222937320.xlsx/@@download/file"
        )

    @pytest.mark.asyncio
    async def test_lanca_erro_se_link_nao_encontrado(self):
        resposta_mock = MagicMock()
        resposta_mock.text = "<html>sem links relevantes aqui</html>"
        resposta_mock.url = "https://www.gov.br/anvisa/pt-br/assuntos/medicamentos/cmed/precos"
        resposta_mock.raise_for_status = MagicMock()

        cliente_mock = MagicMock()
        cliente_mock.get = AsyncMock(return_value=resposta_mock)

        with pytest.raises(RuntimeError):
            await localizar_url_xlsx_atual(cliente_mock)
