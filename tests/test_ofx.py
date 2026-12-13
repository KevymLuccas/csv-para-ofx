import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal

from csv_para_ofx import Lancamento, escapar, gerar_fitid, gerar_fitids, gerar_ofx

GERADO_EM = datetime(2026, 4, 1, 9, 30, 0)


def _lancamentos():
    return [
        Lancamento(date(2026, 3, 2), "Cliente Exemplo", Decimal("3200.00")),
        Lancamento(date(2026, 3, 5), "Cafe da Esquina", Decimal("-12.50")),
        Lancamento(date(2026, 3, 5), "Cafe da Esquina", Decimal("-12.50")),
        Lancamento(date(2026, 3, 12), "Papelaria Modelo & Cia <filial>", Decimal("-418.35")),
    ]


def test_fitid_estavel_e_deterministico():
    lanc = Lancamento(date(2026, 3, 2), "Mercado Exemplo", Decimal("-10.5"))
    assert gerar_fitid(lanc) == gerar_fitid(Lancamento(date(2026, 3, 2), "Mercado Exemplo", Decimal("-10.50")))
    assert re.fullmatch(r"[0-9a-f]{40}", gerar_fitid(lanc))
    assert gerar_fitid(lanc) != gerar_fitid(Lancamento(date(2026, 3, 3), "Mercado Exemplo", Decimal("-10.5")))


def test_fitid_unico_para_lancamentos_duplicados_e_estavel_entre_execucoes():
    ids = gerar_fitids(_lancamentos())
    assert len(set(ids)) == len(ids)
    assert ids == gerar_fitids(_lancamentos())


def test_escapar_caracteres_especiais():
    assert escapar("A & B <C>") == "A &amp; B &lt;C&gt;"
    assert escapar("linha 1\nlinha 2") == "linha 1 linha 2"


def test_estrutura_ofx_102_sgml():
    ofx = gerar_ofx(
        _lancamentos(),
        banco="0001",
        agencia="1234",
        conta="98765-4",
        saldo_final=Decimal("6119.02"),
        gerado_em=GERADO_EM,
    )
    cabecalho, corpo = ofx.split("\n\n", 1)
    assert "OFXHEADER:100" in cabecalho and "VERSION:102" in cabecalho and "DATA:OFXSGML" in cabecalho
    for tag in ("<OFX>", "<BANKMSGSRSV1>", "<STMTTRNRS>", "<STMTRS>", "<BANKTRANLIST>", "</OFX>"):
        assert tag in corpo
    assert "<CURDEF>BRL" in corpo
    assert "<BANKID>0001" in corpo and "<BRANCHID>1234" in corpo and "<ACCTID>98765-4" in corpo
    assert "<DTSERVER>20260401093000" in corpo
    assert "<DTSTART>20260302" in corpo and "<DTEND>20260312" in corpo
    assert corpo.count("<STMTTRN>") == 4 and corpo.count("</STMTTRN>") == 4
    assert re.findall(r"<TRNTYPE>(\w+)", corpo) == ["CREDIT", "DEBIT", "DEBIT", "DEBIT"]
    assert re.findall(r"<TRNAMT>(\S+)", corpo) == ["3200.00", "-12.50", "-12.50", "-418.35"]
    assert "<DTPOSTED>20260305" in corpo
    assert "<MEMO>Papelaria Modelo &amp; Cia &lt;filial&gt;" in corpo
    assert "<BALAMT>6119.02" in corpo and "<DTASOF>20260312" in corpo
    # Em SGML 1.02 os elementos-folha não são fechados.
    assert "</TRNAMT>" not in corpo


def test_ofx2_e_xml_valido():
    ofx = gerar_ofx(_lancamentos(), ofx2=True, gerado_em=GERADO_EM)
    assert ofx.startswith('<?xml version="1.0"')
    assert 'OFXHEADER="200"' in ofx
    raiz = ET.fromstring(ofx.split("?>", 2)[2])
    transacoes = raiz.findall(".//BANKTRANLIST/STMTTRN")
    assert len(transacoes) == 4
    assert transacoes[3].findtext("MEMO") == "Papelaria Modelo & Cia <filial>"
    assert raiz.findtext(".//CURDEF") == "BRL"
    assert raiz.findtext(".//LEDGERBAL/BALAMT") == "0.00"
    fitids = [t.findtext("FITID") for t in transacoes]
    assert len(set(fitids)) == 4
