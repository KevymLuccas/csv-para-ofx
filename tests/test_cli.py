from pathlib import Path

import pytest

from csv_para_ofx.cli import formatar_brl, main

EXEMPLO = Path(__file__).resolve().parent.parent / "examples" / "extrato_exemplo.csv"


def test_formatar_brl():
    from decimal import Decimal

    assert formatar_brl(Decimal("1234.5")) == "R$ 1.234,50"
    assert formatar_brl(Decimal("-3189.71")) == "-R$ 3.189,71"


def test_cli_converte_exemplo_e_imprime_resumo(tmp_path, capsys):
    saida = tmp_path / "extrato.ofx"
    codigo = main([str(EXEMPLO), "-o", str(saida), "--banco", "0001", "--agencia", "1234",
                   "--conta", "56789-0", "--saldo-final", "6.119,02"])
    assert codigo == 0
    out = capsys.readouterr().out
    assert "Lançamentos:      13" in out
    assert "02/03/2026 a 28/03/2026" in out  # linhas de saldo ignoradas
    assert "R$ 6.808,73" in out
    assert "-R$ 3.189,71" in out

    conteudo = saida.read_bytes().decode("cp1252")
    assert conteudo.startswith("OFXHEADER:100")
    assert conteudo.count("<STMTTRN>") == 13
    assert "<BALAMT>6119.02" in conteudo
    assert "<ACCTID>56789-0" in conteudo
    assert "PAPELARIA MODELO &amp; CIA" in conteudo


def test_cli_saida_padrao_e_ofx2(tmp_path, capsys):
    entrada = tmp_path / "movimento.csv"
    entrada.write_text("Date,Description,Amount\n2026-03-01,Loja Exemplo,-19.90\n", encoding="utf-8")
    assert main([str(entrada), "--perfil", "planilha_em_ingles", "--ofx2"]) == 0
    gerado = tmp_path / "movimento.ofx"
    assert gerado.exists()
    texto = gerado.read_text(encoding="utf-8")
    assert "<TRNAMT>-19.90</TRNAMT>" in texto
    assert "saldo final não informado" in capsys.readouterr().out


def test_cli_colunas_personalizadas(tmp_path):
    entrada = tmp_path / "x.csv"
    entrada.write_text("Quando;O que;Entrou;Saiu\n01/03/2026;Venda;100,00;\n02/03/2026;Compra;;40,00\n",
                       encoding="utf-8")
    saida = tmp_path / "x.ofx"
    codigo = main([str(entrada), "-o", str(saida), "--col-data", "Quando", "--col-descricao", "O que",
                   "--col-credito", "Entrou", "--col-debito", "Saiu"])
    assert codigo == 0
    texto = saida.read_text(encoding="cp1252")
    assert "<TRNAMT>100.00" in texto and "<TRNAMT>-40.00" in texto


def test_cli_arquivo_inexistente_retorna_1(tmp_path, capsys):
    assert main([str(tmp_path / "nada.csv")]) == 1
    assert "arquivo não encontrado" in capsys.readouterr().err


def test_cli_cabecalho_nao_encontrado_retorna_1(tmp_path, capsys):
    entrada = tmp_path / "ruim.csv"
    entrada.write_text("a;b;c\n1;2;3\n", encoding="utf-8")
    assert main([str(entrada)]) == 1
    erro = capsys.readouterr().err
    assert "não encontrei o cabeçalho" in erro and "--col-data" in erro


def test_cli_sem_lancamentos_retorna_1(tmp_path, capsys):
    entrada = tmp_path / "vazio.csv"
    entrada.write_text("Data;Descrição;Valor\n01/03/2026;Saldo anterior;100,00\n", encoding="utf-8")
    assert main([str(entrada)]) == 1
    assert "nenhum lançamento" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["x.csv", "--saldo-final", "abc"],
        ["x.csv", "--col-valor", "V", "--col-credito", "C"],
        ["x.csv", "--perfil", "inexistente"],
    ],
)
def test_cli_uso_incorreto_retorna_2(args, capsys):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    assert "erro:" in capsys.readouterr().err


def test_cli_listar_perfis(capsys):
    assert main(["--listar-perfis"]) == 0
    out = capsys.readouterr().out
    for nome in ("generico", "valor_unico", "colunas_credito_debito"):
        assert nome in out
