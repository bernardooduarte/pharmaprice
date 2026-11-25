"""
Testes de layout da planilha CMED e de caminhos de erro do pipeline.
Não dependem de banco de dados nem da rede.
"""
from io import BytesIO

import openpyxl
import pytest

from app.cmed.pipeline import (
    COLUMN_MAP,
    ErroLayoutPlanilha,
    HEADER_ROW,
    parsear_arquivo_local,
    parsear_xlsx,
)
from tests.test_cmed_pipeline import criar_xlsx_minimo, linha_medicamento_valida


def _cabecalho_padrao() -> list:
    headers = [None] * 74
    for idx, campo in COLUMN_MAP.items():
        headers[idx] = campo.upper()
    return headers


def _xlsx_novo_layout(linhas: list[tuple], cabecalho: list | None = None) -> bytes:
    """Layout novo: aba 'Cabeçalho' com a data e aba 'Lista PMC' com o cabeçalho na linha 1."""
    wb = openpyxl.Workbook()
    capa = wb.active
    capa.title = "Cabeçalho"
    capa.cell(row=3, column=1, value="Publicada em 15/07/2026 10h00min.")
    lista = wb.create_sheet("Lista PMC")
    for j, h in enumerate(cabecalho or _cabecalho_padrao()):
        lista.cell(row=1, column=j + 1, value=h)
    for i, linha in enumerate(linhas):
        for j, valor in enumerate(linha):
            lista.cell(row=2 + i, column=j + 1, value=valor)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_layout_novo_com_duas_abas_e_cabecalho_na_linha_1():
    conteudo = _xlsx_novo_layout([linha_medicamento_valida(codigo_ggrem="000000000000010")])

    medicamentos, data_publicacao = parsear_xlsx(conteudo)

    assert len(medicamentos) == 1
    assert medicamentos[0]["codigo_ggrem"] == "000000000000010"
    assert "15/07/2026" in data_publicacao


def test_arquivo_que_nao_e_xlsx_levanta_erro_de_layout():
    with pytest.raises(ErroLayoutPlanilha, match="XLSX válida"):
        parsear_xlsx(b"isto nao e uma planilha")


def test_planilha_sem_linha_de_cabecalho_levanta_erro_de_layout():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.cell(row=1, column=1, value="Planilha sem cabeçalho esperado")
    buf = BytesIO()
    wb.save(buf)

    with pytest.raises(ErroLayoutPlanilha, match="GGREM"):
        parsear_xlsx(buf.getvalue())


def test_coluna_de_pmc_renomeada_ou_deslocada_e_apontada_na_mensagem():
    cabecalho = _cabecalho_padrao()
    cabecalho[47] = "VALOR 18"  # a coluna do PMC 18% perdeu o título esperado
    conteudo = _xlsx_novo_layout([linha_medicamento_valida()], cabecalho)

    with pytest.raises(ErroLayoutPlanilha) as erro:
        parsear_xlsx(conteudo)

    assert "pmc_18" in str(erro.value)
    assert "coluna 48" in str(erro.value)


def test_coluna_de_produto_sem_titulo_e_apontada_na_mensagem():
    cabecalho = _cabecalho_padrao()
    cabecalho[8] = None
    conteudo = _xlsx_novo_layout([linha_medicamento_valida()], cabecalho)

    with pytest.raises(ErroLayoutPlanilha, match="produto"):
        parsear_xlsx(conteudo)


def test_coluna_do_codigo_ggrem_em_outra_posicao_levanta_erro():
    cabecalho = _cabecalho_padrao()
    cabecalho[3], cabecalho[4] = None, "CODIGO_GGREM"  # deslocada uma coluna
    conteudo = _xlsx_novo_layout([linha_medicamento_valida()], cabecalho)

    with pytest.raises(ErroLayoutPlanilha):
        parsear_xlsx(conteudo)


def test_linhas_sem_codigo_ggrem_sao_ignoradas_sem_erro():
    sem_codigo = linha_medicamento_valida(codigo_ggrem=None)
    valida = linha_medicamento_valida(codigo_ggrem="000000000000011")
    conteudo = criar_xlsx_minimo([sem_codigo, valida])

    medicamentos, _ = parsear_xlsx(conteudo)

    assert [m["codigo_ggrem"] for m in medicamentos] == ["000000000000011"]


def test_parsear_arquivo_local_le_arquivo_do_disco(tmp_path):
    caminho = tmp_path / "cmed.xlsx"
    caminho.write_bytes(criar_xlsx_minimo([linha_medicamento_valida()]))

    medicamentos, data_publicacao = parsear_arquivo_local(str(caminho))

    assert len(medicamentos) == 1
    assert "10/06/2026" in data_publicacao


def test_parsear_arquivo_local_inexistente_levanta_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        parsear_arquivo_local(str(tmp_path / "nao_existe.xlsx"))


def test_cabecalho_do_layout_antigo_continua_na_linha_43():
    assert HEADER_ROW == 43
