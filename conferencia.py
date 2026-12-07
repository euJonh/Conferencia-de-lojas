"""Conferência de lojas na linha 1 de uma planilha .xlsx.

Lê a primeira aba (da esquerda para a direita) com código de loja na linha 1 da planilha
escolhida pelo usuário (as outras abas com lojas são ignoradas e listadas no resultado),
compara com a lista oficial do lojas.txt e pega as células com 1 a 10 ou ME a 10ME
abaixo de cada loja (0, X e outros valores são ignorados). Gera "PLANILHA DE PEDIDOS - novo.xlsx",
cópia idêntica do modelo "PLANILHA DE PEDIDOS.xlsx", com a aba PEDIDO preenchida:
A = TIPO PEDIDO (+ espaço e inicial da marca), B = PRODUTO (COD_PP ou COD_ME), C = QTD.VEN (valor da célula: 1 a 10, ME, 4ME...),
D = PRC.VEN (VALOR UNITARIO da planilha de preços, pelo código da coluna B),
G = CLIENTE (FIL018), N = PED.CLIENTE (código da loja), Q = MSG NOTA (código +
TESTER SEPHORA ou TRANSFORMAR TESTER SEPHORA + marca do nome Pedido_<MARCA>_...) e
X = DESCONTO (NÃO). A conferência das lojas (encontradas, duplicadas,
faltando...) aparece só na tela de resultado.

Em lote (processar_lote), várias planilhas são juntadas e divididas em arquivos
"PLANILHA DE PEDIDOS - (1).xlsx", "(2)"... com N lojas cada (padrão 7).

As lojas saem sempre na ordem em que aparecem no lojas.txt (ordenar_lojas_texto
deixa a lista do menor para o maior código, se for o caso).
"""

from __future__ import annotations

import io
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

NOME_LOJAS_TXT = "lojas.txt"
NOME_MODELO = "PLANILHA DE PEDIDOS.xlsx"
NOME_SAIDA = "PLANILHA DE PEDIDOS - novo.xlsx"

# Código de loja: NN-NNN (a parte depois do hífen pode ter 3 ou mais dígitos, ex.: 20-1000).
# Os lookarounds impedem casar pedaços de números maiores (ex.: "120-2560").
PADRAO_CODIGO = re.compile(r"(?<![\d-])(\d{2})-(\d{3,})(?![\d-])")
# Linha do lojas.txt: "20-256" ou "20-256 LOJA MOOCA (SP)".
PADRAO_LINHA_LOJAS = re.compile(r"^(\d+)-(\d+)\s*(.*)$")


class ErroConferencia(Exception):
    """Erro com mensagem amigável, pronta para exibir ao usuário."""


@dataclass
class Loja:
    codigo: str
    nome: str

    @property
    def chave(self) -> tuple[int, int]:
        return chave_codigo(self.codigo)


@dataclass
class Ocorrencia:
    aba: str
    celula: str  # ex.: "C1"
    valor: str


@dataclass
class ItemPedido:
    """Célula com 1 a 10 ou ME a 10ME abaixo de uma loja conhecida."""
    chave: tuple[int, int]
    loja: str      # texto do cabeçalho da coluna da loja
    cod_pp: object
    cod_me: object
    tipo: str      # "1" (tester: 1 a 10) ou "ME" (ME, 1ME a 10ME)
    marca: str = ""  # marca da planilha de onde o item veio (vai na MSG NOTA)
    quantidade: object = None  # QTD.VEN (coluna C): 4 ou "4ME"; None = 1 ou "ME"
    produto: object = None     # coluna PRODUTO da planilha (nome usado nos avisos)


@dataclass
class Resultado:
    lojas: dict[tuple[int, int], Loja]
    encontradas: dict[tuple[int, int], list[Ocorrencia]] = field(default_factory=dict)
    nao_reconhecidas: list[Ocorrencia] = field(default_factory=list)
    pedidos: list[ItemPedido] = field(default_factory=list)
    marca: str = ""  # do nome da planilha: Pedido_<MARCA>_...
    sem_preco: list[str] = field(default_factory=list)  # códigos sem preço na planilha de preços
    sem_codigo: list[str] = field(default_factory=list)  # pedidos não gerados por falta de COD_PP/COD_ME
    aba: str = ""  # aba lida: a primeira com código de loja no cabeçalho
    abas_ignoradas: list[str] = field(default_factory=list)  # outras abas com lojas, que não foram lidas

    @property
    def duplicadas(self) -> dict[tuple[int, int], list[Ocorrencia]]:
        return {k: v for k, v in self.encontradas.items() if len(v) > 1}

    @property
    def faltando(self) -> list[Loja]:
        return [loja for k, loja in self.lojas.items() if k not in self.encontradas]


def chave_codigo(codigo: str) -> tuple[int, int]:
    """Chave numérica para ordenar/comparar códigos: '20-256' -> (20, 256)."""
    antes, depois = codigo.strip().split("-", 1)
    return int(antes), int(depois)


def posicoes(lojas: dict[tuple[int, int], Loja]) -> dict[tuple[int, int], int]:
    """Posição de cada loja na lista (ordem do lojas.txt): é a ordem usada na saída."""
    return {chave: i for i, chave in enumerate(lojas)}


def ordenar_lojas_texto(texto: str) -> str:
    """Linhas do lojas.txt do menor para o maior código ('20-256' antes de '20-1000').

    Linhas vazias saem; linhas fora do formato ficam no fim, na ordem em que estavam."""
    validas, outras = [], []
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        m = PADRAO_LINHA_LOJAS.match(linha)
        if m:
            validas.append(((int(m.group(1)), int(m.group(2))), linha))
        else:
            outras.append(linha)
    validas.sort(key=lambda par: par[0])  # estável: códigos repetidos mantêm a ordem
    return "\n".join([linha for _, linha in validas] + outras)


def pasta_do_programa() -> Path:
    """Pasta do .exe quando empacotado, ou do script quando rodando com Python."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


# ---------------------------------------------------------------------------
# Leitura do lojas.txt
# ---------------------------------------------------------------------------

def ler_lojas(caminho: Path) -> dict[tuple[int, int], Loja]:
    if not caminho.is_file():
        raise ErroConferencia(
            f"Arquivo {NOME_LOJAS_TXT} não encontrado.\n\n"
            f"Coloque o {NOME_LOJAS_TXT} na mesma pasta do programa:\n{caminho.parent}"
        )

    return ler_lojas_texto(decodificar_texto(caminho.read_bytes()))


def decodificar_texto(dados: bytes) -> str:
    """UTF-8 (com ou sem BOM); se não for, Latin-1."""
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("latin-1")


def ler_lojas_texto(texto: str) -> dict[tuple[int, int], Loja]:
    lojas: dict[tuple[int, int], Loja] = {}
    for linha in texto.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        m = PADRAO_LINHA_LOJAS.match(linha)
        if not m:
            continue  # linha fora do formato esperado
        codigo = f"{m.group(1)}-{m.group(2)}"
        loja = Loja(codigo=codigo, nome=m.group(3).strip())
        lojas.setdefault(loja.chave, loja)

    if not lojas:
        raise ErroConferencia(
            f"Nenhuma loja válida encontrada no {NOME_LOJAS_TXT}.\n\n"
            "Formato esperado, uma por linha: 20-256 ou 20-256 LOJA MOOCA (SP)"
        )
    return lojas


# ---------------------------------------------------------------------------
# Leitura da planilha
# ---------------------------------------------------------------------------

MSG_PLANILHA_CORROMPIDA = (
    "Não foi possível ler a planilha. O arquivo pode estar corrompido "
    "ou não ser um .xlsx válido."
)


def ler_planilha(origem: Path | bytes) -> dict[str, list[tuple]]:
    """Retorna {aba: [linha1, linha2, ...]} com os valores de todas as linhas."""
    try:
        wb = load_workbook(io.BytesIO(origem) if isinstance(origem, bytes) else origem,
                           read_only=True, data_only=True)
    except PermissionError:
        raise ErroConferencia(
            "Não foi possível abrir a planilha porque ela está em uso.\n\n"
            "Feche o arquivo no Excel (ou em outro programa) e tente novamente."
        )
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError):
        raise ErroConferencia(MSG_PLANILHA_CORROMPIDA)

    try:
        return {ws.title: list(ws.iter_rows(values_only=True)) for ws in wb.worksheets}
    finally:
        wb.close()


def extrair_cabecalhos(linhas_por_aba: dict[str, list[tuple]]) -> dict[str, list[tuple[str, str]]]:
    """Retorna {aba: [(celula, valor), ...]} só com as células preenchidas da linha 1."""
    cabecalhos: dict[str, list[tuple[str, str]]] = {}
    for aba, linhas in linhas_por_aba.items():
        celulas = []
        for col, valor in enumerate(linhas[0] if linhas else (), start=1):
            valor = "" if valor is None else str(valor).strip()
            if valor:
                celulas.append((f"{get_column_letter(col)}1", valor))
        cabecalhos[aba] = celulas

    if not any(cabecalhos.values()):
        raise ErroConferencia("A planilha não tem dados na linha 1 (cabeçalho) de nenhuma aba.")
    return cabecalhos


def escolher_aba(linhas_por_aba: dict[str, list[tuple]]) -> tuple[str | None, list[str]]:
    """(aba usada, outras abas com lojas ignoradas).

    A aba usada é a primeira, da esquerda para a direita, com algum código NN-NNN na linha 1.
    Planilhas com mais de uma aba de pedido (ex.: "Com alteração" antes de "TESTER") trazem os
    mesmos produtos em cada aba; ler todas duplicaria os pedidos. Sem nenhuma aba com
    lojas, devolve (None, [])."""
    com_lojas = [aba for aba, linhas in linhas_por_aba.items()
                 if linhas and any(v is not None and PADRAO_CODIGO.search(str(v)) for v in linhas[0])]
    return (com_lojas[0], com_lojas[1:]) if com_lojas else (None, [])


def ler_cabecalhos(caminho: Path) -> dict[str, list[tuple[str, str]]]:
    return extrair_cabecalhos(ler_planilha(caminho))


# ---------------------------------------------------------------------------
# Planilha de preços (CODIGO -> VALOR UNITARIO)
# ---------------------------------------------------------------------------

COLUNA_CODIGO_PRECO = "CODIGO"            # coluna A da planilha de preços
COLUNA_VALOR_PRECO = "VALOR UNITARIO"     # coluna K da planilha de preços


def normalizar_codigo(valor) -> str:
    """Chave para casar códigos de produto: 42800352, 42800352.0 e " 42800352 " viram "42800352"."""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip().upper()


def ler_precos(caminho: Path) -> dict[str, float]:
    """{código do produto: valor unitário}. Colunas localizadas pelo nome do cabeçalho
    (CODIGO e VALOR UNITARIO); sem cabeçalho reconhecível, usa A e K."""
    if not caminho.is_file():
        raise ErroConferencia(
            f"Planilha de preços não encontrada:\n{caminho}\n\n"
            "Anexe a planilha de preços novamente em Configurações."
        )
    return _precos_das_linhas(ler_planilha(caminho))


def ler_precos_bytes(dados: bytes) -> dict[str, float]:
    return _precos_das_linhas(ler_planilha(dados))


def _precos_das_linhas(linhas_por_aba: dict[str, list[tuple]]) -> dict[str, float]:
    for linhas in linhas_por_aba.values():
        if not linhas:
            continue
        titulos = [normalizar_codigo(t) if t is not None else "" for t in linhas[0]]
        if COLUNA_CODIGO_PRECO in titulos and COLUNA_VALOR_PRECO in titulos:
            i_cod, i_val = titulos.index(COLUNA_CODIGO_PRECO), titulos.index(COLUNA_VALOR_PRECO)
            break
    else:
        linhas, i_cod, i_val = next(iter(linhas_por_aba.values())), 0, 10

    precos: dict[str, float] = {}
    for linha in linhas[1:]:
        if len(linha) <= max(i_cod, i_val) or linha[i_cod] is None:
            continue
        valor = linha[i_val]
        if isinstance(valor, (int, float)) and not isinstance(valor, bool):
            precos.setdefault(normalizar_codigo(linha[i_cod]), valor)
    if not precos:
        raise ErroConferencia(
            "Nenhum preço encontrado na planilha de preços.\n\n"
            f"Ela precisa das colunas {COLUNA_CODIGO_PRECO} (A) e {COLUNA_VALOR_PRECO} (K)."
        )
    return precos


def codigo_produto(it: ItemPedido):
    """Código que vai na coluna B: COD_PP para 1, COD_ME para ME."""
    return it.cod_pp if it.tipo == "1" else it.cod_me


def _vazio(valor) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def separar_sem_codigo(itens: list[ItemPedido]) -> tuple[list[ItemPedido], list[str]]:
    """(itens com código na coluna B, avisos dos sem código).

    Tester sem COD_PP ou ME sem COD_ME não vira linha na planilha; cada produto aparece uma
    vez no aviso, na ordem em que foi encontrado: "Creme (SHISEIDO, tester)"."""
    com_codigo, avisos = [], []
    for it in itens:
        if not _vazio(codigo_produto(it)):
            com_codigo.append(it)
            continue
        nome = str(it.produto).strip() if not _vazio(it.produto) else "produto sem nome"
        aviso = f"{nome} ({it.marca}, {'tester' if it.tipo == '1' else 'ME'})"
        if aviso not in avisos:
            avisos.append(aviso)
    return com_codigo, avisos


def codigos_sem_preco(itens: list[ItemPedido], precos: dict[str, float] | None) -> list[str]:
    if precos is None:
        return []
    faltam = {normalizar_codigo(codigo_produto(it)) for it in itens} - precos.keys()
    return sorted(faltam)


# ---------------------------------------------------------------------------
# Pedidos (células 1 a 10 e ME a 10ME abaixo de cada loja)
# ---------------------------------------------------------------------------

QUANTIDADE_MAXIMA = 10
PADRAO_PEDIDO = re.compile(r"(\d+)?\s*(ME)?")


def tipo_pedido(valor) -> tuple[str, object] | None:
    """(tipo, quantidade) quando a célula pede o produto; None para 0, X e qualquer outro valor.

    1 a 10 -> ("1", 4) (tester); ME -> ("ME", "ME"); 1ME a 10ME -> ("ME", "4ME")."""
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        if valor == int(valor) and 1 <= valor <= QUANTIDADE_MAXIMA:
            return "1", int(valor)
        return None
    if isinstance(valor, str):
        m = PADRAO_PEDIDO.fullmatch(valor.strip().upper())
        if not m or not (m.group(1) or m.group(2)):
            return None
        n = int(m.group(1)) if m.group(1) else None
        if n is not None and not 1 <= n <= QUANTIDADE_MAXIMA:
            return None
        if m.group(2):
            return "ME", f"{n}ME" if n is not None else "ME"
        return "1", n
    return None


def extrair_pedidos(lojas: dict[tuple[int, int], Loja],
                    linhas_por_aba: dict[str, list[tuple]]) -> list[ItemPedido]:
    itens: list[ItemPedido] = []
    for linhas in linhas_por_aba.values():
        if not linhas:
            continue
        cabecalho = linhas[0]

        # Colunas COD_PP e COD_ME pelo nome do cabeçalho; ausentes ficam vazias.
        idx_produto: dict[str, int] = {}
        colunas_loja: list[tuple[int, tuple[int, int], str]] = []
        for i, titulo in enumerate(cabecalho):
            if titulo is None:
                continue
            texto = str(titulo).strip()
            idx_produto.setdefault(texto.upper(), i)
            for m in PADRAO_CODIGO.finditer(texto):
                chave = (int(m.group(1)), int(m.group(2)))
                if chave in lojas:
                    colunas_loja.append((i, chave, texto))
                    break

        def pegar(linha: tuple, nome: str):
            i = idx_produto.get(nome)
            return linha[i] if i is not None and i < len(linha) else None

        for linha in linhas[1:]:
            # Linha sem PRODUTO, COD_PP e COD_ME (ex.: totais no fim da aba) não é produto.
            if all(_vazio(pegar(linha, nome)) for nome in ("PRODUTO", "COD_PP", "COD_ME")):
                continue
            for i, chave, texto_loja in colunas_loja:
                pedido = tipo_pedido(linha[i]) if i < len(linha) else None
                if pedido:
                    tipo, quantidade = pedido
                    itens.append(ItemPedido(
                        chave=chave, loja=texto_loja,
                        cod_pp=pegar(linha, "COD_PP"), cod_me=pegar(linha, "COD_ME"), tipo=tipo,
                        quantidade=quantidade, produto=pegar(linha, "PRODUTO"),
                    ))

    # Por loja (na ordem do lojas.txt), depois 1 antes de ME; dentro disso mantém a ordem da planilha.
    posicao = posicoes(lojas)
    itens.sort(key=lambda it: (posicao[it.chave], it.tipo != "1"))
    return itens


# ---------------------------------------------------------------------------
# Comparação
# ---------------------------------------------------------------------------

def comparar(lojas: dict[tuple[int, int], Loja],
             cabecalhos: dict[str, list[tuple[str, str]]]) -> Resultado:
    resultado = Resultado(lojas=lojas)

    for aba, celulas in cabecalhos.items():
        for celula, valor in celulas:
            ocorrencia = Ocorrencia(aba=aba, celula=celula, valor=valor)
            # Uma célula pode citar mais de um código; cada um conta separado.
            for m in PADRAO_CODIGO.finditer(valor):
                chave = (int(m.group(1)), int(m.group(2)))
                if chave in lojas:
                    resultado.encontradas.setdefault(chave, []).append(ocorrencia)
                elif ocorrencia not in resultado.nao_reconhecidas:
                    resultado.nao_reconhecidas.append(ocorrencia)

    posicao = posicoes(lojas)
    resultado.encontradas = dict(sorted(resultado.encontradas.items(), key=lambda kv: posicao[kv[0]]))
    return resultado


# ---------------------------------------------------------------------------
# Planilha de pedidos
# ---------------------------------------------------------------------------
# O modelo tem listas suspensas (validação de dados do Excel 2010+) que o openpyxl
# apaga ao salvar. Por isso a cópia é feita arquivo a arquivo dentro do .xlsx e só o
# XML da aba PEDIDO (e o intervalo do filtro) é editado; o resto fica idêntico ao modelo.

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

ABA_PEDIDO = "PEDIDO"
CLIENTE = "FIL018"
DESCONTO = "NÃO"
TIPO_PEDIDO = {"1": "TRANSFERENCIA TESTER 18", "ME": "TRANSFERENCIA ME"}
MSG_NOTA = {"1": "TESTER SEPHORA", "ME": "TRANSFORMAR TESTER SEPHORA"}
LIMITE_MSG_NOTA = 99  # linhas por MSG NOTA antes de o PED.CLIENTE ganhar sufixo (1, 2...)

# Nome da planilha do usuário: Pedido_<NOME DA MARCA>.xlsx ou Pedido_<NOME DA MARCA>_<resto>.xlsx
PADRAO_NOME_PLANILHA = re.compile(r"^\s*Pedido_([^_]*)", re.I)
# Sufixo de cópia que o navegador/Windows põe no nome: "Pedido_NARS (1).xlsx".
SUFIXO_COPIA = re.compile(r"\s*\(\d+\)\s*$")

PADRAO_LINHA_XML = re.compile(r'<row\b[^>]*?\br="(\d+)"[^>]*?(?:/>|>(.*?)</row>)', re.S)
PADRAO_CELULA_XML = re.compile(r'<c\b[^>]*?\br="([A-Z]+)\d+"[^>]*?(?:/>|>.*?</c>)', re.S)
PADRAO_ESTILO = re.compile(r'\bs="(\d+)"')


def extrair_marca(planilha: Path | str) -> str:
    """'Pedido_NARS_2026-09-04..2026-10-03.xlsx' ou 'Pedido_NARS.xlsx' -> 'NARS'.

    A marca vai de 'Pedido_' até o próximo '_' (ou o fim do nome). Aceita o caminho ou só o nome do arquivo.
    """
    nome = planilha if isinstance(planilha, str) else planilha.name
    m = PADRAO_NOME_PLANILHA.match(Path(nome).stem)
    marca = SUFIXO_COPIA.sub("", m.group(1)).strip() if m else ""
    if not marca:
        raise ErroConferencia(
            "Não foi possível identificar a marca pelo nome da planilha.\n\n"
            f"Nome recebido: {nome}\n"
            "Formato esperado: Pedido_NOME DA MARCA.xlsx (pode ter algo depois: Pedido_NARS_outubro.xlsx)"
        )
    return marca


def inicial_marca(marca: str) -> str:
    """Letra da marca no fim do TIPO PEDIDO: 'NARS' -> 'N', 'Shiseido' -> 'S'."""
    marca = marca.strip()
    return marca[0].upper() if marca else ""


def linhas_do_pedido(itens: list[ItemPedido], lojas: dict[tuple[int, int], Loja],
                     precos: dict[str, float] | None = None) -> list[dict[str, object]]:
    """Uma linha da aba PEDIDO por item: {coluna: valor} para A, B, C, D, G, N, Q e X.

    PRC.VEN (D) vem da planilha de preços pelo código da coluna B; sem preço, fica vazio.

    PED.CLIENTE: a cada LIMITE_MSG_NOTA linhas com a mesma MSG NOTA, o código da loja
    ganha um sufixo: linhas 1-99 "20-050", 100-198 "20-0501", 199-297 "20-0502"...
    TIPO PEDIDO (A) termina com espaço e a primeira letra da marca (N = NARS, D = Drunk,
    S = Shiseido): "TRANSFERENCIA TESTER 18 N".
    """
    linhas = []
    repeticoes: dict[str, int] = {}
    for it in itens:
        codigo = lojas[it.chave].codigo
        msg = f"{codigo} {MSG_NOTA[it.tipo]} {it.marca}"
        bloco = repeticoes.get(msg, 0) // LIMITE_MSG_NOTA
        repeticoes[msg] = repeticoes.get(msg, 0) + 1
        linhas.append({
            "A": f"{TIPO_PEDIDO[it.tipo]} {inicial_marca(it.marca)}".rstrip(),
            "B": codigo_produto(it),
            "C": it.quantidade if it.quantidade is not None else (1 if it.tipo == "1" else "ME"),
            "D": precos.get(normalizar_codigo(codigo_produto(it))) if precos else None,
            "G": CLIENTE,
            "N": f"{codigo}{bloco}" if bloco else codigo,
            "Q": msg,
            "X": DESCONTO,
        })
    return linhas


def _indice_coluna(letras: str) -> int:
    n = 0
    for ch in letras:
        n = n * 26 + ord(ch) - 64
    return n


def _xml_celula(ref: str, valor, estilo: str | None) -> str:
    s = f' s="{estilo}"' if estilo else ""
    if valor is None or valor == "":
        return f'<c r="{ref}"{s}/>'
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return f'<c r="{ref}"{s}><v>{valor}</v></c>'
    texto = escape(str(valor))
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{texto}</t></is></c>'


def _arquivo_da_aba(arquivos: dict[str, bytes], nome_aba: str) -> str:
    """Caminho dentro do .xlsx (ex.: xl/worksheets/sheet1.xml) da aba com esse nome."""
    wb = ET.fromstring(arquivos["xl/workbook.xml"])
    rid = None
    for sh in wb.iter(f"{{{NS_MAIN}}}sheet"):
        if sh.get("name", "").strip().upper() == nome_aba:
            rid = sh.get(f"{{{NS_REL}}}id")
            break
    if rid is None:
        raise ErroConferencia(f"O modelo {NOME_MODELO} não tem a aba {nome_aba}.")
    rels = ET.fromstring(arquivos["xl/_rels/workbook.xml.rels"])
    for rel in rels:
        if rel.get("Id") == rid:
            alvo = rel.get("Target", "")
            return alvo.lstrip("/") if alvo.startswith("/") else f"xl/{alvo}"
    raise ErroConferencia(f"O modelo {NOME_MODELO} está corrompido (aba {nome_aba} sem arquivo).")


def preencher_aba_xml(xml: str, linhas: list[dict[str, object]],
                      estilo_linha2: tuple[str, ...] = ()) -> tuple[str, int]:
    """Escreve as linhas a partir da linha 2 do sheetData. Retorna (xml, última linha).

    Cada célula mantém o estilo que já tinha no modelo; sem estilo, herda o da mesma
    coluna na linha 2. As colunas em `estilo_linha2` sempre usam o estilo da linha 2
    (ex.: D, para todo preço sair no formato R$ do modelo)."""
    ini = xml.index(">", xml.index("<sheetData")) + 1
    if xml[ini - 2] == "/":  # <sheetData/> vazio
        xml = xml[:ini - 2] + "></sheetData>" + xml[ini:]
        ini -= 1
    fim = xml.index("</sheetData>")

    # Linhas do modelo: {número: (tag de abertura sem o ">", {coluna: xml da célula})}
    existentes: dict[int, tuple[str, dict[str, str]]] = {}
    for m in PADRAO_LINHA_XML.finditer(xml[ini:fim]):
        tag = re.match(r"<row\b[^>]*?(?=/?>)", m.group(0)).group(0)
        celulas = {c.group(1): c.group(0) for c in PADRAO_CELULA_XML.finditer(m.group(2) or "")}
        existentes[int(m.group(1))] = (tag, celulas)

    def estilo_de(celula_xml: str | None) -> str | None:
        m = PADRAO_ESTILO.search(celula_xml.split(">", 1)[0]) if celula_xml else None
        return m.group(1) if m else None

    estilos_linha2 = {col: estilo_de(cel) for col, cel in existentes.get(2, ("", {}))[1].items()}

    for n, dados in enumerate(linhas, start=2):
        tag, celulas = existentes.get(n, (f'<row r="{n}"', {}))
        tag = re.sub(r'\sspans="[^"]*"', "", tag)  # spans é só dica; evita valor desatualizado
        for col, valor in dados.items():
            if col in estilo_linha2:
                estilo = estilos_linha2.get(col)
            else:
                estilo = estilo_de(celulas.get(col)) or estilos_linha2.get(col)
            celulas[col] = _xml_celula(f"{col}{n}", valor, estilo)
        existentes[n] = (tag, celulas)

    partes = []
    for n in sorted(existentes):
        tag, celulas = existentes[n]
        corpo = "".join(celulas[c] for c in sorted(celulas, key=_indice_coluna))
        partes.append(f"{tag}>{corpo}</row>" if corpo else f"{tag}/>")

    ultima = max([1, *existentes])
    return xml[:ini] + "".join(partes) + xml[fim:], ultima


def _ampliar_intervalo(xml: str, padrao: str, ultima: int) -> str:
    """Faz refs como A1:X277 cobrirem até a última linha preenchida (nunca diminui)."""
    return re.sub(padrao, lambda m: f"{m.group(1)}{max(int(m.group(2)), ultima)}", xml)


def validar_modelo(modelo: bytes) -> None:
    """Levanta ErroConferencia se não for um .xlsx válido com a aba PEDIDO."""
    try:
        with zipfile.ZipFile(io.BytesIO(modelo)) as zin:
            arquivos = {n: zin.read(n) for n in ("xl/workbook.xml", "xl/_rels/workbook.xml.rels")}
        _arquivo_da_aba(arquivos, ABA_PEDIDO)
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ErroConferencia(f"O modelo {NOME_MODELO} está corrompido ou não é um .xlsx válido.")


def gerar_planilha_pedidos_bytes(itens: list[ItemPedido], lojas: dict[tuple[int, int], Loja],
                                 modelo: bytes, precos: dict[str, float] | None = None) -> bytes:
    try:
        with zipfile.ZipFile(io.BytesIO(modelo)) as zin:
            infos = zin.infolist()
            arquivos = {i.filename: zin.read(i.filename) for i in infos}
    except (zipfile.BadZipFile, OSError):
        raise ErroConferencia(f"O modelo {NOME_MODELO} está corrompido ou não é um .xlsx válido.")

    aba = _arquivo_da_aba(arquivos, ABA_PEDIDO)
    xml, ultima = preencher_aba_xml(arquivos[aba].decode("utf-8"), linhas_do_pedido(itens, lojas, precos),
                                    estilo_linha2=("D",))
    xml = _ampliar_intervalo(xml, r'(<dimension ref="[A-Z]+\d+:[A-Z]+)(\d+)', ultima)
    xml = _ampliar_intervalo(xml, r'(<autoFilter ref="[A-Z]+\d+:[A-Z]+)(\d+)', ultima)
    arquivos[aba] = xml.encode("utf-8")
    # Intervalo oculto do filtro (_FilterDatabase) também precisa cobrir as linhas novas.
    wb_xml = arquivos["xl/workbook.xml"].decode("utf-8")
    wb_xml = _ampliar_intervalo(wb_xml, rf"(>{ABA_PEDIDO}!\$[A-Z]+\$\d+:\$[A-Z]+\$)(\d+)", ultima)
    arquivos["xl/workbook.xml"] = wb_xml.encode("utf-8")

    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in infos:
            zout.writestr(info, arquivos[info.filename])
    return saida.getvalue()


def _ler_modelo(modelo: Path) -> bytes:
    if not modelo.is_file():
        raise ErroConferencia(
            f"Modelo {NOME_MODELO} não encontrado.\n\n"
            f"Coloque o {NOME_MODELO} na mesma pasta do programa:\n{modelo.parent}"
        )
    try:
        return modelo.read_bytes()
    except PermissionError:
        raise ErroConferencia(f"O modelo {NOME_MODELO} está aberto em outro programa. Feche-o e tente novamente.")
    except OSError:
        raise ErroConferencia(f"O modelo {NOME_MODELO} está corrompido ou não é um .xlsx válido.")


def _gravar(destino: Path, dados: bytes) -> None:
    try:
        destino.write_bytes(dados)
    except PermissionError:
        raise ErroConferencia(
            f"Não foi possível salvar a planilha:\n{destino}\n\n"
            "Se ela estiver aberta no Excel, feche-a e tente novamente."
        )


def gerar_planilha_pedidos(itens: list[ItemPedido], lojas: dict[tuple[int, int], Loja],
                           modelo: Path, destino: Path, precos: dict[str, float] | None = None) -> None:
    dados_modelo = _ler_modelo(modelo)
    dados = gerar_planilha_pedidos_bytes(itens, lojas, dados_modelo, precos)
    _gravar(destino, dados)


def caminho_saida(planilha: Path, pasta_saida: Path | None = None) -> Path:
    """Arquivo de saída na pasta escolhida nas configurações ou, sem ela, junto da planilha."""
    return (pasta_saida or planilha.parent) / NOME_SAIDA


def _checar_pasta_saida(pasta_saida: Path | None) -> None:
    if pasta_saida is not None and not pasta_saida.is_dir():
        raise ErroConferencia(
            f"A pasta de destino não existe:\n{pasta_saida}\n\n"
            "Escolha outra pasta em Configurações."
        )


def _ler_pedido(planilha: Path | tuple[str, bytes],
                lojas: dict[tuple[int, int], Loja]) -> Resultado:
    """Conferência + itens 1/ME de uma planilha (Path, ou (nome, bytes)), com a marca do nome do arquivo."""
    nome, origem = (planilha[0], planilha[1]) if isinstance(planilha, tuple) else (planilha, planilha)
    marca = extrair_marca(nome)
    linhas_por_aba = ler_planilha(origem)
    aba, ignoradas = escolher_aba(linhas_por_aba)
    if aba is not None:
        linhas_por_aba = {aba: linhas_por_aba[aba]}
    resultado = comparar(lojas, extrair_cabecalhos(linhas_por_aba))
    resultado.marca = marca
    resultado.aba, resultado.abas_ignoradas = aba or "", ignoradas
    itens = extrair_pedidos(lojas, linhas_por_aba)
    for it in itens:
        it.marca = marca
    resultado.pedidos, resultado.sem_codigo = separar_sem_codigo(itens)
    return resultado


def processar(planilha: Path, lojas_txt: Path, modelo: Path,
              pasta_saida: Path | None = None,
              progresso: Callable[[str], None] | None = None,
              planilha_precos: Path | None = None) -> tuple[Path, Resultado]:
    """Fluxo completo. `progresso`, se informado, recebe o texto de cada etapa."""
    avisar = progresso or (lambda _texto: None)
    _checar_pasta_saida(pasta_saida)

    avisar("Identificando a marca")
    extrair_marca(planilha)  # falha cedo se o nome estiver fora do padrão
    avisar("Lendo o lojas.txt e os preços")
    lojas = ler_lojas(lojas_txt)
    precos = ler_precos(planilha_precos) if planilha_precos else None
    avisar("Lendo a planilha")
    avisar("Conferindo as lojas")
    resultado = _ler_pedido(planilha, lojas)
    avisar("Gerando a planilha de pedidos")
    destino = caminho_saida(planilha, pasta_saida)
    gerar_planilha_pedidos(resultado.pedidos, lojas, modelo, destino, precos)
    resultado.sem_preco = codigos_sem_preco(resultado.pedidos, precos)
    return destino, resultado


def processar_bytes(nome: str, dados: bytes, lojas: dict[tuple[int, int], Loja], modelo: bytes,
                    precos: dict[str, float] | None = None) -> tuple[bytes, Resultado]:
    """Fluxo completo em memória: `nome` é o nome do arquivo (de onde vem a marca)."""
    resultado = _ler_pedido((nome, dados), lojas)
    saida = gerar_planilha_pedidos_bytes(resultado.pedidos, lojas, modelo, precos)
    resultado.sem_preco = codigos_sem_preco(resultado.pedidos, precos)
    return saida, resultado


# ---------------------------------------------------------------------------
# Geração em lote
# ---------------------------------------------------------------------------
# Várias planilhas anexadas: os pedidos de todas são juntados e divididos em
# arquivos de TAMANHO_GRUPO lojas, na ordem do lojas.txt. Cada arquivo leva
# os pedidos dessas lojas vindos de todas as planilhas.

TAMANHO_GRUPO = 7


def nome_saida_lote(numero: int) -> str:
    return f"PLANILHA DE PEDIDOS - ({numero}).xlsx"


@dataclass
class ArquivoLote:
    nome: str
    lojas: list[Loja]
    itens: list[ItemPedido]
    dados: bytes = b""             # conteúdo do .xlsx (versão em memória)
    destino: Path | None = None    # onde foi salvo (versão de disco)


@dataclass
class ResultadoLote:
    planilhas: list[tuple[str, Resultado]]  # (nome do arquivo, resultado)
    arquivos: list[ArquivoLote]
    sem_preco: list[str] = field(default_factory=list)  # códigos sem preço na planilha de preços
    sem_codigo: list[str] = field(default_factory=list)  # pedidos não gerados por falta de COD_PP/COD_ME
    abas_ignoradas: list[str] = field(default_factory=list)  # "arquivo.xlsx: ABA" não lidas


def agrupar_lojas(chaves, lojas: dict[tuple[int, int], Loja],
                  tamanho: int = TAMANHO_GRUPO) -> list[list[tuple[int, int]]]:
    """Códigos na ordem do lojas.txt, divididos em grupos de `tamanho`."""
    posicao = posicoes(lojas)
    ordenadas = sorted(set(chaves), key=posicao.__getitem__)
    return [ordenadas[i:i + tamanho] for i in range(0, len(ordenadas), tamanho)]


def processar_lote_bytes(planilhas: list[tuple[str, bytes]], lojas: dict[tuple[int, int], Loja],
                         modelo: bytes, precos: dict[str, float] | None = None,
                         tamanho_grupo: int = TAMANHO_GRUPO,
                         progresso: Callable[[str, float], None] | None = None) -> ResultadoLote:
    """Lote em memória: `planilhas` são (nome do arquivo, conteúdo). `progresso`, se informado,
    recebe (texto da etapa, fração concluída de 0 a 1)."""
    avisar = progresso or (lambda _texto, _fracao: None)
    if not planilhas:
        raise ErroConferencia("Nenhuma planilha anexada.")
    if tamanho_grupo < 1:
        raise ErroConferencia("O número de lojas por arquivo precisa ser pelo menos 1.")

    lidas: list[tuple[str, Resultado]] = []
    for i, (nome, dados) in enumerate(planilhas):
        avisar(f"Lendo {nome} ({i + 1} de {len(planilhas)})", 0.6 * i / len(planilhas))
        try:
            lidas.append((nome, _ler_pedido((nome, dados), lojas)))
        except ErroConferencia as e:
            raise ErroConferencia(f"Problema na planilha {nome}:\n\n{e}") from None

    # Ordem final em cada arquivo: loja (na ordem do lojas.txt), depois a ordem em que as planilhas foram
    # anexadas, depois 1 antes de ME; dentro disso mantém a ordem da planilha.
    todos = [(ordem, it) for ordem, (_, r) in enumerate(lidas) for it in r.pedidos]
    if not todos:
        raise ErroConferencia("Nenhuma célula com 1 a 10 ou ME a 10ME foi encontrada nas planilhas anexadas.")
    posicao = posicoes(lojas)
    todos.sort(key=lambda par: (posicao[par[1].chave], par[0], par[1].tipo != "1"))

    grupos = agrupar_lojas((it.chave for _, it in todos), lojas, tamanho_grupo)
    arquivos = []
    for n, grupo in enumerate(grupos, start=1):
        avisar(f"Gerando {nome_saida_lote(n)} ({n} de {len(grupos)})", 0.6 + 0.4 * (n - 1) / len(grupos))
        do_grupo = set(grupo)
        itens = [it for _, it in todos if it.chave in do_grupo]
        dados = gerar_planilha_pedidos_bytes(itens, lojas, modelo, precos)
        arquivos.append(ArquivoLote(nome=nome_saida_lote(n), lojas=[lojas[k] for k in grupo],
                                    itens=itens, dados=dados))

    return ResultadoLote(planilhas=lidas, arquivos=arquivos,
                         sem_preco=codigos_sem_preco([it for _, it in todos], precos),
                         sem_codigo=[aviso for _, r in lidas for aviso in r.sem_codigo],
                         abas_ignoradas=[f"{nome}: {aba}" for nome, r in lidas for aba in r.abas_ignoradas])


def processar_lote(planilhas: list[Path], lojas_txt: Path, modelo: Path,
                   pasta_saida: Path | None = None,
                   progresso: Callable[[str, float], None] | None = None,
                   tamanho_grupo: int = TAMANHO_GRUPO,
                   planilha_precos: Path | None = None) -> ResultadoLote:
    """`progresso`, se informado, recebe (texto da etapa, fração concluída de 0 a 1)."""
    avisar = progresso or (lambda _texto, _fracao: None)
    if not planilhas:
        raise ErroConferencia("Nenhuma planilha anexada.")
    _checar_pasta_saida(pasta_saida)

    if tamanho_grupo < 1:
        raise ErroConferencia("O número de lojas por arquivo precisa ser pelo menos 1.")
    avisar("Lendo o lojas.txt e os preços", 0.0)
    lojas = ler_lojas(lojas_txt)
    precos = ler_precos(planilha_precos) if planilha_precos else None
    dados_modelo = _ler_modelo(modelo)

    lidas = []
    for planilha in planilhas:
        try:
            lidas.append((planilha.name, planilha.read_bytes()))
        except PermissionError:
            raise ErroConferencia(
                f"Problema na planilha {planilha.name}:\n\n"
                "Não foi possível abrir a planilha porque ela está em uso.\n\n"
                "Feche o arquivo no Excel (ou em outro programa) e tente novamente."
            ) from None
        except OSError:
            raise ErroConferencia(
                f"Problema na planilha {planilha.name}:\n\n"
                "Não foi possível ler a planilha. O arquivo pode estar corrompido "
                "ou não ser um .xlsx válido."
            ) from None
    r = processar_lote_bytes(lidas, lojas, dados_modelo, precos, tamanho_grupo, progresso)

    pasta = pasta_saida or planilhas[0].parent
    for arq in r.arquivos:
        arq.destino = pasta / arq.nome
        _gravar(arq.destino, arq.dados)
    return r


def texto_resumo(resultado: Resultado, destino: Path) -> str:
    return (
        f"Marca: {resultado.marca}\n"
        f"Lojas no {NOME_LOJAS_TXT}: {len(resultado.lojas)}\n"
        f"Encontradas: {len(resultado.encontradas)}\n"
        f"Duplicadas: {len(resultado.duplicadas)}\n"
        f"Faltando: {len(resultado.faltando)}\n"
        f"Não reconhecidas: {len(resultado.nao_reconhecidas)}\n"
        f"Pedidos com 1 a 10: {sum(it.tipo == '1' for it in resultado.pedidos)}\n"
        f"Pedidos com ME a 10ME: {sum(it.tipo == 'ME' for it in resultado.pedidos)}\n\n"
        f"Planilha salva em:\n{destino}"
    )


def main() -> None:
    from interface import iniciar  # interface gráfica fica em interface.py
    iniciar()


if __name__ == "__main__":
    main()
