import io
import json

import duckdb
import openpyxl
import pytest

from pipeline import bdgd, consumo, dados
from pipeline import paginas_consumo as pc
from pipeline.__main__ import gerar_site, poucos_meses
from pipeline.consultas import montar
from pipeline.formato import NOMES_UF, energia
from pipeline.paginas import pagina_cidade

from .test_pipeline import SOROCABA, VOTORANTIM, base  # noqa: F401

LADAINHA, UBERLANDIA, VARGINHA, SAO_JOSE = 3137007, 3170206, 3170701, 3163102


def _epe(caminho):
    """Mesmo desenho da planilha da EPE: ano na linha 5, mês na linha 6, último ano com '*'."""
    w = openpyxl.Workbook()
    w.remove(w.active)
    valores = {"CONSUMO POR UF": 1000, "CONSUMO RESIDENCIAL POR UF": 400, "CONSUMO INDUSTRIAL POR UF": 300,
               "CONSUMO COMERCIAL POR UF": 200, "CONSUMO OUTROS POR UF": 100, "CONSUMIDORES RES. POR UF": 2000}
    for nome, v in valores.items():
        aba = w.create_sheet(nome)
        for t in ("EPE", "Consumo", "SIMPLES", None):
            aba.append([t])
        aba.append([None] + ["2024"] * 12 + ["2025"] * 12 + ["2026*"] * 12)
        aba.append([None] + consumo.MESES_EPE * 3)
        for uf in ["TOTAL POR UF"] + [n.replace("ã", "a").replace("á", "a") for n in NOMES_UF.values()]:
            k = 27 if uf.startswith("TOTAL") else 1
            # 2026 vai até outubro.
            aba.append([uf] + [v * k] * 12 + [v * k * 1.1] * 12 + [v * k * 1.1] * 10)
        aba.append(["Nota: atualização defasada"])
    w.save(caminho)
    return caminho


def _samp(caminho):
    linhas = []
    for ano, mes in [(2025, m) for m in range(1, 13)] + [(2026, m) for m in range(1, 11)]:
        for tipo, kwh, casas in (("Regular", 20000, 100), ("Sistema de Compensação GD I", 10, 100)):
            for det, v in (("Energia TUSD (kWh)", kwh), ("Número de consumidores", casas)):
                linhas.append(f"(4172213000151, '{tipo}', 'Residencial', '{det}', DATE '{ano}-{mes:02d}-01', {v})")
    duckdb.sql(f"""COPY (SELECT col0 AS NumCNPJAgenteDistribuidora, col1 AS NomTipoMercado,
        col2 AS DscClasseConsumoMercado, col3 AS DscDetalheMercado, col4 AS DatCompetencia, col5::DOUBLE AS VlrMercado
        FROM (VALUES {','.join(linhas)})) TO '{caminho}' (FORMAT parquet)""")
    return caminho


def _solar(caminho, grupos):
    """grupos: (município, CEP, quantidade, classe, modalidade)."""
    partes = " UNION ALL ".join(
        f"SELECT {m}::BIGINT AS CodMunicipioIbge, '{cep}' AS CodCEP, DATE '2025-05-01' AS DthAtualizaCadastralEmpreend, "
        f"5.0::DOUBLE AS MdaPotenciaInstaladaKW, '{cl}' AS CodClasseConsumo, '{mod}' AS DscModalidadeHabilitado, 'UFV' AS SigTipoGeracao "
        f"FROM range({n})" for m, cep, n, cl, mod in grupos)
    duckdb.sql(f"COPY ({partes}) TO '{caminho}' (FORMAT parquet)")
    return caminho


def _municipio(cod, nome, regiao, uf="SP"):
    return {"id": cod, "nome": nome, "microrregiao": {"mesorregiao": {"UF": {"sigla": uf}}},
            "regiao-imediata": {"regiao-intermediaria": {"id": regiao, "UF": {"sigla": uf}}}}


def _sidra(caminho, valores, ano):
    caminho.write_text(json.dumps([{"V": "Valor"}] + [
        {"D1C": str(c), "V": str(v), "D3N": str(ano)} for c, v in valores.items()]), encoding="utf-8")


@pytest.fixture()
def cruzado(base, tmp_path):  # noqa: F811
    _epe(tmp_path / "epe.xlsx")
    _samp(tmp_path / "samp-2026.parquet")
    _solar(tmp_path / "geracao.parquet", [
        (SOROCABA, "18010000", 8, "RE", "Geracao na propria UC"),
        (SOROCABA, "18010000", 5, "RE", "Auto consumo remoto"),
        (SOROCABA, "18010000", 2, "CO", "Geracao na propria UC")])
    (tmp_path / "ibge-municipios.json").write_text(json.dumps([
        _municipio(SOROCABA, "Sorocaba", 1), _municipio(VOTORANTIM, "Votorantim", 1), _municipio(3500105, "Adamantina", 2)]))
    _sidra(tmp_path / "ibge-populacao.json", {SOROCABA: 1000, VOTORANTIM: 500, 3500105: 100}, 2026)
    _sidra(tmp_path / "ibge-domicilios.json", {SOROCABA: 400, VOTORANTIM: 200, 3500105: 40}, 2022)
    _sidra(tmp_path / "ibge-pib.json", {SOROCABA: 50000, VOTORANTIM: 10000, 3500105: 1000}, 2023)
    pasta = tmp_path / "dados"
    pasta.mkdir()
    (pasta / "bdgd.json").write_text(json.dumps({"posicao": "2025-12-31", "tensoes": {"BT": {"descartadas": 97}}}))
    (pasta / "bdgd-municipios.csv").write_text(
        f"mun,classe,ligacoes,kwh,kwh_alta\n{SOROCABA},industria,2,3000000,2000000\n{SOROCABA},comercio,10,1000000,0\n")
    d = montar(base, 2025, 2026)
    consumo.montar_consumo(base, d, tmp_path, pasta, 2026)
    return d


def test_energia():
    assert energia(1_234_567) == "1,2 GWh"
    assert energia(578e9) == "578 TWh"
    assert energia(950) == "950 kWh"


def test_epe_ultimos_12_meses(cruzado):
    br, sp = cruzado["consumo"]["estados"]["BR"], cruzado["consumo"]["estados"]["SP"]
    assert cruzado["consumo"]["fim"] == (2026, 10)
    assert sp["mwh"] == pytest.approx(12 * 1100)
    # 12 meses anteriores: 2 meses de 2024 a 1000 e 10 de 2025 a 1100.
    assert sp["variacao"] == pytest.approx(100 * (13200 / 13000 - 1))
    assert sp["casa"] == pytest.approx(200)  # 440 MWh / 2.200 ligações
    assert sorted(br["anos"]) == [2024, 2025]  # 2026 incompleto fica de fora
    assert len(br["casa_meses"]) == 12


def test_media_da_distribuidora_sem_casas_com_painel(cruzado):
    c = cruzado["municipios"][SOROCABA]["consumo"]
    assert c["casa"] == pytest.approx(200) and c["casa_origem"] == "distribuidora"
    # Adamantina não tem distribuidora nos dados de teste: usa a média do estado.
    assert cruzado["municipios"][3500105]["consumo"]["casa_origem"] == "estado"


def test_cruzamentos_da_cidade(cruzado):
    c = cruzado["municipios"][SOROCABA]["consumo"]
    lig = cruzado["consumo"]["estados"]["SP"]["ligacoes_por_domicilio"]
    assert c["pj"] == 4_000_000 and c["pj_por_pessoa"] == 4000 and c["pj_por_pib"] == 80
    assert c["casas_kwh"] == pytest.approx(400 * lig * 200 * 12)
    assert c["solar"]["casas"] == 8 and c["solar"]["sistemas"] == 15  # painel remoto não conta como casa
    assert c["solar_pct"] == pytest.approx(100 * 8 / (400 * lig))
    dec = cruzado["municipios"][SOROCABA]["anos"][2025]["dec_total"]
    # Os 2 GWh em alta tensão ficam fora da energia perdida com as quedas.
    assert c["nao_entregue"] == pytest.approx((2_000_000 + c["casas_kwh"]) / 8760 * dec)


def test_solar_vai_para_a_cidade_do_cep(tmp_path):
    ibge = tmp_path / "ibge.json"
    ibge.write_text(json.dumps([
        _municipio(LADAINHA, "Ladainha", 10, "MG"), _municipio(UBERLANDIA, "Uberlândia", 20, "MG"),
        _municipio(VARGINHA, "Varginha", 30, "MG"), _municipio(SAO_JOSE, "São José da Varginha", 40, "MG")]))
    casa = ("RE", "Geracao na propria UC")
    s = consumo.ler_solar(duckdb.connect(), _solar(tmp_path / "g.parquet", [
        (LADAINHA, "39825000", 10, *casa), (LADAINHA, "38400100", 30, *casa), (UBERLANDIA, "38400200", 200, *casa),
        # Aqui os cadastros errados são maioria: quem resolve é o nome.
        (SAO_JOSE, "37031000", 60, *casa), (VARGINHA, "37031500", 50, *casa), (SAO_JOSE, "35694000", 7, *casa)]), ibge)
    assert {k: v["casas"] for k, v in s.items()} == {LADAINHA: 10, UBERLANDIA: 230, VARGINHA: 110, SAO_JOSE: 7}


def test_bdgd_soma_por_cidade_e_descarta_absurdos(tmp_path):
    cab = "MUN;CLAS_SUB;CNAE;LGRD;" + ";".join(bdgd.ENERGIA["BT"])
    mes = lambda v: ";".join([v] * 12)
    texto = "\n".join([cab, f"{SOROCABA};CO1;4711-3/02;RUA SÃO JOÃO;{mes('10,5')}", f"{SOROCABA};CO9;;RUA \"B;{mes('1')}"[:-1] + "1",
                       f"{SOROCABA};RU1B;0;SITIO;{mes('9000000')}", f"{SOROCABA};IP;0;PRACA;{mes('300000')}",
                       f"{SOROCABA};IN;0;ZERADA;{mes('0')}", f"{SOROCABA};CSPS;3514-0/00;SUBESTACAO;{mes('5000')}"]) + "\n"
    csv = tmp_path / "bt.csv"
    bdgd.so_ascii(io.BytesIO(texto.encode("cp1252")), csv)
    con = dados.conectar("1GB")
    bdgd.ler_tensao(con, "BT", csv)
    meta = bdgd.gravar(con, tmp_path / "saida", {"posicao": "2025-12-31"})
    assert meta["tensoes"]["BT"]["descartadas"] == 1  # 108 GWh numa ligação rural
    assert meta["tensoes"]["BT"]["repasse_gwh"] == 0.1  # energia entregue a outra distribuidora não é consumo
    lido, _ = consumo.ler_bdgd(tmp_path / "saida")
    assert lido[SOROCABA]["comercio"] == {"ligacoes": 2, "kwh": 138, "kwh_alta": 0}
    assert set(lido[SOROCABA]) == {"comercio"}  # a iluminação fica no arquivo, mas não é usada
    assert f"{SOROCABA},iluminacao,1,3600000,0" in (tmp_path / "saida" / "bdgd-municipios.csv").read_text()


def test_cidade_com_poucas_empresas_declaradas():
    ufs = {1: "RJ", 2: "RJ", 3: "RJ", 4: "RJ", 5: "MA", 6: "MA"}
    comercios = {1: 1, 2: 60, 3: 70, 5: 9, 6: 12}  # a cidade 4 não tem nenhum
    base_pj = {c: {"comercio": {"ligacoes": n, "kwh": 1.0, "kwh_alta": 0.0}} for c, n in comercios.items()}
    # No Maranhão, 9 por mil é normal: a comparação é com o próprio estado.
    assert consumo.pj_incompletas(base_pj, dict.fromkeys(ufs, 1000), ufs) == {1, 4}


def test_pagina_avisa_quando_o_dado_esta_incompleto(cruzado):
    d = cruzado | {"tarifa_media": 0.7}
    m = d["municipios"][SOROCABA]
    m["consumo"] |= {"pj_incompleto": True, "pj_por_pessoa": None, "pj_por_pib": None, "nao_entregue": None}
    html = pagina_cidade(m, d, "https://exemplo.com")
    assert "Dado incompleto" in html and "A cidade toda usa cerca de" not in html


def test_paginas_de_consumo(cruzado, tmp_path):
    d = cruzado
    html = pagina_cidade(d["municipios"][SOROCABA], d | {"tarifa_media": 0.7}, "https://exemplo.com")
    assert "Quanta energia Sorocaba consome" in html and "4,0<small> GWh" in html
    assert "consumo médio da distribuidora (200 kWh por mês)" in html
    assert "Quanta energia Adamantina consome" in pagina_cidade(d["municipios"][3500105], d | {"tarifa_media": 0.7}, "https://e.com")

    saida = tmp_path / "site"
    (saida / "assets").mkdir(parents=True)
    (tmp_path / "ibge-malha.json").write_text("{}")
    d["ufs"] = {uf: {2025: {"dec": 5.0 + i, "fec": 3.0, "dec_total": 6.0}} for i, uf in enumerate(NOMES_UF)}
    gerar_site(d, saida, tmp_path, "https://exemplo.com", "2026-12-10")
    pagina = (saida / "consumo" / "index.html").read_text()
    assert "Quanta energia o Brasil consome" in pagina and "Compare os estados" in pagina
    assert "https://exemplo.com/consumo/" in (saida / "sitemap.xml").read_text()
    sorocaba = next(m for m in json.loads((saida / "data" / "resumo.json").read_text())["municipios"] if m[0] == SOROCABA)
    assert sorocaba[6:8] == [200, 4000]
    resumo = json.loads((saida / "data" / "resumo.json").read_text())
    assert resumo["ufs"]["AC"]["2025"] == [5.0, 3.0, 6.0]
    inicio = (saida / "index.html").read_text()
    assert inicio.count("data-inverter") == 3 and "listas.js" in inicio


def test_cidade_com_meses_faltando_sai_do_ranking():
    def cidade(cod, meses):
        return {"cod": cod, "anos": {2026: {"meses": meses}}}
    d = {"anos": [2025, 2026], "municipios": {1: cidade(1, 10), 2: cidade(2, 8), 3: cidade(3, 2)}}
    # Dois meses de atraso são normais no ano em andamento; oito, não.
    assert poucos_meses(d) == {"2026": [3]}


def test_comparacao_em_texto():
    assert pc.compara(120, 100, "média do Brasil") == "20% acima da média do Brasil"
    assert pc.compara(101, 100, "média do Brasil", True) == "Perto da média do Brasil"
    assert pc.compara(300, 100, "média do Brasil") == "3,0 vezes a média do Brasil"
