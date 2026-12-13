"""Geração de arquivos OFX 1.02 (SGML) e OFX 2.x (XML)."""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple, Union

from .parser import Lancamento

_CENTAVOS = Decimal("0.01")

CABECALHO_OFX1 = (
    "OFXHEADER:100\n"
    "DATA:OFXSGML\n"
    "VERSION:102\n"
    "SECURITY:NONE\n"
    "ENCODING:USASCII\n"
    "CHARSET:1252\n"
    "COMPRESSION:NONE\n"
    "OLDFILEUID:NONE\n"
    "NEWFILEUID:NONE\n"
)

CABECALHO_OFX2 = (
    '<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n'
    '<?OFX OFXHEADER="200" VERSION="211" SECURITY="NONE" '
    'OLDFILEUID="NONE" NEWFILEUID="NONE"?>\n'
)

# Um nó é (tag, texto) para folhas ou (tag, [filhos]) para agregados.
No = Tuple[str, Union[str, list]]


def formatar_valor(valor: Decimal) -> str:
    """``Decimal('-1234.5')`` -> ``'-1234.50'`` (ponto decimal, sem milhar)."""
    return f"{Decimal(valor).quantize(_CENTAVOS, rounding=ROUND_HALF_UP):f}"


def escapar(texto: str) -> str:
    """Escapa ``&``, ``<`` e ``>`` e remove quebras de linha."""
    texto = " ".join(str(texto).split())
    return texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def gerar_fitid(lancamento: Lancamento, ocorrencia: int = 0) -> str:
    """ID estável: sha1 de data + valor + descrição + índice da ocorrência."""
    chave = "|".join(
        (
            lancamento.data.isoformat(),
            formatar_valor(lancamento.valor),
            lancamento.descricao,
            str(ocorrencia),
        )
    )
    return hashlib.sha1(chave.encode("utf-8")).hexdigest()


def gerar_fitids(lancamentos: Iterable[Lancamento]) -> List[str]:
    """FITIDs para uma lista; lançamentos idênticos recebem ids distintos."""
    vistos: Counter = Counter()
    ids = []
    for lanc in lancamentos:
        chave = (lanc.data, formatar_valor(lanc.valor), lanc.descricao)
        ids.append(gerar_fitid(lanc, vistos[chave]))
        vistos[chave] += 1
    return ids


def _dt(valor: Union[date, datetime]) -> str:
    if isinstance(valor, datetime):
        return valor.strftime("%Y%m%d%H%M%S")
    return valor.strftime("%Y%m%d")


def _montar_arvore(
    lancamentos: Sequence[Lancamento],
    *,
    banco: str,
    agencia: Optional[str],
    conta: str,
    tipo_conta: str,
    saldo_final: Optional[Decimal],
    gerado_em: datetime,
    moeda: str,
) -> No:
    datas = [l.data for l in lancamentos] or [gerado_em.date()]
    inicio, fim = min(datas), max(datas)

    conta_origem: list = [("BANKID", banco)]
    if agencia:
        conta_origem.append(("BRANCHID", agencia))
    conta_origem += [("ACCTID", conta), ("ACCTTYPE", tipo_conta)]

    transacoes: list = []
    for lanc, fitid in zip(lancamentos, gerar_fitids(lancamentos)):
        transacoes.append(
            (
                "STMTTRN",
                [
                    ("TRNTYPE", lanc.tipo),
                    ("DTPOSTED", _dt(lanc.data)),
                    ("TRNAMT", formatar_valor(lanc.valor)),
                    ("FITID", fitid),
                    ("NAME", lanc.descricao[:32]),
                    ("MEMO", lanc.descricao),
                ],
            )
        )

    saldo = saldo_final if saldo_final is not None else Decimal("0")
    status = ("STATUS", [("CODE", "0"), ("SEVERITY", "INFO")])

    return (
        "OFX",
        [
            (
                "SIGNONMSGSRSV1",
                [
                    (
                        "SONRS",
                        [status, ("DTSERVER", _dt(gerado_em)), ("LANGUAGE", "POR")],
                    )
                ],
            ),
            (
                "BANKMSGSRSV1",
                [
                    (
                        "STMTTRNRS",
                        [
                            ("TRNUID", "1"),
                            status,
                            (
                                "STMTRS",
                                [
                                    ("CURDEF", moeda),
                                    ("BANKACCTFROM", conta_origem),
                                    (
                                        "BANKTRANLIST",
                                        [("DTSTART", _dt(inicio)), ("DTEND", _dt(fim))] + transacoes,
                                    ),
                                    (
                                        "LEDGERBAL",
                                        [("BALAMT", formatar_valor(saldo)), ("DTASOF", _dt(fim))],
                                    ),
                                ],
                            ),
                        ],
                    )
                ],
            ),
        ],
    )


def _renderizar(no: No, xml: bool, nivel: int = 0) -> List[str]:
    tag, conteudo = no
    recuo = "  " * nivel
    if isinstance(conteudo, list):
        linhas = [f"{recuo}<{tag}>"]
        for filho in conteudo:
            linhas += _renderizar(filho, xml, nivel + 1)
        linhas.append(f"{recuo}</{tag}>")
        return linhas
    valor = escapar(conteudo)
    # OFX 1.02 (SGML) não fecha elementos-folha; OFX 2.x (XML) fecha.
    return [f"{recuo}<{tag}>{valor}</{tag}>" if xml else f"{recuo}<{tag}>{valor}"]


def gerar_ofx(
    lancamentos: Sequence[Lancamento],
    *,
    banco: str = "0000",
    agencia: Optional[str] = None,
    conta: str = "0",
    tipo_conta: str = "CHECKING",
    saldo_final: Optional[Decimal] = None,
    ofx2: bool = False,
    gerado_em: Optional[datetime] = None,
    moeda: str = "BRL",
) -> str:
    """Gera o conteúdo OFX (texto) para os lançamentos informados."""
    arvore = _montar_arvore(
        list(lancamentos),
        banco=banco,
        agencia=agencia,
        conta=conta,
        tipo_conta=tipo_conta,
        saldo_final=saldo_final,
        gerado_em=gerado_em or datetime.now().replace(microsecond=0),
        moeda=moeda,
    )
    corpo = "\n".join(_renderizar(arvore, xml=ofx2)) + "\n"
    return (CABECALHO_OFX2 if ofx2 else CABECALHO_OFX1 + "\n") + corpo


def salvar_ofx(caminho: Union[str, Path], conteudo: str, *, ofx2: bool = False) -> Path:
    """Grava o OFX: CP-1252 para 1.02 (conforme o cabeçalho) e UTF-8 para 2.x."""
    caminho = Path(caminho)
    encoding = "utf-8" if ofx2 else "cp1252"
    caminho.write_bytes(conteudo.encode(encoding, errors="replace"))
    return caminho
