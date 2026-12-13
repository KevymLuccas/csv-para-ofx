"""csv-para-ofx: converte extratos bancários em CSV (formato brasileiro) para OFX."""

__version__ = "0.1.0"

from .ofx import escapar, gerar_fitid, gerar_fitids, gerar_ofx, salvar_ofx  # noqa: E402
from .parser import (  # noqa: E402
    ErroExtrato,
    Extrato,
    Lancamento,
    decodificar,
    detectar_delimitador,
    ler_csv,
    ler_csv_texto,
    parse_data,
    parse_valor,
)
from .perfis import PERFIS, montar_perfil, obter_perfil  # noqa: E402

__all__ = [
    "__version__",
    "ErroExtrato",
    "Extrato",
    "Lancamento",
    "PERFIS",
    "decodificar",
    "detectar_delimitador",
    "escapar",
    "gerar_fitid",
    "gerar_fitids",
    "gerar_ofx",
    "ler_csv",
    "ler_csv_texto",
    "montar_perfil",
    "obter_perfil",
    "parse_data",
    "parse_valor",
    "salvar_ofx",
]
