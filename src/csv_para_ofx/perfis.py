"""Perfis de layout: mapeiam os nomes das colunas do CSV para os campos do lançamento.

Cada perfil é um ``dict`` simples. Para cada campo há uma lista de nomes aceitos
(sem diferenciar maiúsculas, acentos ou trechos entre parênteses, como "(R$)").

Campos:

- ``data``       coluna com a data do lançamento (obrigatória)
- ``descricao``  coluna com o histórico/descrição (obrigatória)
- ``valor``      coluna única com valor positivo (crédito) ou negativo (débito)
- ``credito``    coluna só com entradas
- ``debito``     coluna só com saídas

É preciso existir ``valor`` **ou** ao menos uma entre ``credito``/``debito``.
Quando o arquivo tem uma coluna ``valor`` reconhecida, ela tem prioridade.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Dict, List, Optional

Perfil = Dict[str, object]

CAMPOS = ("data", "descricao", "valor", "credito", "debito")

_DATA = ["data", "data lancamento", "data do lancamento", "data movimento", "data mov", "dt", "date"]
_DESCRICAO = [
    "descricao",
    "historico",
    "lancamento",
    "descricao do lancamento",
    "detalhes",
    "memo",
    "description",
]
_VALOR = ["valor", "valor lancamento", "quantia", "montante", "amount"]
_CREDITO = ["credito", "creditos", "entrada", "entradas", "credit"]
_DEBITO = ["debito", "debitos", "saida", "saidas", "debit"]

PERFIS: Dict[str, Perfil] = {
    "generico": {
        "rotulo": "Detecta automaticamente colunas de valor único ou crédito/débito (padrão).",
        "data": _DATA,
        "descricao": _DESCRICAO,
        "valor": _VALOR,
        "credito": _CREDITO,
        "debito": _DEBITO,
    },
    "valor_unico": {
        "rotulo": "Data; Descrição; Valor — débitos com sinal negativo ou entre parênteses.",
        "data": ["data", "data lancamento"],
        "descricao": ["descricao", "historico"],
        "valor": ["valor"],
        "credito": [],
        "debito": [],
    },
    "colunas_credito_debito": {
        "rotulo": "Data; Histórico; Crédito; Débito — entradas e saídas em colunas separadas.",
        "data": ["data", "data movimento"],
        "descricao": ["historico", "descricao"],
        "valor": [],
        "credito": ["credito", "entrada", "entradas"],
        "debito": ["debito", "saida", "saidas"],
    },
    "planilha_em_ingles": {
        "rotulo": "Date, Description, Amount — planilhas exportadas com cabeçalho em inglês.",
        "data": ["date", "posted date", "transaction date"],
        "descricao": ["description", "memo", "payee"],
        "valor": ["amount"],
        "credito": ["credit"],
        "debito": ["debit"],
    },
}


def obter_perfil(nome: str) -> Perfil:
    """Devolve uma cópia do perfil ``nome`` (erro amigável se não existir)."""
    try:
        return deepcopy(PERFIS[nome])
    except KeyError:
        disponiveis = ", ".join(sorted(PERFIS))
        raise KeyError(f"Perfil '{nome}' não existe. Perfis disponíveis: {disponiveis}") from None


def montar_perfil(
    base: str = "generico",
    *,
    data: Optional[str] = None,
    descricao: Optional[str] = None,
    valor: Optional[str] = None,
    credito: Optional[str] = None,
    debito: Optional[str] = None,
) -> Perfil:
    """Cria um perfil a partir de ``base`` substituindo as colunas informadas.

    Informar ``valor`` desativa crédito/débito e vice-versa, para que o
    mapeamento personalizado seja respeitado à risca.
    """
    perfil = obter_perfil(base)
    if data:
        perfil["data"] = [data]
    if descricao:
        perfil["descricao"] = [descricao]
    if valor:
        perfil["valor"] = [valor]
        perfil["credito"] = []
        perfil["debito"] = []
    if credito or debito:
        perfil["valor"] = []
        perfil["credito"] = [credito] if credito else []
        perfil["debito"] = [debito] if debito else []
    perfil["rotulo"] = f"Personalizado (base: {base})"
    return perfil


def nomes_esperados(perfil: Perfil) -> List[str]:
    """Lista legível das colunas que o perfil procura (para mensagens de erro)."""
    partes = []
    for campo in CAMPOS:
        nomes = perfil.get(campo) or []
        if nomes:
            partes.append(f"{campo}: {' / '.join(nomes)}")  # type: ignore[arg-type]
    return partes
