from datetime import date
from decimal import Decimal

import pytest

from csv_para_ofx import (
    ErroExtrato,
    decodificar,
    detectar_delimitador,
    ler_csv,
    ler_csv_texto,
    montar_perfil,
    parse_data,
    parse_valor,
)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("1.234,56", Decimal("1234.56")),
        ("-1.234,56", Decimal("-1234.56")),
        ("(1.234,56)", Decimal("-1234.56")),
        ("R$ 1.234,56", Decimal("1234.56")),
        ("R$ -1.234,56", Decimal("-1234.56")),
        ("-R$ 12,50", Decimal("-12.50")),
        ("1.234.567,89", Decimal("1234567.89")),
        ("0,99", Decimal("0.99")),
        ("1.234", Decimal("1234")),
        ("1234.56", Decimal("1234.56")),
        ("1,234.56", Decimal("1234.56")),
        ("150,00-", Decimal("-150.00")),
        ("150,00 D", Decimal("-150.00")),
        ("150,00 C", Decimal("150.00")),
        ("R$ 1.000,00", Decimal("1000.00")),
    ],
)
def test_parse_valor_formatos_brasileiros(texto, esperado):
    assert parse_valor(texto) == esperado


@pytest.mark.parametrize("texto", ["", "   ", "-", None])
def test_parse_valor_vazio_devolve_none(texto):
    assert parse_valor(texto) is None


@pytest.mark.parametrize("texto", ["abc", "12,34,56", "R$", "1.2a"])
def test_parse_valor_invalido(texto):
    with pytest.raises(ErroExtrato, match="valor monetário inválido"):
        parse_valor(texto)


@pytest.mark.parametrize(
    "texto, esperado",
    [
        ("05/03/2026", date(2026, 3, 5)),
        ("2026-03-05", date(2026, 3, 5)),
        ("05/03/26", date(2026, 3, 5)),
        ("05/03/2026 14:32", date(2026, 3, 5)),
        ("2026-03-05T10:00:00", date(2026, 3, 5)),
    ],
)
def test_parse_data(texto, esperado):
    assert parse_data(texto) == esperado


@pytest.mark.parametrize("texto", ["31/02/2026", "março", "2026/13/01"])
def test_parse_data_invalida(texto):
    with pytest.raises(ErroExtrato, match="data inválida"):
        parse_data(texto)


def test_detecta_ponto_e_virgula_com_decimais_em_virgula():
    texto = "Data;Descrição;Valor\n01/03/2026;Mercado Exemplo;-1.234,56\n02/03/2026;Pix;10,00\n"
    assert detectar_delimitador(texto) == ";"


def test_detecta_virgula_com_valores_entre_aspas():
    texto = 'Data,Descrição,Valor\n01/03/2026,Mercado Exemplo,"-1.234,56"\n02/03/2026,Pix,"10,00"\n'
    assert detectar_delimitador(texto) == ","
    extrato = ler_csv_texto(texto)
    assert extrato.delimitador == ","
    assert [l.valor for l in extrato.lancamentos] == [Decimal("-1234.56"), Decimal("10.00")]


def test_decodificar_utf8_bom_e_latin1():
    texto = "Data;Descrição\n"
    assert decodificar(b"\xef\xbb\xbf" + texto.encode("utf-8")) == (texto, "utf-8-sig")
    assert decodificar(texto.encode("utf-8")) == (texto, "utf-8")
    assert decodificar(texto.encode("latin-1")) == (texto, "latin-1")


def test_ler_arquivo_latin1(tmp_path):
    arquivo = tmp_path / "extrato.csv"
    arquivo.write_bytes("Data;Histórico;Valor\n01/03/2026;Padaria São João;-8,90\n".encode("latin-1"))
    extrato = ler_csv(arquivo)
    assert extrato.encoding == "latin-1"
    assert extrato.lancamentos[0].descricao == "Padaria São João"


def test_layout_valor_unico_ignora_saldos_e_linhas_em_branco():
    texto = (
        "Extrato fictício\n"
        "\n"
        "Data;Descrição;Valor (R$);Saldo (R$)\n"
        "01/03/2026;SALDO ANTERIOR;;1.000,00\n"
        "02/03/2026;Mercado Exemplo;-100,00;900,00\n"
        "\n"
        "03/03/2026;Pix recebido;(50,00);850,00\n"
        "2026-03-04;Cliente Exemplo;R$ 1.500,00;2.350,00\n"
        ";Total do período;;\n"
        "Saldo final;;;2.350,00\n"
    )
    extrato = ler_csv_texto(texto, "valor_unico")
    assert [(l.data, l.valor) for l in extrato.lancamentos] == [
        (date(2026, 3, 2), Decimal("-100.00")),
        (date(2026, 3, 3), Decimal("-50.00")),
        (date(2026, 3, 4), Decimal("1500.00")),
    ]
    assert extrato.linhas_ignoradas == 3
    assert extrato.total_creditos == Decimal("1500.00")
    assert extrato.total_debitos == Decimal("-150.00")


def test_layout_colunas_credito_debito():
    texto = (
        "Data;Histórico;Crédito;Débito;Saldo\n"
        "01/03/2026;Pix recebido;1.200,00;;1.200,00\n"
        "02/03/2026;Mercado Exemplo;;350,10;849,90\n"
        "03/03/2026;Tarifa;;-9,90;840,00\n"
    )
    for perfil in ("colunas_credito_debito", "generico"):
        extrato = ler_csv_texto(texto, perfil)
        assert [l.valor for l in extrato.lancamentos] == [
            Decimal("1200.00"),
            Decimal("-350.10"),
            Decimal("-9.90"),
        ]
        assert [l.tipo for l in extrato.lancamentos] == ["CREDIT", "DEBIT", "DEBIT"]


def test_mapeamento_personalizado_de_colunas():
    texto = "Dt. Mov;Detalhe;Quantia\n05/03/2026;Loja Fictícia;-42,00\n"
    with pytest.raises(ErroExtrato, match="não encontrei o cabeçalho"):
        ler_csv_texto(texto)
    perfil = montar_perfil(data="Dt. Mov", descricao="detalhe", valor="QUANTIA")
    extrato = ler_csv_texto(texto, perfil)
    assert extrato.lancamentos[0].valor == Decimal("-42.00")


def test_erro_informa_numero_da_linha():
    texto = "Data;Descrição;Valor\n01/03/2026;Ok;10,00\n32/03/2026;Ruim;5,00\n"
    with pytest.raises(ErroExtrato, match=r"linha 3: data inválida"):
        ler_csv_texto(texto)


def test_arquivo_inexistente(tmp_path):
    with pytest.raises(ErroExtrato, match="arquivo não encontrado"):
        ler_csv(tmp_path / "nao_existe.csv")
