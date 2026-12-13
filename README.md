# csv-para-ofx

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/) ![Testes](https://img.shields.io/badge/testes-57%20passando-2ea44f) ![Dependências](https://img.shields.io/badge/depend%C3%AAncias-nenhuma-blue) ![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)
![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

Converte extratos bancários exportados em **CSV (formato brasileiro)** para **OFX**, o formato que sistemas
contábeis, ERPs e ferramentas de conciliação sabem importar.

Biblioteca + linha de comando, **100% biblioteca padrão do Python** (sem dependências em tempo de execução).

<p align="center"><img src="docs/terminal.png" alt="csv-para-ofx rodando no terminal" width="90%"></p>

## O problema

Na conciliação contábil, muitos sistemas só aceitam importar extratos em **OFX**, enquanto o internet banking
frequentemente oferece apenas **CSV** ou planilha — principalmente para períodos antigos ou contas de
instituições menores. O resultado é digitação manual, retrabalho e erro de conciliação.

O `csv-para-ofx` lê esse CSV (com vírgula decimal, `R$`, parênteses, linhas de saldo no meio...) e gera um OFX
válido, com identificadores de transação estáveis para que a reimportação do mesmo período **não duplique
lançamentos**.

## Recursos

- **Detecção automática** de delimitador (`;`, `,` ou TAB, via `csv.Sniffer` com fallback) e de encoding
  (`utf-8`, `utf-8-sig` ou `latin-1`).
- **Valores no padrão brasileiro**: `1.234,56`, `-1.234,56`, `(1.234,56)`, `R$ 1.234,56`, `1.234,56-`,
  `1.234,56 D` / `C` — e também `1234.56`.
- **Datas** `dd/mm/aaaa`, `aaaa-mm-dd` (e variações como `dd/mm/aa` ou com hora).
- **Dois layouts de valor**: uma coluna única `Valor` (com sinal) ou colunas separadas `Crédito` / `Débito`.
- Ignora **linhas em branco, cabeçalhos de relatório e linhas de resumo** (`Saldo anterior`, `Saldo do dia`,
  `Total`...). O cabeçalho é localizado automaticamente, mesmo que o arquivo tenha linhas de título antes.
- **Perfis** de colunas e **mapeamento personalizado** pela linha de comando.
- **OFX 1.02 (SGML)** por padrão ou **OFX 2.x (XML)** com `--ofx2`; moeda `BRL`; escape de `&`, `<` e `>`.
- **FITID estável**: hash SHA-1 de data + valor + descrição + índice da ocorrência. Dois lançamentos idênticos
  no mesmo dia recebem IDs diferentes, e reconverter o mesmo arquivo gera sempre os mesmos IDs.
- Resumo ao final (quantidade, créditos, débitos, período), mensagens de erro em português e códigos de saída
  adequados para uso em scripts.

## Instalação

Requer Python 3.10 ou superior.

```bash
pip install git+https://github.com/KevymLuccas/csv-para-ofx
```

## Uso na linha de comando

```bash
csv-para-ofx extrato.csv -o extrato.ofx
```

Com dados da conta e saldo final do período:

```bash
csv-para-ofx extrato.csv -o extrato.ofx --banco 0000 --agencia 0001 --conta 12345-6 --saldo-final 6.119,02
```

Saída:

```text
OFX gerado: extrato.ofx
  Lançamentos:      13
  Período:          02/03/2026 a 28/03/2026
  Total créditos:   R$ 6.808,73
  Total débitos:    -R$ 3.189,71
  Linhas ignoradas: 2 (saldos, totais ou sem valor)
```

Experimente com o arquivo fictício incluído: [`examples/extrato_exemplo.csv`](examples/extrato_exemplo.csv)
→ [`examples/extrato_exemplo.ofx`](examples/extrato_exemplo.ofx).

### Opções principais

| Opção | Descrição |
| --- | --- |
| `-o`, `--saida` | Arquivo OFX de saída (padrão: mesmo nome do CSV com `.ofx`) |
| `-p`, `--perfil` | Layout das colunas (padrão: `generico`) |
| `--listar-perfis` | Mostra os perfis disponíveis |
| `--col-data`, `--col-descricao`, `--col-valor`, `--col-credito`, `--col-debito` | Mapeamento personalizado de colunas |
| `--delimitador` | Força `;`, `,` ou `tab` |
| `--encoding` | Força o encoding do CSV (ex.: `latin-1`) |
| `--banco`, `--agencia`, `--conta` | Dados da conta gravados no OFX (`BANKID`, `BRANCHID`, `ACCTID`) |
| `--tipo-conta` | `CHECKING` (padrão) ou `SAVINGS` |
| `--saldo-final` | Saldo final do período (`LEDGERBAL`), ex.: `1.234,56`. Para valor negativo use `--saldo-final=-150,00` |
| `--ofx2` | Gera OFX 2.x (XML, UTF-8) em vez de OFX 1.02 (SGML, CP-1252) |

### Códigos de saída

| Código | Significado |
| --- | --- |
| `0` | Conversão concluída |
| `1` | Problema no arquivo (não encontrado, cabeçalho não reconhecido, data/valor inválido, nenhum lançamento) ou falha ao gravar |
| `2` | Uso incorreto dos argumentos |

Os erros apontam a linha do problema e sugerem o que fazer, por exemplo:

```text
erro: linha 7: data inválida: '32/03/2026' (use dd/mm/aaaa ou aaaa-mm-dd)
```

## Uso como biblioteca

```python
from decimal import Decimal
from csv_para_ofx import ler_csv, gerar_ofx, salvar_ofx

extrato = ler_csv("extrato.csv", perfil="generico")

print(len(extrato.lancamentos), extrato.total_creditos, extrato.total_debitos)
for lanc in extrato.lancamentos:
    print(lanc.data, lanc.descricao, lanc.valor, lanc.tipo)

ofx = gerar_ofx(
    extrato.lancamentos,
    banco="0000",
    agencia="0001",
    conta="12345-6",
    saldo_final=Decimal("6119.02"),
)
salvar_ofx("extrato.ofx", ofx)
```

Funções utilitárias também ficam expostas: `parse_valor("(1.234,56)")` → `Decimal('-1234.56')`,
`parse_data("2026-03-05")`, `detectar_delimitador(texto)`, `gerar_fitids(lancamentos)`.

## Perfis

Perfis são dicionários simples (veja [`src/csv_para_ofx/perfis.py`](src/csv_para_ofx/perfis.py)) que listam os
nomes de coluna aceitos para cada campo. A comparação ignora maiúsculas, acentos e trechos entre parênteses —
`Valor (R$)`, `VALOR` e `valor` são equivalentes.

| Perfil | Layout esperado |
| --- | --- |
| `generico` | Detecta automaticamente valor único ou crédito/débito (padrão) |
| `valor_unico` | `Data; Descrição; Valor` — débitos negativos ou entre parênteses |
| `colunas_credito_debito` | `Data; Histórico; Crédito; Débito` — entradas e saídas separadas |
| `planilha_em_ingles` | `Date, Description, Amount` |

Se o seu arquivo usa outros nomes, informe as colunas diretamente:

```bash
csv-para-ofx movimento.csv --col-data "Dt. Mov" --col-descricao "Detalhe" --col-valor "Quantia"
csv-para-ofx movimento.csv --col-data Quando --col-descricao "O que" --col-credito Entrou --col-debito Saiu
```

Na biblioteca, o equivalente é `montar_perfil(data="Dt. Mov", descricao="Detalhe", valor="Quantia")`.

## Limitações

- O `LEDGERBAL` (saldo) não é calculado: se `--saldo-final` não for informado, é gravado como `0,00`.
- Valores como `1.234` (ponto seguido de exatamente três dígitos) são tratados como milhar, conforme o padrão
  brasileiro.
- Linhas com valor zero ou cuja descrição começa com "Saldo"/"Total" são ignoradas.
- Não lê arquivos `.xls`/`.xlsx` nem PDF — exporte a planilha como CSV antes.
- Gera extrato de conta bancária (`BANKMSGSRSV1`); fatura de cartão de crédito (`CREDITCARDMSGSRSV1`) não é
  suportada.
- O FITID depende da descrição: se o banco alterar o texto de um lançamento entre duas exportações, ele será
  visto como um lançamento novo.

## Desenvolvimento

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -e . pytest
pytest
```

## Autor

**Kevym Luccas** — Fantom Tecnologias
<https://fantomstore.com.br/kevymluccas>

## Licença

[MIT](LICENSE)
