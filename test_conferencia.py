"""Testes com planilhas de exemplo geradas na hora.

Rodar: python -m unittest test_conferencia -v
"""

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from openpyxl import Workbook, load_workbook

import conferencia as c

LOJAS_TXT = """20-256 LOJA MOOCA (SP)
20-1000 LOJA CENTRO (RJ)

20-050
20-073 LOJA PINHEIROS (SP)
"""

CABECALHO_PEDIDO = ["TIPO PEDIDO", "PRODUTO", "QTD.VEN", "PRC.VEN", "TP.OPER", "TES", "CLIENTE", "LOJA",
                    "TABELA", "COND.PG", "VENDEDOR", "ITEM CONTA", "C.CUSTO", "PED.CLIENTE"]
MODELO_REAL = Path(__file__).resolve().parent / c.NOME_MODELO


def criar_planilha(caminho: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Vendas"
    # A1 não é loja; B1 e E1 repetem 20-256 (duplicada); D1 é desconhecida.
    ws.append(["Data", "  20-256 loja mooca ", "LOJA 20-1000 CENTRO", "20-999 LOJA X", "20-256", None, "Total"])
    ws.append(["linha 2 deve ser ignorada", "20-073", "20-073"])
    ws2 = wb.create_sheet("Extra")
    ws2.append([None, "20-050"])
    wb.save(caminho)


def criar_pedido(caminho: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.append(["EAN", "COD_PP", "COD_ME", "PRODUTO", "20-1000 CENTRO", "20-256 MOOCA", "20-999 X"])
    ws.append(["111", "A1T", 101, "Serum", 0, "ME", 1])           # 20-999 não está no lojas.txt
    ws.append(["222", "B2T", 102, "Creme", 1, " me ", "ME"])
    ws.append(["333", "C3T", 103, "Batom", "X", "Sem estoque", 0])
    ws.append(["444", "D4T", 104, "Base", "1", 1.0, None])
    wb.save(caminho)


def criar_modelo(caminho: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "PEDIDO"
    ws.append(CABECALHO_PEDIDO)
    ws["D2"].number_format = "0.00"   # célula vazia com estilo, como no modelo real
    ws.auto_filter.ref = "A1:X3"
    wb.create_sheet("TIPO DE PEDIDO")["A1"] = "TRANSFERENCIA ME"
    wb.save(caminho)


ESPERADO = [
    ("TRANSFERENCIA TESTER 18 D", "D4T", 1, None, None, None, "FIL018", None, None, None, None, None, None, "20-256"),
    ("TRANSFERENCIA ME D", 101, "ME", None, None, None, "FIL018", None, None, None, None, None, None, "20-256"),
    ("TRANSFERENCIA ME D", 102, "ME", None, None, None, "FIL018", None, None, None, None, None, None, "20-256"),
    ("TRANSFERENCIA TESTER 18 D", "B2T", 1, None, None, None, "FIL018", None, None, None, None, None, None, "20-1000"),
    ("TRANSFERENCIA TESTER 18 D", "D4T", 1, None, None, None, "FIL018", None, None, None, None, None, None, "20-1000"),
]


class TesteConferencia(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.lojas = self.pasta / "lojas.txt"
        self.lojas.write_text(LOJAS_TXT, encoding="utf-8")
        self.planilha = self.pasta / "Pedido_Teste_exemplo.xlsx"
        criar_planilha(self.planilha)
        self.pedido = self.pasta / "Pedido_Drunk Elephant_ teste outubro.xlsx"
        criar_pedido(self.pedido)
        self.modelo = self.pasta / c.NOME_MODELO
        criar_modelo(self.modelo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_conferencia_das_lojas(self):
        destino, r = c.processar(self.planilha, self.lojas, self.modelo)

        self.assertEqual(destino.name, "PLANILHA DE PEDIDOS - novo.xlsx")
        codigos = [r.lojas[k].codigo for k in r.encontradas]
        self.assertEqual(codigos, ["20-256", "20-1000"])  # ordem do lojas.txt
        dup = r.duplicadas
        self.assertEqual(list(dup), [(20, 256)])
        self.assertEqual([o.celula for o in dup[(20, 256)]], ["B1", "E1"])
        # 20-073 só aparece na linha 2; 20-050 só na aba "Extra", que não é lida (só a 1ª aba com lojas).
        self.assertEqual([l.codigo for l in r.faltando], ["20-050", "20-073"])
        self.assertEqual(r.aba, "Vendas")
        self.assertEqual(r.abas_ignoradas, ["Extra"])
        self.assertEqual([o.valor for o in r.nao_reconhecidas], ["20-999 LOJA X"])
        self.assertEqual(r.pedidos, [])

        # A planilha original não foi alterada.
        self.assertEqual(load_workbook(self.planilha)["Vendas"]["A2"].value, "linha 2 deve ser ignorada")

    def test_pedidos_so_1_e_me(self):
        _, r = c.processar(self.pedido, self.lojas, self.modelo)
        itens = [(r.lojas[it.chave].codigo, it.cod_pp, it.cod_me, it.tipo) for it in r.pedidos]
        self.assertEqual(itens, [
            ("20-256", "D4T", 104, "1"),
            ("20-256", "A1T", 101, "ME"),
            ("20-256", "B2T", 102, "ME"),
            ("20-1000", "B2T", 102, "1"),
            ("20-1000", "D4T", 104, "1"),
        ])

    def test_planilha_de_pedidos_preenchida(self):
        destino, _ = c.processar(self.pedido, self.lojas, self.modelo)

        wb = load_workbook(destino)
        self.assertEqual(wb.sheetnames, ["PEDIDO", "TIPO DE PEDIDO"])
        ws = wb["PEDIDO"]
        linhas = list(ws.iter_rows(max_col=14, values_only=True))
        self.assertEqual(list(linhas[0]), CABECALHO_PEDIDO)
        self.assertEqual(linhas[1:], ESPERADO)
        self.assertEqual([ws.cell(row=n, column=24).value for n in range(2, 7)], ["NÃO"] * 5)  # X = DESCONTO
        msg = [ws.cell(row=n, column=17).value for n in range(1, 7)]
        self.assertEqual(msg, [
            None,  # cabeçalho do modelo de teste só vai até a coluna N
            "20-256 TESTER SEPHORA Drunk Elephant",
            "20-256 TRANSFORMAR TESTER SEPHORA Drunk Elephant",
            "20-256 TRANSFORMAR TESTER SEPHORA Drunk Elephant",
            "20-1000 TESTER SEPHORA Drunk Elephant",
            "20-1000 TESTER SEPHORA Drunk Elephant",
        ])
        self.assertEqual(ws["D2"].number_format, "0.00")   # estilo do modelo mantido
        self.assertEqual(ws.auto_filter.ref, "A1:X6")      # filtro cobre as linhas novas
        self.assertEqual(wb["TIPO DE PEDIDO"]["A1"].value, "TRANSFERENCIA ME")

        # Só a aba PEDIDO e o workbook.xml mudam; o resto é cópia byte a byte do modelo.
        with zipfile.ZipFile(self.modelo) as a, zipfile.ZipFile(destino) as b:
            self.assertEqual(a.namelist(), b.namelist())
            mudou = [n for n in a.namelist() if a.read(n) != b.read(n)]
        self.assertIn("xl/worksheets/sheet1.xml", mudou)
        self.assertLessEqual(set(mudou), {"xl/workbook.xml", "xl/worksheets/sheet1.xml"})

    @unittest.skipUnless(MODELO_REAL.is_file(), "modelo real não está na pasta")
    def test_modelo_real_mantem_listas_suspensas(self):
        destino, _ = c.processar(self.pedido, self.lojas, MODELO_REAL)
        with zipfile.ZipFile(destino) as z:
            self.assertIn(b"x14:dataValidation ", z.read("xl/worksheets/sheet1.xml"))
        ws = load_workbook(destino)["PEDIDO"]
        self.assertEqual(list(ws.iter_rows(min_row=2, max_row=6, max_col=14, values_only=True)), ESPERADO)

    def test_marca_pelo_nome(self):
        self.assertEqual(c.extrair_marca(Path("Pedido_NARS_2026-09-04..2026-10-03.xlsx")), "NARS")
        self.assertEqual(c.extrair_marca(Path("Pedido_Drunk Elephant_ teste outubro - sem formulas.xlsx")),
                         "Drunk Elephant")
        self.assertEqual(c.extrair_marca(Path("pedido_Shiseido_x.xlsx")), "Shiseido")
        # Basta começar com Pedido_MARCA: o que vem depois é opcional.
        self.assertEqual(c.extrair_marca("Pedido_NARS.xlsx"), "NARS")
        self.assertEqual(c.extrair_marca("Pedido_Drunk Elephant.xlsx"), "Drunk Elephant")
        self.assertEqual(c.extrair_marca("Pedido_Shiseido (1).xlsx"), "Shiseido")
        self.assertEqual(c.extrair_marca("Pedido_NARS_.xlsx"), "NARS")
        for ruim in ("PLANILHA DE PEDIDOS.xlsx", "Pedido_.xlsx", "Pedido__x.xlsx", "Pedido_ (2).xlsx"):
            with self.assertRaises(c.ErroConferencia, msg=ruim):
                c.extrair_marca(Path(ruim))

    def test_pasta_de_destino(self):
        pasta = self.pasta / "saida"
        pasta.mkdir()
        etapas = []
        destino, _ = c.processar(self.pedido, self.lojas, self.modelo, pasta_saida=pasta, progresso=etapas.append)
        self.assertEqual(destino, pasta / c.NOME_SAIDA)
        self.assertTrue(destino.exists())
        self.assertEqual(len(etapas), 5)  # a interface usa esse total para a barra de progresso
        with self.assertRaises(c.ErroConferencia):
            c.processar(self.pedido, self.lojas, self.modelo, pasta_saida=self.pasta / "nao_existe")

    def test_agrupar_lojas_na_ordem_da_lista(self):
        lojas = c.ler_lojas_texto("20-256\n20-058\n20-1000\n20-050\n20-053\n20-054\n20-056\n20-057")
        chaves = [(20, 1000), (20, 50), (20, 256), (20, 50), (20, 53), (20, 54), (20, 56), (20, 57), (20, 58)]
        self.assertEqual(c.agrupar_lojas(chaves, lojas), [
            [(20, 256), (20, 58), (20, 1000), (20, 50), (20, 53), (20, 54), (20, 56)],
            [(20, 57)],
        ])

    def test_pedido_sai_na_ordem_da_lista(self):
        # 20-1000 vem antes de 20-256 na lista: tem que sair primeiro, mesmo sendo maior.
        self.lojas.write_text("20-1000 LOJA CENTRO (RJ)\n20-256 LOJA MOOCA (SP)\n", encoding="utf-8")
        destino, r = c.processar(self.pedido, self.lojas, self.modelo)
        ws = load_workbook(destino)["PEDIDO"]
        lojas = [row[13] for row in ws.iter_rows(min_row=2, max_col=14, values_only=True)]
        self.assertEqual(lojas, ["20-1000", "20-1000", "20-256", "20-256", "20-256"])
        self.assertEqual([r.lojas[k].codigo for k in r.encontradas], ["20-1000", "20-256"])

    def test_ordenar_lojas_texto(self):
        texto = "20-1000 CENTRO\n\n 20-256 MOOCA \nlixo\n20-050\n20-256 OUTRA"
        self.assertEqual(c.ordenar_lojas_texto(texto),
                         "20-050\n20-256 MOOCA\n20-256 OUTRA\n20-1000 CENTRO\nlixo")

    def test_lote_divide_em_grupos_de_7(self):
        codigos = ["20-050", "20-053", "20-054", "20-056", "20-057", "20-058", "20-059", "20-070", "20-1000"]
        self.lojas.write_text("\n".join(codigos), encoding="utf-8")
        # Ordem embaralhada no cabeçalho; o lote tem que ordenar numericamente.
        cabecalho = ["COD_PP", "COD_ME", "20-1000 X", "20-059 X", "20-050 X", "20-070 X",
                     "20-053 X", "20-054 X", "20-056 X", "20-057 X", "20-058 X"]
        planilhas = []
        for marca, valor in (("NARS", 1), ("Shiseido", "ME")):
            arq = self.pasta / f"Pedido_{marca}_teste.xlsx"
            wb = Workbook()
            wb.active.append(cabecalho)
            wb.active.append([f"{marca}-PP", f"{marca}-ME"] + [valor] * 9)
            wb.save(arq)
            planilhas.append(arq)
        saida = self.pasta / "saida"
        saida.mkdir()

        r = c.processar_lote(planilhas, self.lojas, self.modelo, pasta_saida=saida)

        self.assertEqual([a.destino.name for a in r.arquivos],
                         ["PLANILHA DE PEDIDOS - (1).xlsx", "PLANILHA DE PEDIDOS - (2).xlsx"])
        self.assertEqual([l.codigo for l in r.arquivos[0].lojas], codigos[:7])
        self.assertEqual([l.codigo for l in r.arquivos[1].lojas], ["20-070", "20-1000"])

        ws = load_workbook(saida / "PLANILHA DE PEDIDOS - (2).xlsx")["PEDIDO"]
        linhas = [(row[0], row[1], row[2], row[13], row[16])
                  for row in ws.iter_rows(min_row=2, max_col=17, values_only=True)]
        # Cada loja traz os pedidos das duas planilhas, na ordem em que foram anexadas.
        self.assertEqual(linhas, [
            ("TRANSFERENCIA TESTER 18 N", "NARS-PP", 1, "20-070", "20-070 TESTER SEPHORA NARS"),
            ("TRANSFERENCIA ME S", "Shiseido-ME", "ME", "20-070", "20-070 TRANSFORMAR TESTER SEPHORA Shiseido"),
            ("TRANSFERENCIA TESTER 18 N", "NARS-PP", 1, "20-1000", "20-1000 TESTER SEPHORA NARS"),
            ("TRANSFERENCIA ME S", "Shiseido-ME", "ME", "20-1000", "20-1000 TRANSFORMAR TESTER SEPHORA Shiseido"),
        ])
        self.assertEqual(len(r.arquivos[0].itens), 14)  # 7 lojas × 2 planilhas

    def test_lote_erro_diz_qual_planilha(self):
        ruim = self.pasta / "sem_padrao.xlsx"
        criar_pedido(ruim)
        with self.assertRaises(c.ErroConferencia) as ctx:
            c.processar_lote([self.pedido, ruim], self.lojas, self.modelo)
        self.assertIn("sem_padrao.xlsx", str(ctx.exception))

    def test_ped_cliente_ganha_sufixo_a_cada_99_msg_nota(self):
        lojas = c.ler_lojas(self.lojas)
        tester = [c.ItemPedido((20, 50), "", "PP", "ME", "1", "NARS") for _ in range(250)]
        me = [c.ItemPedido((20, 50), "", "PP", "ME", "ME", "NARS") for _ in range(5)]
        outra_marca = [c.ItemPedido((20, 50), "", "PP", "ME", "1", "Shiseido") for _ in range(3)]
        linhas = c.linhas_do_pedido(tester + me + outra_marca, lojas)

        ped = [l["N"] for l in linhas]
        self.assertEqual(ped[:250], ["20-050"] * 99 + ["20-0501"] * 99 + ["20-0502"] * 52)
        # Cada MSG NOTA conta separado: ME e outra marca começam do zero.
        self.assertEqual(ped[250:], ["20-050"] * 8)
        # A MSG NOTA não muda.
        self.assertEqual({l["Q"] for l in linhas[:250]}, {"20-050 TESTER SEPHORA NARS"})

    def test_tipo_pedido_termina_com_espaco_e_inicial_da_marca(self):
        lojas = c.ler_lojas(self.lojas)
        itens = [c.ItemPedido((20, 50), "", "PP", "ME", t, m)
                 for t, m in (("1", "NARS"), ("ME", "Drunk Elephant"), ("1", "shiseido"))]
        self.assertEqual([l["A"] for l in c.linhas_do_pedido(itens, lojas)],
                         ["TRANSFERENCIA TESTER 18 N", "TRANSFERENCIA ME D", "TRANSFERENCIA TESTER 18 S"])

    def _criar_precos(self) -> Path:
        arq = self.pasta / "precos.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["CODIGO", "TIPO", "GRUPO", "DESCRICAO", "U.M.", "FILIAL", "ARMAZEM", "SALDO",
                   "EMPENHO", "DISPONIVEL", "VALOR UNITARIO", "TOTAL"])
        ws.append(["D4T", "PP", "", "", "", "", "", 0, 0, 0, 31.24, 0])
        ws.append([101, "ME", "", "", "", "", "", 0, 0, 0, 37.82123, 0])    # código numérico
        ws.append(["B2T", "PP", "", "", "", "", "", 0, 0, 0, 10, 0])
        wb.save(arq)
        return arq

    def test_ler_precos(self):
        precos = c.ler_precos(self._criar_precos())
        self.assertEqual(precos, {"D4T": 31.24, "101": 37.82123, "B2T": 10})
        with self.assertRaises(c.ErroConferencia):
            c.ler_precos(self.pasta / "nao_existe.xlsx")

    def test_preco_na_coluna_d_em_reais(self):
        destino, r = c.processar(self.pedido, self.lojas, self.modelo, planilha_precos=self._criar_precos())
        ws = load_workbook(destino)["PEDIDO"]
        self.assertEqual([ws.cell(row=n, column=4).value for n in range(2, 7)],
                         [31.24, 37.82123, None, 10, 31.24])   # 102 (ME) não está na planilha de preços
        self.assertEqual(r.sem_preco, ["102"])
        # Toda a coluna D usa o formato da D2 do modelo (moeda).
        self.assertEqual({ws.cell(row=n, column=4).number_format for n in range(2, 7)}, {"0.00"})

    def test_sem_planilha_de_precos_coluna_d_vazia(self):
        destino, r = c.processar(self.pedido, self.lojas, self.modelo)
        ws = load_workbook(destino)["PEDIDO"]
        self.assertEqual([ws.cell(row=n, column=4).value for n in range(2, 7)], [None] * 5)
        self.assertEqual(r.sem_preco, [])

    def test_lote_com_tamanho_de_grupo_escolhido(self):
        r = c.processar_lote([self.pedido], self.lojas, self.modelo, tamanho_grupo=1,
                             planilha_precos=self._criar_precos())
        self.assertEqual([a.destino.name for a in r.arquivos],
                         ["PLANILHA DE PEDIDOS - (1).xlsx", "PLANILHA DE PEDIDOS - (2).xlsx"])
        self.assertEqual([[l.codigo for l in a.lojas] for a in r.arquivos], [["20-256"], ["20-1000"]])
        self.assertEqual(r.sem_preco, ["102"])
        with self.assertRaises(c.ErroConferencia):
            c.processar_lote([self.pedido], self.lojas, self.modelo, tamanho_grupo=0)

    def test_modelo_ausente(self):
        with self.assertRaises(c.ErroConferencia):
            c.processar(self.pedido, self.lojas, self.pasta / "nao_existe.xlsx")

    def test_lojas_latin1(self):
        self.lojas.write_bytes("20-256 LOJA SÃO PAULO (SP)\n".encode("latin-1"))
        self.assertEqual(c.ler_lojas(self.lojas)[(20, 256)].nome, "LOJA SÃO PAULO (SP)")

    def test_lojas_txt_ausente(self):
        with self.assertRaises(c.ErroConferencia):
            c.ler_lojas(self.pasta / "nao_existe.txt")

    def test_planilha_corrompida(self):
        ruim = self.pasta / "ruim.xlsx"
        ruim.write_bytes(b"isto nao e um xlsx")
        with self.assertRaises(c.ErroConferencia):
            c.ler_cabecalhos(ruim)

    def test_planilha_sem_linha1(self):
        vazia = self.pasta / "vazia.xlsx"
        wb = Workbook()
        wb.active["A2"] = "20-256"
        wb.save(vazia)
        with self.assertRaises(c.ErroConferencia):
            c.ler_cabecalhos(vazia)

    def test_processar_bytes_igual_ao_de_disco(self):
        destino, r_disco = c.processar(self.pedido, self.lojas, self.modelo)
        dados, r_mem = c.processar_bytes(self.pedido.name, self.pedido.read_bytes(),
                                         c.ler_lojas(self.lojas), self.modelo.read_bytes())
        self.assertEqual(dados, destino.read_bytes())
        self.assertEqual(r_mem.pedidos, r_disco.pedidos)
        self.assertEqual(r_mem.marca, "Drunk Elephant")

    @unittest.skipUnless(MODELO_REAL.is_file(), "modelo real não está na pasta")
    def test_bytes_com_modelo_real_mantem_listas_suspensas(self):
        dados, _ = c.processar_bytes(self.pedido.name, self.pedido.read_bytes(),
                                     c.ler_lojas(self.lojas), MODELO_REAL.read_bytes())
        with zipfile.ZipFile(io.BytesIO(dados)) as z:
            self.assertIn("x14:dataValidation", z.read("xl/worksheets/sheet1.xml").decode())

    def test_lote_bytes(self):
        r = c.processar_lote_bytes([(self.pedido.name, self.pedido.read_bytes())],
                                   c.ler_lojas(self.lojas), self.modelo.read_bytes(), tamanho_grupo=1)
        self.assertEqual([a.nome for a in r.arquivos],
                         ["PLANILHA DE PEDIDOS - (1).xlsx", "PLANILHA DE PEDIDOS - (2).xlsx"])
        self.assertTrue(all(a.dados.startswith(b"PK") and a.destino is None for a in r.arquivos))
        self.assertEqual(r.planilhas[0][0], self.pedido.name)

    def test_ler_lojas_texto_e_decodificar(self):
        texto = c.decodificar_texto("\ufeff20-256 LOJA\r\n20-073 São Paulo\r\n".encode("utf-8"))
        self.assertEqual([l.codigo for l in c.ler_lojas_texto(texto).values()], ["20-256", "20-073"])
        self.assertEqual(c.decodificar_texto("20-073 São".encode("latin-1")), "20-073 São")
        with self.assertRaises(c.ErroConferencia):
            c.ler_lojas_texto("sem lojas aqui")

    @unittest.skipUnless(MODELO_REAL.is_file(), "modelo real não está na pasta")
    def test_validar_modelo(self):
        c.validar_modelo(MODELO_REAL.read_bytes())
        with self.assertRaises(c.ErroConferencia):
            c.validar_modelo(b"nao e zip")
        sem_pedido = self.pasta / "x.xlsx"
        criar_pedido(sem_pedido)  # aba "Sheet", sem PEDIDO
        with self.assertRaises(c.ErroConferencia):
            c.validar_modelo(sem_pedido.read_bytes())

    def test_planilha_bytes_corrompida(self):
        with self.assertRaises(c.ErroConferencia):
            c.processar_bytes("Pedido_NARS_x.xlsx", b"nao e zip", c.ler_lojas(self.lojas), self.modelo.read_bytes())


class TesteQuantidades(unittest.TestCase):
    def test_aceita_1_a_10_e_me_a_10me(self):
        casos = {
            1: ("1", 1), 4: ("1", 4), 10: ("1", 10), 4.0: ("1", 4), "4": ("1", 4), " 10 ": ("1", 10),
            "ME": ("ME", "ME"), " me ": ("ME", "ME"), "4ME": ("ME", "4ME"), "4 me": ("ME", "4ME"),
            "10ME": ("ME", "10ME"), "1ME": ("ME", "1ME"),
        }
        for valor, esperado in casos.items():
            with self.subTest(valor=valor):
                self.assertEqual(c.tipo_pedido(valor), esperado)

    def test_ignora_fora_da_faixa(self):
        for valor in (0, 11, 4.5, -1, "0", "11", "11ME", "0ME", "X", "", "MEE", "4X", True, None):
            with self.subTest(valor=valor):
                self.assertIsNone(c.tipo_pedido(valor))

    def test_quantidade_vai_na_coluna_c(self):
        lojas = {(20, 50): c.Loja("20-050", "")}
        itens = [c.ItemPedido((20, 50), "", "PP", "CME", t, "NARS", q)
                 for t, q in (("1", 4), ("ME", "4ME"), ("1", None), ("ME", None))]
        linhas = c.linhas_do_pedido(itens, lojas)
        self.assertEqual([l["C"] for l in linhas], [4, "4ME", 1, "ME"])
        self.assertEqual([l["B"] for l in linhas], ["PP", "CME", "PP", "CME"])
        self.assertEqual(linhas[1]["A"], "TRANSFERENCIA ME N")


class TesteLinhasSemCodigo(unittest.TestCase):
    """Linhas de total (sem PRODUTO, COD_PP e COD_ME) e pedidos sem o código do tipo pedido."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.lojas = self.pasta / c.NOME_LOJAS_TXT
        self.lojas.write_text("20-050\n20-073\n", encoding="utf-8")
        self.modelo = self.pasta / c.NOME_MODELO
        criar_modelo(self.modelo)
        self.pedido = self.pasta / "Pedido_SHISEIDO_teste.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["COD_PP", "COD_ME", "PRODUTO", "20-050 A", "20-073 B"])
        ws.append(["PP1", "ME1", "Serum", 1, "ME"])
        ws.append([None, "ME2", "Creme", 1, "ME"])         # tester sem COD_PP: não gera; ME gera
        ws.append(["PP3", None, "Base", "4ME", 1])          # ME sem COD_ME: não gera; tester gera
        ws.append([None, None, None, 8, 3])                 # linha de total: ignorada sem aviso
        ws.append([None, None, "  ", 1, 1])                 # PRODUTO só com espaços conta como vazio
        wb.save(self.pedido)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ignora_linha_de_total_e_pedido_sem_codigo(self):
        _, r = c.processar(self.pedido, self.lojas, self.modelo)
        itens = [(r.lojas[it.chave].codigo, codigo, it.quantidade)
                 for it in r.pedidos for codigo in [c.codigo_produto(it)]]
        self.assertEqual(itens, [
            ("20-050", "PP1", 1),
            ("20-073", "PP3", 1),
            ("20-073", "ME1", "ME"),
            ("20-073", "ME2", "ME"),
        ])

    def test_avisa_pedido_sem_codigo(self):
        _, r = c.processar(self.pedido, self.lojas, self.modelo)
        self.assertEqual(r.sem_codigo, ["Creme (SHISEIDO, tester)", "Base (SHISEIDO, ME)"])

    def test_bytes_e_lote_avisam_pedido_sem_codigo(self):
        dados = self.pedido.read_bytes()
        lojas = c.ler_lojas(self.lojas)
        modelo = self.modelo.read_bytes()
        _, r = c.processar_bytes(self.pedido.name, dados, lojas, modelo)
        self.assertEqual(r.sem_codigo, ["Creme (SHISEIDO, tester)", "Base (SHISEIDO, ME)"])
        lote = c.processar_lote_bytes([(self.pedido.name, dados)], lojas, modelo)
        self.assertEqual(lote.sem_codigo, ["Creme (SHISEIDO, tester)", "Base (SHISEIDO, ME)"])
        self.assertEqual(sum(len(a.itens) for a in lote.arquivos), 4)


class TestePrimeiraAbaComLojas(unittest.TestCase):
    """Planilha com várias abas de pedido (ex.: "Com alteração" e "TESTER"): só a primeira com lojas vale."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.lojas = self.pasta / c.NOME_LOJAS_TXT
        self.lojas.write_text("20-050\n20-073\n", encoding="utf-8")
        self.modelo = self.pasta / c.NOME_MODELO
        criar_modelo(self.modelo)
        self.pedido = self.pasta / "Pedido_SHISEIDO_teste.xlsx"
        wb = Workbook()
        wb.active.title = "RESUMO"
        wb.active.append([None, None])                       # sem lojas no cabeçalho: pulada
        wb.active.append(["Rótulos", "Total"])
        alt = wb.create_sheet("Com alteração")
        alt.append(["COD_PP", "COD_ME", "PRODUTO", "20-050 A", "20-073 B"])
        alt.append(["PP1", "ME1", "Serum", 1, "ME"])
        tester = wb.create_sheet("TESTER")
        tester.append(["COD_PP", "COD_ME", "PRODUTO", "20-050 A", "20-073 B"])
        tester.append(["PP1", "ME1", "Serum", 1, "ME"])        # repetido: não pode entrar de novo
        tester.append(["PP2", "ME2", "Creme", 1, 1])
        wb.save(self.pedido)

    def tearDown(self):
        self.tmp.cleanup()

    def test_le_so_a_primeira_aba_com_lojas(self):
        _, r = c.processar(self.pedido, self.lojas, self.modelo)
        self.assertEqual([c.codigo_produto(it) for it in r.pedidos], ["PP1", "ME1"])
        self.assertEqual(r.aba, "Com alteração")
        self.assertEqual(r.abas_ignoradas, ["TESTER"])
        self.assertEqual(r.duplicadas, {})  # as lojas da aba TESTER não contam como duplicadas

    def test_lote_le_so_a_primeira_aba_com_lojas(self):
        lote = c.processar_lote_bytes([(self.pedido.name, self.pedido.read_bytes())],
                                      c.ler_lojas(self.lojas), self.modelo.read_bytes())
        self.assertEqual(sum(len(a.itens) for a in lote.arquivos), 2)
        self.assertEqual(lote.abas_ignoradas, ["Pedido_SHISEIDO_teste.xlsx: TESTER"])


if __name__ == "__main__":
    unittest.main()
