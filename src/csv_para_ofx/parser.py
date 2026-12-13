"""Leitura de extratos bancários em CSV no formato brasileiro."""

from __future__ import annotations

import codecs
import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from .perfis import Perfil, nomes_esperados, obter_perfil

DELIMITADORES = (";", ",", "\t")
FORMATOS_DATA = ("%d/%m/%Y", "%Y-%m-%d", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y")
_PREFIXOS_RESUMO = ("saldo", "total", "resumo")


class ErroExtrato(ValueError):
    """Problema ao ler ou interpretar o extrato (mensagem pronta para o usuário)."""


@dataclass(frozen=True)
class Lancamento:
    """Um lançamento do extrato. ``valor`` negativo = débito."""

    data: date
    descricao: str
    valor: Decimal

    @property
    def tipo(self) -> str:
        return "CREDIT" if self.valor > 0 else "DEBIT"


@dataclass
class Extrato:
    """Resultado da leitura do CSV."""

    lancamentos: List[Lancamento] = field(default_factory=list)
    delimitador: str = ";"
    encoding: str = "utf-8"
    linhas_ignoradas: int = 0

    @property
    def total_creditos(self) -> Decimal:
        return sum((l.valor for l in self.lancamentos if l.valor > 0), Decimal("0"))

    @property
    def total_debitos(self) -> Decimal:
        return sum((l.valor for l in self.lancamentos if l.valor < 0), Decimal("0"))

    @property
    def data_inicial(self) -> Optional[date]:
        return min((l.data for l in self.lancamentos), default=None)

    @property
    def data_final(self) -> Optional[date]:
        return max((l.data for l in self.lancamentos), default=None)


# --------------------------------------------------------------------------- #
# Valores e datas
# --------------------------------------------------------------------------- #

def parse_valor(texto: Optional[str]) -> Optional[Decimal]:
    """Converte um valor monetário brasileiro em ``Decimal``.

    Aceita ``1.234,56``, ``-1.234,56``, ``(1.234,56)``, ``R$ 1.234,56``,
    ``1.234,56-``, ``1.234,56 D`` / ``C`` e também ``1234.56``.
    Devolve ``None`` para célula vazia (ou só ``-``).
    """
    if texto is None:
        return None
    s = str(texto).replace(" ", " ").strip()
    if not s or s in {"-", "--"}:
        return None

    negativo = False
    s = s.upper().replace("R$", "").replace(" ", "")

    # Sufixo D (débito) / C (crédito), comum em extratos impressos.
    if s.endswith("D"):
        negativo, s = True, s[:-1]
    elif s.endswith("C"):
        s = s[:-1]

    if s.startswith("(") and s.endswith(")"):
        negativo, s = True, s[1:-1]
    if s.endswith("-"):
        negativo, s = True, s[:-1]
    if s.startswith("-"):
        negativo, s = True, s[1:]
    elif s.startswith("+"):
        s = s[1:]

    if not s or not re.fullmatch(r"\d[\d.,]*", s) or not s[-1].isdigit():
        raise ErroExtrato(f"valor monetário inválido: '{texto}'")

    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):  # 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:  # 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        if s.count(",") > 1:
            raise ErroExtrato(f"valor monetário inválido: '{texto}'")
        s = s.replace(",", ".")
    elif "." in s:
        partes = s.split(".")
        # "1.234" e "1.234.567" são milhares no padrão brasileiro.
        if len(partes) > 2 or len(partes[-1]) == 3:
            s = s.replace(".", "")

    try:
        valor = Decimal(s)
    except InvalidOperation:  # pragma: no cover - protegido pela regex acima
        raise ErroExtrato(f"valor monetário inválido: '{texto}'") from None
    return -valor if negativo else valor


def parse_data(texto: str) -> date:
    """Converte ``dd/mm/aaaa`` ou ``aaaa-mm-dd`` (e variações) em ``date``."""
    s = str(texto).strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        s = s[:10]
    s = s.split(" ")[0] if s else s  # descarta hora, se houver
    for formato in FORMATOS_DATA:
        try:
            return datetime.strptime(s, formato).date()
        except ValueError:
            continue
    raise ErroExtrato(f"data inválida: '{texto}' (use dd/mm/aaaa ou aaaa-mm-dd)")


# --------------------------------------------------------------------------- #
# Encoding e delimitador
# --------------------------------------------------------------------------- #

def decodificar(dados: bytes, encoding: Optional[str] = None) -> Tuple[str, str]:
    """Decodifica bytes tentando utf-8-sig, utf-8 e, por fim, latin-1."""
    if encoding:
        try:
            return dados.decode(encoding), encoding
        except LookupError:
            raise ErroExtrato(f"encoding desconhecido: '{encoding}'") from None
        except UnicodeDecodeError:
            raise ErroExtrato(
                f"o arquivo não pôde ser lido como '{encoding}'. "
                "Tente omitir --encoding para detecção automática."
            ) from None
    if dados.startswith(codecs.BOM_UTF8):
        try:
            return dados.decode("utf-8-sig"), "utf-8-sig"
        except UnicodeDecodeError:
            pass
    try:
        return dados.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return dados.decode("latin-1"), "latin-1"


def detectar_delimitador(texto: str) -> str:
    """Detecta ``;``, ``,`` ou TAB com ``csv.Sniffer`` e, se falhar, por contagem."""
    linhas = [l for l in texto.splitlines() if l.strip()][:50]
    amostra = "\n".join(linhas)
    try:
        return csv.Sniffer().sniff(amostra, delimiters="".join(DELIMITADORES)).delimiter
    except csv.Error:
        contagens = {d: amostra.count(d) for d in DELIMITADORES}
        melhor = max(contagens, key=lambda d: contagens[d])
        return melhor if contagens[melhor] else ";"


# --------------------------------------------------------------------------- #
# Leitura do CSV
# --------------------------------------------------------------------------- #

def _normalizar(texto: str) -> str:
    s = unicodedata.normalize("NFKD", str(texto))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = s.replace("r$", " ")
    s = re.sub(r"\(.*?\)", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _eh_resumo(texto: str) -> bool:
    return _normalizar(texto).startswith(_PREFIXOS_RESUMO)


def _mapear_colunas(cabecalho: List[str], perfil: Perfil) -> Optional[Dict[str, Optional[int]]]:
    normalizados = [_normalizar(c) for c in cabecalho]

    def achar(campo: str) -> Optional[int]:
        for nome in perfil.get(campo) or []:  # type: ignore[union-attr]
            alvo = _normalizar(nome)
            if alvo in normalizados:
                return normalizados.index(alvo)
        return None

    indices = {campo: achar(campo) for campo in ("data", "descricao", "valor", "credito", "debito")}
    if indices["data"] is None or indices["descricao"] is None:
        return None
    if indices["valor"] is not None:
        indices["credito"] = indices["debito"] = None
    elif indices["credito"] is None and indices["debito"] is None:
        return None
    return indices


def _localizar_cabecalho(
    linhas: List[Tuple[int, List[str]]], perfil: Perfil
) -> Optional[Tuple[int, Dict[str, Optional[int]]]]:
    for posicao, (_, celulas) in enumerate(linhas[:50]):
        indices = _mapear_colunas(celulas, perfil)
        if indices:
            return posicao, indices
    return None


def _ler_linhas(texto: str, delimitador: str) -> List[Tuple[int, List[str]]]:
    leitor = csv.reader(io.StringIO(texto), delimiter=delimitador)
    try:
        return [(leitor.line_num, [c.strip() for c in linha]) for linha in leitor]
    except csv.Error as exc:
        raise ErroExtrato(f"CSV malformado na linha {leitor.line_num}: {exc}") from None


def ler_csv_texto(
    texto: str,
    perfil: Union[str, Perfil] = "generico",
    *,
    delimitador: Optional[str] = None,
    encoding: str = "utf-8",
) -> Extrato:
    """Interpreta o conteúdo de um CSV já decodificado."""
    perfil_dict = obter_perfil(perfil) if isinstance(perfil, str) else perfil
    if not texto.strip():
        raise ErroExtrato("o arquivo está vazio.")

    if delimitador:
        candidatos = [delimitador]
    else:
        detectado = detectar_delimitador(texto)
        candidatos = [detectado] + [d for d in DELIMITADORES if d != detectado]

    for delim in candidatos:
        linhas = _ler_linhas(texto, delim)
        achado = _localizar_cabecalho(linhas, perfil_dict)
        if achado:
            break
    else:
        primeira = next((c for _, c in _ler_linhas(texto, candidatos[0]) if any(c)), [])
        raise ErroExtrato(
            "não encontrei o cabeçalho do extrato.\n"
            f"  Colunas procuradas -> {'; '.join(nomes_esperados(perfil_dict))}\n"
            f"  Primeira linha do arquivo -> {primeira}\n"
            "  Dica: escolha outro --perfil ou informe as colunas com "
            "--col-data, --col-descricao e --col-valor (ou --col-credito/--col-debito)."
        )

    posicao, idx = achado
    extrato = Extrato(delimitador=delim, encoding=encoding)

    def celula(celulas: List[str], campo: str) -> str:
        i = idx[campo]
        return celulas[i] if i is not None and i < len(celulas) else ""

    for numero, celulas in linhas[posicao + 1:]:
        if not any(celulas):
            continue
        texto_data = celula(celulas, "data")
        descricao = " ".join(celula(celulas, "descricao").split())
        if not texto_data or _eh_resumo(texto_data) or _eh_resumo(descricao):
            extrato.linhas_ignoradas += 1
            continue
        try:
            data = parse_data(texto_data)
            if idx["valor"] is not None:
                valor = parse_valor(celula(celulas, "valor"))
            else:
                credito = parse_valor(celula(celulas, "credito"))
                debito = parse_valor(celula(celulas, "debito"))
                if credito is None and debito is None:
                    valor = None
                else:
                    valor = abs(credito or Decimal("0")) - abs(debito or Decimal("0"))
        except ErroExtrato as exc:
            raise ErroExtrato(f"linha {numero}: {exc}") from None

        if valor is None or valor == 0:
            extrato.linhas_ignoradas += 1
            continue
        extrato.lancamentos.append(Lancamento(data, descricao, valor))

    return extrato


def ler_csv(
    caminho: Union[str, Path],
    perfil: Union[str, Perfil] = "generico",
    *,
    delimitador: Optional[str] = None,
    encoding: Optional[str] = None,
) -> Extrato:
    """Lê um arquivo CSV de extrato e devolve um :class:`Extrato`."""
    caminho = Path(caminho)
    if caminho.is_dir():
        raise ErroExtrato(f"o caminho informado é uma pasta, não um arquivo: {caminho}")
    try:
        dados = caminho.read_bytes()
    except FileNotFoundError:
        raise ErroExtrato(f"arquivo não encontrado: {caminho}") from None
    except PermissionError:
        raise ErroExtrato(f"sem permissão para ler o arquivo: {caminho}") from None
    texto, encoding_usado = decodificar(dados, encoding)
    return ler_csv_texto(texto, perfil, delimitador=delimitador, encoding=encoding_usado)
