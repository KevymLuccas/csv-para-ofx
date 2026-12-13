"""Interface de linha de comando: ``csv-para-ofx extrato.csv -o extrato.ofx``.

Códigos de saída:
    0  conversão concluída
    1  erro no arquivo de entrada ou na gravação da saída
    2  uso incorreto (argumentos inválidos)
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path
from typing import List, Optional, Sequence

from . import __version__
from .ofx import gerar_ofx, salvar_ofx
from .parser import ErroExtrato, Extrato, ler_csv, parse_valor
from .perfis import PERFIS, montar_perfil

SAIDA_OK = 0
SAIDA_ERRO = 1
SAIDA_USO = 2

_DELIMITADORES = {";": ";", ",": ",", "tab": "\t", "\\t": "\t"}


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        self.exit(SAIDA_USO, f"erro: {message}\nUse --help para ver todas as opções.\n")


def formatar_brl(valor: Decimal) -> str:
    """``Decimal('-1234.5')`` -> ``'-R$ 1.234,50'``."""
    sinal = "-" if valor < 0 else ""
    texto = f"{abs(valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{sinal}R$ {texto}"


def construir_parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="csv-para-ofx",
        description="Converte extratos bancários em CSV (formato brasileiro) para OFX.",
        epilog=(
            "Exemplos:\n"
            "  csv-para-ofx extrato.csv -o extrato.ofx\n"
            "  csv-para-ofx extrato.csv --perfil colunas_credito_debito --saldo-final 1.234,56\n"
            "  csv-para-ofx extrato.csv --col-data \"Dt. Mov\" --col-descricao Histórico --col-valor Quantia\n"
            "Saldo negativo: use a forma com '=', por exemplo --saldo-final=-150,00"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("entrada", nargs="?", help="arquivo CSV do extrato")
    p.add_argument("-o", "--saida", help="arquivo OFX de saída (padrão: nome do CSV com extensão .ofx)")
    p.add_argument(
        "-p", "--perfil", default="generico", choices=sorted(PERFIS),
        help="layout das colunas do CSV (padrão: generico)",
    )
    p.add_argument("--listar-perfis", action="store_true", help="mostra os perfis disponíveis e sai")
    p.add_argument("--delimitador", choices=sorted(_DELIMITADORES), help="força o delimitador (padrão: automático)")
    p.add_argument("--encoding", help="força o encoding do CSV (padrão: utf-8 com fallback para latin-1)")

    colunas = p.add_argument_group("mapeamento personalizado de colunas (sobrepõe o perfil)")
    colunas.add_argument("--col-data", metavar="NOME", help="coluna da data")
    colunas.add_argument("--col-descricao", metavar="NOME", help="coluna da descrição/histórico")
    colunas.add_argument("--col-valor", metavar="NOME", help="coluna única de valor (+ crédito / - débito)")
    colunas.add_argument("--col-credito", metavar="NOME", help="coluna de créditos")
    colunas.add_argument("--col-debito", metavar="NOME", help="coluna de débitos")

    conta = p.add_argument_group("dados da conta no OFX")
    conta.add_argument("--banco", default="0000", help="código do banco (BANKID). Padrão: 0000")
    conta.add_argument("--agencia", help="agência (BRANCHID)")
    conta.add_argument("--conta", default="0", help="número da conta (ACCTID). Padrão: 0")
    conta.add_argument("--tipo-conta", default="CHECKING", choices=["CHECKING", "SAVINGS"], help="tipo da conta")
    conta.add_argument("--saldo-final", metavar="VALOR", help="saldo final do período (LEDGERBAL), ex.: 1.234,56")
    conta.add_argument("--ofx2", action="store_true", help="gera OFX 2.x (XML) em vez de OFX 1.02 (SGML)")

    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def _imprimir_resumo(extrato: Extrato, saida: Path, saldo: Optional[Decimal]) -> None:
    inicio, fim = extrato.data_inicial, extrato.data_final
    periodo = f"{inicio:%d/%m/%Y} a {fim:%d/%m/%Y}" if inicio and fim else "-"
    print(f"OFX gerado: {saida}")
    print(f"  Lançamentos:      {len(extrato.lancamentos)}")
    print(f"  Período:          {periodo}")
    print(f"  Total créditos:   {formatar_brl(extrato.total_creditos)}")
    print(f"  Total débitos:    {formatar_brl(extrato.total_debitos)}")
    if extrato.linhas_ignoradas:
        print(f"  Linhas ignoradas: {extrato.linhas_ignoradas} (saldos, totais ou sem valor)")
    if saldo is None:
        print("  Aviso: saldo final não informado; LEDGERBAL gravado como 0,00 (use --saldo-final).")


def main(argv: Optional[Sequence[str]] = None) -> int:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass

    parser = construir_parser()
    args = parser.parse_args(argv)

    if args.listar_perfis:
        for nome in sorted(PERFIS):
            print(f"{nome:<24} {PERFIS[nome]['rotulo']}")
        return SAIDA_OK

    if not args.entrada:
        parser.error("informe o arquivo CSV de entrada.")

    if args.col_valor and (args.col_credito or args.col_debito):
        parser.error("use --col-valor OU --col-credito/--col-debito, não os dois.")

    saldo: Optional[Decimal] = None
    if args.saldo_final is not None:
        try:
            saldo = parse_valor(args.saldo_final)
        except ErroExtrato:
            saldo = None
        if saldo is None:
            parser.error(f"--saldo-final inválido: '{args.saldo_final}' (ex.: 1.234,56)")

    entrada = Path(args.entrada)
    saida = Path(args.saida) if args.saida else entrada.with_suffix(".ofx")
    if saida.resolve() == entrada.resolve():
        parser.error("o arquivo de saída não pode ser o mesmo arquivo de entrada.")

    perfil = montar_perfil(
        args.perfil,
        data=args.col_data,
        descricao=args.col_descricao,
        valor=args.col_valor,
        credito=args.col_credito,
        debito=args.col_debito,
    )

    try:
        extrato = ler_csv(
            entrada,
            perfil,
            delimitador=_DELIMITADORES.get(args.delimitador) if args.delimitador else None,
            encoding=args.encoding,
        )
    except ErroExtrato as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return SAIDA_ERRO

    if not extrato.lancamentos:
        print("erro: nenhum lançamento encontrado no arquivo.", file=sys.stderr)
        return SAIDA_ERRO

    conteudo = gerar_ofx(
        extrato.lancamentos,
        banco=args.banco,
        agencia=args.agencia,
        conta=args.conta,
        tipo_conta=args.tipo_conta,
        saldo_final=saldo,
        ofx2=args.ofx2,
    )
    try:
        salvar_ofx(saida, conteudo, ofx2=args.ofx2)
    except OSError as exc:
        print(f"erro: não foi possível gravar '{saida}': {exc.strerror or exc}", file=sys.stderr)
        return SAIDA_ERRO

    _imprimir_resumo(extrato, saida, saldo)
    return SAIDA_OK


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
