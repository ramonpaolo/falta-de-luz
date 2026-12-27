import csv
import datetime as dt
import json

import duckdb
import pytest

from pipeline import fontes, geracao
from pipeline import paginas_geracao as pg
from pipeline.formato import NOMES_UF

SOROCABA, FOZ, GUAIRA = 3552205, 4108304, 4108809
COLUNAS = ["CodCEG", "NomEmpreendimento", "SigUFPrincipal", "DscOrigemCombustivel", "DscFonteCombustivel", "NomFonteCombustivel",
           "DscFaseUsina", "MdaPotenciaFiscalizadaKw", "NumCoordNEmpreendimento", "NumCoordEEmpreendimento", "DscMuninicpios"]
HIDRO, SOLAR, DIESEL = ("Hídrica", "Potencial hidráulico", "Potencial hidráulico"), ("Solar", "Radiação solar", "Radiação solar"), ("Fóssil", "Petróleo", "Óleo Diesel")
USINAS = [
    ["UHE.PH.PR.001161-6.1", "Itaipu Binacional", "PR", *HIDRO, "Operação", "7000000,00", "-25,4083", "-54,5889", "Foz do Iguaçu - PR"],
    ["UHE.PH.SP.000002-1.1", "Divisa (Eng. Fulano)", "SP", *HIDRO, "Operação", "100.000,00", "-24,08", "-54,25", "Guaíra - PR, Sorocaba - SP"],
    ["UTE.PE.SP.000003-1.1", "Shopping", "SP", *DIESEL, "Operação", "960,00", "-23,5", "-47,4", "Sorocaba - SP"],
    ["UFV.RS.SP.000004-1.1", "No papel", "SP", *SOLAR, "Construção não iniciada", "50000,00", "-23,5", "-47,4", "Sorocaba - SP"],
]


@pytest.fixture
def cache(tmp_path):
    with open(tmp_path / "siga.csv", "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter=";").writerows([COLUNAS, *USINAS])
    con = duckdb.connect()
    # 13 meses hora a hora, para o primeiro ficar de fora da soma.
    horas = "FROM range(TIMESTAMP '2025-11-01', TIMESTAMP '2026-12-01', INTERVAL 1 HOUR) t(i)"
    con.execute(f"""COPY (SELECT i AS din_instante, r AS id_subsistema, uf AS id_estado, tipo AS nom_tipousina, comb AS nom_tipocombustivel,
            ceg, CASE WHEN i < TIMESTAMP '2025-12-01' THEN '1e9' ELSE mwh END AS val_geracao {horas},
        (VALUES ('S ', 'I', 'HIDROELÉTRICA', 'Hídrica', 'UHE.PH.PR.001161-6', '6000'), ('SE', 'SP', 'TÉRMICA', 'Gás', '-', '1000'),
                ('NE', 'BA', 'EOLIELÉTRICA', 'Eólica', '-', '2000'), ('N', 'PA', 'FOTOVOLTAICA', 'Fotovoltaica', '-', '1000')) u(r, uf, tipo, comb, ceg, mwh))
        TO '{tmp_path}/usinas-2026-11.parquet' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT i AS din_instante, r AS id_subsistema, '1' AS val_gerhidraulica, '2' AS val_gertermica, '3' AS val_gereolica,
            '4' AS val_gersolar, carga AS val_carga, saldo AS val_intercambio {horas},
        (VALUES ('S', '4500', '1500'), ('SE', '4000', '-3000'), ('NE', '1000', '1000'), ('N', '500', '500'), ('SIN', '10000', '0')) b(r, carga, saldo))
        TO '{tmp_path}/balanco-2026.parquet' (FORMAT parquet)""")
    con.execute(f"""COPY (SELECT i AS din_instante, o AS id_subsistema_origem, d AS id_subsistema_destino, v AS val_intercambiomwmed {horas},
        (VALUES ('S', 'SE', '1500'), ('SE', 'NE', '-1000'), ('N', 'SE', '500')) x(o, d, v))
        TO '{tmp_path}/intercambio-2026.parquet' (FORMAT parquet)""")
    return tmp_path


@pytest.fixture
def d(cache):
    cidades = [(SOROCABA, "Sorocaba", "SP"), (FOZ, "Foz do Iguaçu", "PR"), (GUAIRA, "Guaíra", "PR"), (1, "Sem Usina", "AM")]
    d = {"municipios": {c: {"cod": c, "nome": n, "uf": uf, "slug": f"cidade-{c}"} for c, n, uf in cidades},
         "consumo": {"estados": {uf: {"mwh": 1.0} for uf in NOMES_UF} | {"BR": {"mwh": 27.0}}}}
    geracao.montar_geracao(duckdb.connect(), d, cache)
    return d


def test_soma_so_os_12_ultimos_meses(d):
    g = d["geracao"]
    assert g["fim"] == (2026, 11)
    assert g["mwh"] == pytest.approx(10000 * 365 * 24)
    assert g["brasil"] == pytest.approx({"agua": 6000 * 8760, "gas": 1000 * 8760, "vento": 2000 * 8760, "sol": 1000 * 8760})
    # Itaipu vem sem estado ("I") e conta no Paraná.
    assert g["estados"]["PR"]["pct"] == pytest.approx(60)
    assert g["estados"]["PR"]["pct_consumo"] == pytest.approx(100 / 27)
    assert g["estados"]["AC"]["mwh"] == 0


def test_troca_entre_regioes_vai_no_sentido_certo(d):
    trocas = [(a, b, round(v / 8760)) for a, b, v in d["geracao"]["trocas"]]
    assert trocas == [("S", "SE", 1500), ("NE", "SE", 1000), ("N", "SE", 500)]
    assert "<strong>25</strong> foram gerados na própria região e <strong>75</strong> vieram de fora" in pg.frase_regiao("SE", d["geracao"])
    assert "<strong>25%</strong> foi para o resto do país" in pg.frase_regiao("S", d["geracao"])


def test_usinas_por_cidade(d):
    m = d["municipios"]
    assert [u["nome"] for u in m[SOROCABA]["usinas"]] == ["Divisa", "Shopping"]  # a que está no papel fica de fora
    assert m[SOROCABA]["usinas"][0]["mw"] == 100
    assert m[SOROCABA]["usinas"][1]["tipo"] == "Óleo diesel"
    assert m[GUAIRA]["usinas"][0] is m[SOROCABA]["usinas"][0]
    assert m[FOZ]["usinas"][0]["mwh"] == pytest.approx(6000 * 8760)
    assert "usinas" not in m[1]
    assert [x[0] for x in d["geracao"]["mapa"]] == ["Itaipu", "Divisa"]
    # A usina da divisa aparece nos dois estados.
    assert {uf for uf, e in d["geracao"]["estados"].items() if any(u["nome"] == "Divisa" for u in e["usinas"])} == {"PR", "SP"}


def test_falha_com_mes_faltando(cache):
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS SELECT * FROM '{cache}/usinas-2026-11.parquet' WHERE month(din_instante) <> 5")
    con.execute(f"COPY t TO '{cache}/usinas-2026-11.parquet' (FORMAT parquet)")
    with pytest.raises(RuntimeError, match="12 meses"):
        geracao.ler_ons(con, cache)


def test_falha_quando_as_cidades_nao_batem(cache):
    with pytest.raises(RuntimeError, match="sem cidade"):
        geracao.montar_geracao(duckdb.connect(), {"municipios": {}}, cache)


def test_paginas(d):
    foz = d["municipios"][FOZ] | {"consumo": {"pj": 3e9, "casas_kwh": 1e9}}
    h = pg.bloco_cidade(foz, d)
    assert "7,0<small> GW</small>" in h and "cerca de 13 vezes tudo o que a cidade usa" in h and "lado paraguaio" in h
    incompleta = pg.bloco_cidade(foz | {"consumo": {"pj": 3e9, "casas_kwh": 1e9, "pj_incompleto": True}}, d)
    assert "a cidade usa" not in incompleta
    s = pg.bloco_cidade(d["municipios"][SOROCABA], d)
    assert "Óleo diesel" in s and "geradores próprios de empresas" in s and "conta inteira em cada cidade" in s
    n = pg.bloco_cidade(d["municipios"][1], d)
    assert "Nenhuma" in n and "não estão ligadas à rede nacional" in n
    assert pg.bloco_cidade(foz, {}) == "" and pg.bloco_estado("PR", {}) == "" and pg.bloco_inicio({}) == ""
    assert "60,0% da energia gerada no país" in pg.bloco_estado("PR", d)
    pagina = pg.corpo_geracao(d)
    assert 'href="/estado/ac/#geracao"' in pagina.replace("'", '"') and "nan" not in pagina and "None" not in pagina
    json.dumps(d["geracao"]["mapa"])


def test_arquivos_do_ons_tem_um_mes_de_folga(cache):
    nomes = [n for n, _ in fontes.fontes_ons(dt.date(2027, 1, 2))]
    usinas = [n for n in nomes if n.startswith("usinas-")]
    assert (usinas[0], usinas[-1], len(usinas)) == ("usinas-2026-12.parquet", "usinas-2025-12.parquet", 13)
    assert {"balanco-2025.parquet", "balanco-2026.parquet", "intercambio-2025.parquet", "intercambio-2026.parquet"} < set(nomes)


def test_mes_pela_metade_fica_de_fora(cache):
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS SELECT * FROM '{cache}/usinas-2026-11.parquet' WHERE din_instante < DATE '2026-11-30'")
    con.execute(f"COPY t TO '{cache}/usinas-2026-11.parquet' (FORMAT parquet)")
    assert geracao.ler_ons(con, cache)["fim"] == (2026, 10)
