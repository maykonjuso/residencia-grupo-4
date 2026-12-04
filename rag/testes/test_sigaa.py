"""Coleta no SIGAA público: oferta de turmas (#56) e pré-requisitos (#52).

Os testes não acessam a internet. As páginas vêm de testes/fixtures/sigaa/, cópias da
consulta pública de 26/11/2026 (a de turmas reduzida a oito disciplinas e sem o nome dos
docentes, que o RUmo não guarda).
"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

RAG = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAG))

from rumo_rag import config  # noqa: E402
from rumo_rag.coleta import sigaa  # noqa: E402
from rumo_rag.coleta.__main__ import main  # noqa: E402

FIX = RAG / "testes" / "fixtures" / "sigaa"
TURMAS_HTML = (FIX / "turmas_fcte_2026-2.html").read_text(encoding="utf-8")
FICHA_HTML = (FIX / "ficha_FGA0314.html").read_text(encoding="utf-8")
FORM_NOME_HTML = """
<form id="form">
  <tr><th>Nome do Componente:</th><td><input type="text" name="form:nome"></td></tr>
  <input type="submit" name="form:buscar" value="Buscar Componentes">
</form>
"""
RESULTADOS_TESTES_HTML = """
<form id="formListagemComponentes"><input type="hidden" name="javax.faces.ViewState" value="j_id6"></form>
<table class="listagem">
  <caption>Componentes Curriculares Encontrados</caption>
  <tr class="linhaPar"><td>FGA0238</td><td>TESTES DE SOFTWARE</td><td>DISCIPLINA</td><td>60h</td>
    <td><a title="Detalhes do Componente Curricular"
      onclick="jsfcljs(document.getElementById('formListagemComponentes'),{'formListagemComponentes:detalhe':'formListagemComponentes:detalhe','id':'189771','publico':'public'},'');"></a></td>
  </tr>
  <tr class="linhaImpar"><td>FGA0314</td><td>TESTES DE SOFTWARE</td><td>DISCIPLINA</td><td>60h</td>
    <td><a title="Detalhes do Componente Curricular"
      onclick="jsfcljs(document.getElementById('formListagemComponentes'),{'formListagemComponentes:detalhe2':'formListagemComponentes:detalhe2','id':'315741','publico':'public'},'');"></a></td>
  </tr>
</table>
"""


def rodar(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        codigo = main(list(args))
    return codigo, out.getvalue(), err.getvalue()


def sem_rede(*_a, **_k):
    raise AssertionError("o teste tentou acessar o SIGAA")


def software():
    grafo = json.loads((config.DADOS / "grafo_curricular.json").read_text(encoding="utf-8"))
    return next(c for c in grafo["curriculos"] if c["curriculo_id"] == "software-2024-2")


class TestTurmas(unittest.TestCase):
    def setUp(self):
        self.turmas = sigaa.ler_turmas(TURMAS_HTML)
        self.testes = [t for t in self.turmas if t["codigo"] == "FGA0314"]

    def test_le_disciplina_turma_horario_e_local(self):
        self.assertEqual([t["turma"] for t in self.testes], ["01", "02"])
        t1 = self.testes[0]
        self.assertEqual(t1["nome"], "Testes de Software")
        self.assertEqual(t1["ano_periodo"], "2026.2")
        self.assertEqual(t1["horario_sigaa"], "35M12")
        self.assertEqual(t1["aulas"], [{"dia": "terça", "inicio": "08:00", "fim": "09:50"},
                                       {"dia": "quinta", "inicio": "08:00", "fim": "09:50"}])
        self.assertEqual(t1["local"], "FCTE - I10")
        self.assertEqual(t1["salas"], ["I10"])

    def test_nao_guarda_docente_nem_vagas(self):
        for t in self.turmas:
            self.assertNotIn("docente", t)
            self.assertNotIn("vagas", json.dumps(t))
            self.assertNotIn("DOCENTE", json.dumps(t))

    def test_periodo_letivo_quando_publicado(self):
        com_periodo = [t for t in self.turmas if t["periodo_letivo"]]
        self.assertTrue(com_periodo)
        self.assertEqual(com_periodo[0]["periodo_letivo"], {"inicio": "2026-08-10", "fim": "2026-12-14"})

    def test_salas_de_local_em_texto_livre(self):
        casos = {
            "FCTE - I10": ["I10"],
            "FCTE - S2/I9": ["S2", "I9"],
            "FCTE / S8 / I3 / LAB TERMOFLUIDOS": ["S8", "I3", "LAB TERMOFLUIDOS"],
            "NIT/LDS(segunda)/I1(sexta)": ["NIT", "LDS", "I1"],
            "FCTE - Salas S4 /S4 / S10 / S10 (120 Vagas)": ["S4", "S10"],
            "FCTE - I7/I4/I4": ["I7", "I4"],
        }
        for local, esperado in casos.items():
            self.assertEqual(sigaa._salas(local), esperado, local)

    def test_nome_em_caixa_normal(self):
        self.assertEqual(sigaa.titulo("PROJETO EXTENSIONISTA EM ENGENHARIA ELETRÔNICA 2"),
                         "Projeto Extensionista em Engenharia Eletrônica 2")
        self.assertEqual(sigaa.titulo("CÁLCULO II"), "Cálculo II")

    def test_oferta_valida_pelo_schema(self):
        oferta = sigaa.montar_oferta(self.turmas, 2026, 2, "2026-11-26")
        sigaa.validar_oferta(oferta)
        oferta["turmas"][0]["aulas"][0]["dia"] = "terca"
        with self.assertRaises(Exception):
            sigaa.validar_oferta(oferta)

    def test_texto_curado_responde_que_horas_e_onde(self):
        md = sigaa.gerar_markdown(sigaa.montar_oferta(self.turmas, 2026, 2, "2026-11-26"))
        self.assertIn("FGA0314 Testes de Software — horário das aulas e sala em 2026.2: "
                      "turma 01: terça e quinta, das 08:00 às 09:50, sala I10; "
                      "turma 02: terça e quinta, das 10:00 às 11:50, sala I6. (Horário no SIGAA: 35M12, 35M34.)", md)
        self.assertIn("Coletado em 2026-11-26", md)
        self.assertIn("https://sigaa.unb.br/sigaa/public/turmas/listar.jsf", md)

    def test_texto_curado_nao_repete_fcte_em_cada_linha(self):
        # Q24 ("Quantas vagas a FCTE oferta...") caía para fora do top-5 quando cada linha
        # repetia "FCTE" e o título dizia "Oferta de turmas da FCTE".
        md = sigaa.gerar_markdown(sigaa.montar_oferta(self.turmas, 2026, 2, "2026-11-26"))
        corpo = md.split("## ", 1)[1]
        self.assertNotIn("FCTE -", corpo)
        self.assertNotIn("Oferta", md.splitlines()[0])

    def test_gravar_registra_no_catalogo_uma_vez(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp)
            catalogo = dados / "catalogo.yaml"
            catalogo.write_text("documentos:\n  - id: F58\n    arquivo: originais/F58.pdf\n", encoding="utf-8")
            oferta = sigaa.montar_oferta(self.turmas, 2026, 2, "2026-11-26")
            with mock.patch.object(config, "DADOS", dados), mock.patch.object(config, "CATALOGO", catalogo), \
                    mock.patch.object(sigaa, "TURMAS", dados / "turmas"):
                g1 = sigaa.gravar_oferta(oferta)
                oferta["fonte"]["coletado_em"] = "2026-11-27"
                g2 = sigaa.gravar_oferta(oferta)
            self.assertEqual((g1["doc_id"], g1["novo"]), ("F59", True))
            self.assertEqual((g2["doc_id"], g2["novo"]), ("F59", False))
            self.assertEqual(g2["avisos"], [])
            texto = catalogo.read_text(encoding="utf-8")
            self.assertEqual(texto.count("id: F59"), 1)
            self.assertIn("arquivo: curados/oferta_turmas_fcte_2026-2.md", texto)
            self.assertIn('data: "2026-11-27"', texto)
            self.assertIn('coletado_em: "2026-11-27"', texto)
            self.assertTrue((dados / "turmas" / "fcte_2026-2.json").exists())
            self.assertTrue((dados / "curados" / "oferta_turmas_fcte_2026-2.md").exists())
            self.assertFalse((dados / "brutos").exists())
            self.assertFalse(any(arq.suffix == ".html" for arq in g1["arquivos"]))

    def test_avisa_quando_fica_oferta_de_outro_semestre(self):
        with tempfile.TemporaryDirectory() as tmp:
            dados = Path(tmp)
            catalogo = dados / "catalogo.yaml"
            catalogo.write_text("documentos:\n  - id: F59\n    arquivo: curados/oferta_turmas_fcte_2026-2.md\n",
                                encoding="utf-8")
            oferta = sigaa.montar_oferta(self.turmas, 2027, 1, "2027-03-01")
            oferta["ano_periodo"] = "2027.1"
            with mock.patch.object(config, "DADOS", dados), mock.patch.object(config, "CATALOGO", catalogo), \
                    mock.patch.object(sigaa, "TURMAS", dados / "turmas"):
                g = sigaa.gravar_oferta(oferta)
        self.assertEqual(g["doc_id"], "F60")
        self.assertEqual(len(g["avisos"]), 1)
        self.assertIn("oferta_turmas_fcte_2026-2.md", g["avisos"][0])

    def test_cli_pagina_local_sem_rede(self):
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            f.write(TURMAS_HTML)
        with mock.patch.object(sigaa.Sessao, "pedir", sem_rede):
            codigo, out, err = rodar("turmas", "--ano", "2026", "--periodo", "2",
                                     "--pagina-local", f.name, "--dry-run")
        Path(f.name).unlink()
        self.assertEqual(codigo, 0, err)
        self.assertIn("turmas de 8 disciplinas em 2026.2", out)
        self.assertIn("nada foi gravado", err)


class TestComponente(unittest.TestCase):
    def setUp(self):
        self.ficha = sigaa.ler_componente(FICHA_HTML)

    def test_le_requisitos_da_ficha(self):
        f = self.ficha
        self.assertEqual(f["codigo"], "FGA0314")
        self.assertEqual(f["nome"], "Testes de Software")
        self.assertEqual(f["pre_requisitos"]["expressao"], "( FGA0138 OU FGA0313 )")
        self.assertEqual(f["pre_requisitos"]["cnf"], [["FGA0138", "FGA0313"]])
        self.assertEqual(f["co_requisitos"], {"expressao": None, "cnf": []})
        self.assertEqual(f["equivalente_de"], ["FGA0238"])
        self.assertEqual(f["pre_requisito_de"], ["FGA0317", "FGA0321"])

    def test_historico_e_curriculos(self):
        hist = self.ficha["historico_pre_requisitos"]
        self.assertEqual(hist[0], {"expressao": "( FGA0138 OU FGA0313 )", "status": "ATIVO",
                                   "inicio": "22/09/2024", "fim": None})
        self.assertEqual(len(hist), 3)
        self.assertEqual(self.ficha["curriculos"][0]["curriculo"], "6360/2")
        self.assertTrue(self.ficha["curriculos"][0]["obrigatoria"])


class TestBuscaComponente(unittest.TestCase):
    def test_le_candidatos_sem_escolher_codigo(self):
        candidatos = sigaa.ler_resultados_componentes(RESULTADOS_TESTES_HTML)
        self.assertEqual([c["codigo"] for c in candidatos], ["FGA0238", "FGA0314"])
        self.assertEqual(candidatos[0]["nome"], "Testes de Software")
        self.assertEqual(candidatos[1]["id"], "315741")

    def test_nome_ambiguo_interrompe_sem_abrir_ficha(self):
        sessao = mock.Mock()
        sessao.formulario.return_value = ({}, FORM_NOME_HTML)
        sessao.pedir.return_value = RESULTADOS_TESTES_HTML
        with self.assertRaisesRegex(sigaa.ErroSigaa, "informe --codigo explicitamente"):
            sigaa.coletar_componente_por_nome("Testes de Software", sessao)
        sessao.pedir.assert_called_once()

    def test_nome_ambiguo_exige_codigo_que_esteja_nos_resultados(self):
        sessao = mock.Mock()
        sessao.formulario.return_value = ({}, FORM_NOME_HTML)
        sessao.pedir.return_value = RESULTADOS_TESTES_HTML
        with self.assertRaisesRegex(sigaa.ErroSigaa, "FGA9999 não está entre os resultados"):
            sigaa.coletar_componente_por_nome("Testes de Software", sessao, codigo="FGA9999")
        sessao.pedir.assert_called_once()

    def test_nome_unico_abre_ficha_e_confere_codigo(self):
        resultado_unico = RESULTADOS_TESTES_HTML.replace(
            RESULTADOS_TESTES_HTML[RESULTADOS_TESTES_HTML.index('  <tr class="linhaPar">'):
                                   RESULTADOS_TESTES_HTML.index('  <tr class="linhaImpar">')],
            "",
        )
        sessao = mock.Mock()
        sessao.formulario.return_value = ({}, FORM_NOME_HTML)
        sessao.pedir.side_effect = [resultado_unico, FICHA_HTML]
        ficha, _ = sigaa.coletar_componente_por_nome("Testes de Software", sessao)
        self.assertEqual(ficha["codigo"], "FGA0314")
        self.assertEqual(sessao.pedir.call_count, 2)

    def test_nome_ambiguo_com_codigo_explicito_abre_a_ficha_selecionada(self):
        sessao = mock.Mock()
        sessao.formulario.return_value = ({}, FORM_NOME_HTML)
        sessao.pedir.side_effect = [RESULTADOS_TESTES_HTML, FICHA_HTML]
        ficha, _ = sigaa.coletar_componente_por_nome(
            "Testes de Software",
            sessao,
            codigo="FGA0314",
        )
        self.assertEqual(ficha["codigo"], "FGA0314")
        self.assertEqual(sessao.pedir.call_args.args[1]["id"], "315741")

    def test_cli_busca_ficha_direto_por_codigo_de_outro_departamento(self):
        sessao = mock.Mock()
        ficha = {"codigo": "MAT0025"}
        with mock.patch.object(sigaa, "Sessao", return_value=sessao), mock.patch.object(
            sigaa, "coletar_componente", return_value=(ficha, FICHA_HTML)
        ) as coletar:
            codigo, out, err = rodar("componente", "--codigo", "MAT0025")
        self.assertEqual(codigo, 0)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["codigo"], "MAT0025")
        coletar.assert_called_once_with("MAT0025", sessao)

    def test_cli_componente_exige_resolucao_explicita(self):
        sessao = mock.Mock()
        sessao.formulario.return_value = ({}, FORM_NOME_HTML)
        sessao.pedir.return_value = RESULTADOS_TESTES_HTML
        with mock.patch.object(sigaa, "Sessao", return_value=sessao):
            codigo, out, err = rodar("componente", "--nome", "Testes de Software")
        self.assertEqual(codigo, 3)
        self.assertEqual(out, "")
        self.assertIn("FGA0238, FGA0314", err)
        self.assertIn("--codigo", err)

    def test_coleta_de_energia_registra_vigencia_e_fichas_de_matematica(self):
        coleta = json.loads((config.DADOS / "sigaa" / "energia-2024-2.json").read_text(encoding="utf-8"))
        self.assertEqual(coleta["fonte"]["curriculo_sigaa"], "6289/2")
        self.assertEqual(coleta["fonte"]["implantacao"], "2024.2")
        self.assertEqual(coleta["falhas_de_coleta"], [])
        self.assertGreaterEqual(len(coleta["componentes"]), 43)
        self.assertTrue(all(c["curriculo"]["curriculo"] == "6289/2" for c in coleta["componentes"]))

        calculos = {c["codigo"]: c for c in coleta["componentes"] if c["codigo"].startswith("MAT002")}
        self.assertEqual(set(calculos), {"MAT0025", "MAT0026", "MAT0027"})
        self.assertEqual(calculos["MAT0026"]["pre_requisitos"]["expressao"], "( ( MAT0025 ) OU ( MAT0024 ) )")
        self.assertEqual(calculos["MAT0027"]["pre_requisitos"]["expressao"], "( ( MAT0025 ) )")


class TestExpressao(unittest.TestCase):
    def test_formas(self):
        self.assertEqual(sigaa.cnf(None), [])
        self.assertEqual(sigaa.cnf("-"), [])
        self.assertEqual(sigaa.cnf("( MAT0025 )"), [["MAT0025"]])
        self.assertEqual(sigaa.cnf("( MAT0025 E IFD0171 )"), [["IFD0171"], ["MAT0025"]])
        self.assertEqual(sigaa.cnf("( FGA0138 OU FGA0313 )"), [["FGA0138", "FGA0313"]])
        self.assertEqual(sigaa.cnf("( ( MAT0025 E IFD0171 ) OU FGA0163 )"),
                         [["FGA0163", "IFD0171"], ["FGA0163", "MAT0025"]])
        self.assertEqual(sigaa.cnf("( FCTE0005 OU FGA0003 )"), [["FCTE0005", "FGA0003"]])

    def test_expressao_quebrada(self):
        with self.assertRaises(ValueError):
            sigaa.cnf("( MAT0025 E ")
        with self.assertRaises(ValueError):
            sigaa.cnf("( MAT0025 ) MAT0026")


class TestComparacao(unittest.TestCase):
    def setUp(self):
        self.curriculo = software()
        self.ficha = sigaa.ler_componente(FICHA_HTML)

    def linha(self, componentes, codigo="FGA0314", relacao="pre_requisito"):
        linhas = sigaa.comparar(self.curriculo, componentes)
        return next(l for l in linhas if l["codigo"] == codigo and l["relacao"] == relacao)

    def test_codigo_antigo_vira_vigente_e_bate_com_o_gabarito(self):
        l = self.linha([self.ficha])
        self.assertEqual(l["situacao"], "igual")
        self.assertEqual(l["sigaa"], [["FGA0312", "FGA0313"]])
        self.assertEqual(l["grafo"], [["FGA0312", "FGA0313"]])

    def test_divergencia_aparece(self):
        ficha = json.loads(json.dumps(self.ficha))
        ficha["pre_requisitos"] = {"expressao": "( FGA0313 )", "cnf": [["FGA0313"]]}
        l = self.linha([ficha])
        self.assertEqual(l["situacao"], "diverge")
        self.assertEqual(l["sigaa"], [["FGA0313"]])

    def test_disciplina_sem_ficha(self):
        self.assertEqual(self.linha([], "MAT0026")["situacao"], "sem_ficha")

    def test_cli_recompara_relatorio_sem_rede(self):
        relatorio = sigaa.montar_relatorio_componentes(self.curriculo, [self.ficha], "2026-11-26", [])
        self.assertEqual(relatorio["resumo"]["fichas"], 1)
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(relatorio, f, ensure_ascii=False)
        with mock.patch.object(sigaa.Sessao, "pedir", sem_rede):
            codigo, out, _ = rodar("prerequisitos", "--local", f.name)
        Path(f.name).unlink()
        self.assertEqual(codigo, 0)
        self.assertIn("software-2024-2: 1 fichas de 47 disciplinas", out)


LISTA_CURRICULOS_HTML = """
<form id="formCurriculosCurso" method="post">
  <input type="hidden" name="javax.faces.ViewState" value="j_id9"/>
  <table>
    <tr>
      <td>Detalhes da Estrutura Curricular 6360/2, Criado em 2024</td>
      <td>Ativa</td>
      <td>
        <a title="Relat&oacute;rio da Estrutura Curricular"
           onclick="var b=function(){jsfcljs(document.getElementById('formCurriculosCurso'),{'formCurriculosCurso:rel0':'formCurriculosCurso:rel0','id':'16220281'},'');};return b();">Rel</a>
      </td>
    </tr>
    <tr>
      <td>Detalhes da Estrutura Curricular 6360/1, Criado em 2017</td>
      <td>Inativa</td>
      <td>
        <a title="Relat&oacute;rio da Estrutura Curricular"
           onclick="var b=function(){jsfcljs(document.getElementById('formCurriculosCurso'),{'formCurriculosCurso:rel1':'formCurriculosCurso:rel1','id':'411'},'');};return b();">Rel</a>
      </td>
    </tr>
  </table>
</form>
"""

RELATORIO_ESTRUTURA_HTML = """
<table class="formulario">
  <tr><th>Código:</th><td>6360/1</td></tr>
  <tr><th>Matriz Curricular:</th><td>ENGENHARIA DE SOFTWARE/FCTE - Bacharelado - Presencial - D</td></tr>
  <tr><th>Período Letivo de Entrada em Vigor:</th><td>2017.1</td></tr>
  <tr><th>Total Mínima:</th><td>3480h</td></tr>
  <tr><th>Total:</th><td>2580h</td></tr>
  <tr><th>Mínimo:</th><td>9</td><th>Médio:</th><td>10</td><th>Máximo:</th><td>16</td></tr>
  <tr>
    <td colspan="2">
      <table>
        <tr class="tituloRelatorio"><td colspan="3">Optativas</td></tr>
        <tr class="componentes"><td>FGA0084 - DESENVOLVIMENTO DE SOFTWARE - 60h</td><td><i>Optativa</i></td><td></td></tr>
      </table>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <table>
        <tr class="tituloRelatorio"><td colspan="3">1º Nível</td></tr>
        <tr class="componentes"><td>CIC0004 - ALGORITMOS E PROGRAMAÇÃO DE COMPUTADORES - 90h</td><td><i>Obrigatória</i></td><td></td></tr>
        <tr class="componentes"><td>MAT0025 - CÁLCULO 1 - 90h</td><td><i>Obrigatória</i></td><td></td></tr>
      </table>
    </td>
  </tr>
</table>
"""


class TestEstruturaCurricular(unittest.TestCase):
    def test_le_lista_curriculos_e_acoes_jsf(self):
        itens = sigaa.ler_lista_curriculos(LISTA_CURRICULOS_HTML)
        self.assertEqual([i["codigo"] for i in itens], ["6360/2", "6360/1"])
        self.assertTrue(itens[0]["ativa"])
        self.assertFalse(itens[1]["ativa"])
        self.assertEqual(itens[1]["id"], "411")
        self.assertEqual(itens[1]["acao_relatorio"]["formCurriculosCurso:rel1"], "formCurriculosCurso:rel1")

    def test_le_relatorio_estrutura_com_tabelas_aninhadas(self):
        est = sigaa.ler_estrutura_curricular(RELATORIO_ESTRUTURA_HTML)
        self.assertEqual(est["codigo"], "6360/1")
        self.assertEqual(est["entrada_em_vigor"], "2017.1")
        self.assertEqual(est["carga_horaria_total_minima"], 3480)
        self.assertEqual(est["total_creditos"], 232)
        self.assertEqual([d["codigo"] for d in est["obrigatorias"]], ["CIC0004", "MAT0025"])
        self.assertEqual(est["obrigatorias"][0]["nivel"], 1)
        self.assertEqual(est["obrigatorias"][0]["creditos"], 6)
        self.assertEqual([d["codigo"] for d in est["optativas"]], ["FGA0084"])

    def test_coleta_estrutura_usa_portal_lista_e_post_jsf(self):
        sessao = mock.Mock()
        sessao.pedir.side_effect = ["<html>portal</html>", LISTA_CURRICULOS_HTML, RELATORIO_ESTRUTURA_HTML]
        est, _ = sigaa.coletar_estrutura_curricular("414924", "6360/1", sessao)
        self.assertEqual(est["codigo"], "6360/1")
        self.assertEqual(sessao.pedir.call_count, 3)
        self.assertEqual(sessao.pedir.call_args.args[1]["id"], "411")

    def test_cli_estrutura_local_sem_rede(self):
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            f.write(RELATORIO_ESTRUTURA_HTML)
        with mock.patch.object(sigaa.Sessao, "pedir", sem_rede):
            codigo, out, err = rodar("estrutura", "--pagina-local", f.name)
        Path(f.name).unlink()
        self.assertEqual(codigo, 0)
        self.assertEqual(err, "")
        self.assertEqual(json.loads(out)["codigo"], "6360/1")

    def test_snapshots_sigaa_dos_5_cursos_estao_completos_e_sem_falhas(self):
        esperados = {
            "software-2024-2.json": ("6360/2", "2024.2", 46),
            "software-2017-1.json": ("6360/1", "2017.1", 54),
            "aeroespacial-2026-1.json": ("60836/3", "2026.1", 51),
            "eletronica-2025-1.json": ("6131/3", "2025.1", 55),
            "automotiva-2027-1.json": ("6297/3", "2027.1", 56),
            "automotiva-2021-2.json": ("6297/2", "2021.2", 51),
            "energia-2024-2.json": ("6289/2", "2024.2", 51),
            "energia-2018-1.json": ("6289/1", "2018.1", 57),
        }
        sigaa_dir = config.DADOS / "sigaa"
        for arquivo, (cod_matriz, implantacao, qtd) in esperados.items():
            with self.subTest(arquivo=arquivo):
                dados = json.loads((sigaa_dir / arquivo).read_text(encoding="utf-8"))
                self.assertEqual(dados["fonte"]["curriculo_sigaa"], cod_matriz)
                self.assertEqual(dados["fonte"]["implantacao"], implantacao)
                self.assertEqual(dados["falhas_de_coleta"], [])
                self.assertEqual(len(dados["componentes"]), qtd)


if __name__ == "__main__":
    unittest.main()
