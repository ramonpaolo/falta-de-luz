import json
from pathlib import Path

import duckdb
import pytest

from pipeline import dados
from pipeline.__main__ import gerar_site
from pipeline.consultas import montar
from pipeline.formato import horas, num, periodo_ano
from pipeline.paginas import pagina_cidade

SOROCABA = 3552205
VOTORANTIM = 3557006


def _parquet(caminho: Path, sql: str) -> Path:
    duckdb.sql(f"COPY ({sql}) TO '{caminho}' (FORMAT parquet)")
    return caminho


def _indicadores(tmp: Path) -> Path:
    # Conjunto 1 (100 clientes, DEC 0,5 h/mês) e conjunto 2 (300 clientes, DEC 1 h/mês),
    # os dois com todas as linhas repetidas, como na base da ANEEL.
    linhas = []
    for conj, dec, cli, nome in ((1, 0.5, 100, "CENTRO"), (2, 1.0, 300, "BAIRRO NOVO")):
        for ano in (2025, 2026):
            meses = 12 if ano == 2025 else 10
            for mes in range(1, meses + 1):
                for ind, v in (("DEC", dec), ("FEC", 0.25), ("DECIND", dec), ("DECINE", 0.1),
                               ("FECIND", 0.25), ("NumCon", cli)):
                    linhas.append(f"({conj}, '{nome}', 'CPFL-PIRATINING', 4172213000151, '{ind}', {ano}, {mes}, {v})")
    # Conjunto 3 (sem cidade) já publicou novembro de 2026; os outros, só até outubro.
    for mes in range(1, 12):
        for ind, v in (("DEC", 1.0), ("FEC", 1.0), ("NumCon", 10)):
            linhas.append(f"(3, 'OUTRO', 'X', 1, '{ind}', 2026, {mes}, {v})")
    valores = ",".join(linhas * 2)
    return _parquet(tmp / "indicadores.parquet", f"""
        SELECT col0::BIGINT AS IdeConjUndConsumidoras, col1 AS DscConjUndConsumidoras,
               col2 AS SigAgente, col3::BIGINT AS NumCNPJ, col4 AS SigIndicador,
               col5::BIGINT AS AnoIndice, col6::BIGINT AS NumPeriodoIndice,
               col7::DOUBLE AS VlrIndiceEnviado
        FROM (VALUES {valores})""")


def _csv(caminho: Path, cabecalho: str, linhas: list[str], encoding="utf-8") -> Path:
    caminho.write_text("\n".join([cabecalho] + linhas) + "\n", encoding=encoding)
    return caminho


@pytest.fixture()
def base(tmp_path):
    con = dados.conectar("1GB")
    dados.carregar_indicadores(con, _indicadores(tmp_path))
    _csv(tmp_path / "limites.csv",
         '"DatGeracaoConjuntoDados";"SigAgente";"NumCNPJ";"IdeConjUndConsumidoras";"DscConjUndConsumidoras";"SigIndicador";"AnoLimiteQualidade";"VlrLimite"',
         ['"2026-12-05";"CPFL";"1";"1";"CENTRO";"DEC";"2025";"5,00"',
          '"2026-12-05";"CPFL";"1";"2";"BAIRRO NOVO";"DEC";"2025";"10,00"',
          '"2026-12-05";"CPFL";"1";"2";"BAIRRO NOVO";"FEC";"2025";",00"'], encoding="latin-1")
    dados.carregar_limites(con, tmp_path / "limites.csv")
    _csv(tmp_path / "municipios.csv",
         '"DatGeracaoConjuntoDados";"IdeConjUnidConsumidoras";"CodMunicipio";"NomMunicipio";"SigUF"',
         [f'"2026-12-05";"1";"{SOROCABA}";"Sorocaba";"SP"',
          f'"2026-12-05";"2";"{SOROCABA}";"Sorocaba";"SP"',
          f'"2026-12-05";"2";"{VOTORANTIM}";"Votorantim";"SP"'], encoding="latin-1")
    uf = {"sigla": "SP"}
    (tmp_path / "ibge-municipios.json").write_text(json.dumps([
        {"id": SOROCABA, "nome": "Sorocaba", "microrregiao": {"mesorregiao": {"UF": uf}}},
        {"id": VOTORANTIM, "nome": "Votorantim", "microrregiao": None,
         "regiao-imediata": {"regiao-intermediaria": {"UF": uf}}},
        {"id": 3500105, "nome": "Adamantina", "microrregiao": {"mesorregiao": {"UF": uf}}},
    ]), encoding="utf-8")
    dados.carregar_municipios(con, tmp_path / "municipios.csv", tmp_path / "ibge-municipios.json")

    cab = ('"DatGeracaoConjuntoDados";"DscREH";"SigAgente";"NumCNPJDistribuidora";"DatInicioVigencia";"DatFimVigencia";'
           '"DscBaseTarifaria";"DscSubGrupo";"DscModalidadeTarifaria";"DscClasse";"DscSubClasse";"DscDetalhe";'
           '"NomPostoTarifario";"DscUnidadeTerciaria";"SigAgenteAcessante";"VlrTUSD";"VlrTE"')
    def tar(ini, fim, sub="Residencial", det="Não se aplica", tusd="400,00", te="300,00", base="Tarifa de Aplicação"):
        return (f'"x";"REH";"CPFL-PIRATINING";"04172213000151";"{ini}";"{fim}";"{base}";"B1";"Convencional";'
                f'"Residencial";"{sub}";"{det}";"Não se aplica";"MWh";"Não se aplica";"{tusd}";"{te}"')
    _csv(tmp_path / "tarifas.csv", cab, [
        tar("2025-10-23", "2026-10-22", tusd="380,00", te="300,00"),
        tar("2026-10-23", "2027-10-22", tusd="430,40", te="328,42"),
        tar("2026-10-23", "2027-10-22", sub="Baixa Renda", tusd="10,00", te="10,00"),
        tar("2026-10-23", "2027-10-22", det="SCEE", tusd="430,40", te="41,88"),
        tar("2026-10-23", "2027-10-22", base="Base Econômica", tusd="1,00", te="1,00"),
        tar("2027-10-23", "2028-10-22", tusd="999,00", te="999,00"),
    ])
    dados.carregar_tarifas(con, tmp_path / "tarifas.csv", "2026-12-10")

    linhas = [
        # (mun, conj, oc, ano, mes, ini, fim, afet, tipo, causa, detalhe, expurgo)
        (SOROCABA, 1, "A", 2025, 3, "2025-03-10 18:00:00", "2025-03-10 22:00:00", 50, "Não Programada", "Meio Ambiente", "Árvore ou vegetação", "Não houve Expurgo"),
        (SOROCABA, 1, "B", 2025, 7, "2025-07-01 08:00:00", "2025-07-01 09:00:00", 150, "Programada", "Manutenção", "Preventiva", "Não houve Expurgo"),
        (SOROCABA, 1, "C", 2025, 5, "2025-05-01 08:00:00", "2025-05-02 08:00:00", 1, "Não Programada", "Terceiros", "Sem detalhamento", "Suspensão por inadimplemento do consumidor"),
        (SOROCABA, 1, "D", 2025, 5, "2025-05-01 08:00:00", "2025-05-01 08:02:00", 999, "Não Programada", "Meio Ambiente", "Vento", "Não houve Expurgo"),
    ]
    valores = ",".join("(" + ",".join(repr(v) if isinstance(v, str) else str(v) for v in l) + ")" for l in linhas)
    _parquet(tmp_path / "interrupcoes-2025.parquet", f"""
        SELECT col0::VARCHAR AS CodMunicipioIBGE, col1::VARCHAR AS CodConjUnidadeConsumidora,
               col2 AS CodOcorrencia, col3::VARCHAR AS AnoCompetencia, col4::VARCHAR AS MesCompetencia,
               col5 AS DatInicioInterrupcao, col6 AS DatFimInterrupcao, col7::VARCHAR AS QtdConsumidoresAfetados,
               col8 AS DscFatoGeradorTipo, col9 AS DscFatoGeradorCausa, col10 AS DscFatoGeradorDetalhe,
               col11 AS DscMotivoExpurgo
        FROM (VALUES {valores})""")
    dados.carregar_interrupcoes(con, [tmp_path / "interrupcoes-2025.parquet"])
    dados.calcular_agregados(con)
    return con


def test_codificacao(tmp_path):
    (tmp_path / "u.csv").write_text("São", encoding="utf-8")
    (tmp_path / "l.csv").write_text("São", encoding="latin-1")
    assert dados.codificacao(tmp_path / "u.csv") == "utf-8"
    assert dados.codificacao(tmp_path / "l.csv") == "latin-1"


def test_slug_e_formatos():
    assert dados.slug("São João d'Aliança") == "sao-joao-d-alianca"
    assert horas(6.79) == "6 h 47 min"
    assert horas(0.5) == "30 min"
    assert horas(1.0) == "1 h"
    assert num(1234.5, 1) == "1.234,5"
    assert periodo_ano(2026, 10) == "2026 (jan–out)"
    assert periodo_ano(2025, 12) == "2025"


def test_indicadores_sem_duplicatas(base):
    dec, fec, total, meses, cli = base.execute(
        "SELECT dec, fec, dec_parc, meses, clientes FROM conj_ano WHERE conj = 1 AND ano = 2025").fetchone()
    assert dec == pytest.approx(6.0)  # 12 x 0,5 h, e não o dobro
    assert fec == pytest.approx(3.0)
    assert total == pytest.approx(6.0 + 1.2)  # DECIND + DECINE
    assert meses == 12
    assert cli == pytest.approx(100)


def test_cidade_e_media_ponderada_pelos_clientes(base):
    dec = base.execute("SELECT dec FROM mun_ano WHERE mun = ? AND ano = 2025", [SOROCABA]).fetchone()[0]
    # Conjunto 1: todas as quedas em Sorocaba (parte 1). Conjunto 2: sem quedas com
    # município, então divide igualmente entre Sorocaba e Votorantim (parte 0,5).
    assert dec == pytest.approx((6 * 100 + 12 * 150) / 250)
    # Votorantim só tem o conjunto 2.
    dec_v = base.execute("SELECT dec FROM mun_ano WHERE mun = ? AND ano = 2025", [VOTORANTIM]).fetchone()[0]
    assert dec_v == pytest.approx(12)
    assert dados.ano_referencia(base) == (2025, 2026, 10)  # novembro do conjunto 3 fica de fora
    assert base.execute("SELECT meses FROM conj_ano WHERE conj = 3 AND ano = 2026").fetchone()[0] == 10


def test_limites_com_virgula(base):
    assert base.execute("SELECT lim_dec, lim_fec FROM lim WHERE conj = 2 AND ano = 2025").fetchone() == (10.0, 0.0)


def test_tarifa_vigente_residencial(base):
    rs, ant = base.execute("SELECT rs_kwh, rs_kwh_anterior FROM tarifa").fetchone()
    assert rs == pytest.approx((430.40 + 328.42) / 1000)
    assert ant == pytest.approx(0.68)


def test_interrupcoes_filtradas(base):
    ocs = dict(base.execute("SELECT oc, ch FROM intr").fetchall())
    assert set(ocs) == {"A", "B"}  # sem inadimplência e sem queda de 2 minutos
    assert ocs["A"] == pytest.approx(200)
    assert base.execute("SELECT motivo FROM intr WHERE oc = 'B'").fetchone()[0] == "Desligamento programado"


def test_corta_meses_incompletos_no_fim():
    con = duckdb.connect()
    con.execute("CREATE TABLE intr (ano INT, mes INT, ch DOUBLE)")
    con.execute("INSERT INTO intr VALUES (2026,1,100),(2026,2,120),(2026,3,90),(2026,4,110),(2026,5,20),(2026,6,5)")
    assert dados.cortes_meses(con) == {2026: 4}


def test_paginas(base, tmp_path):
    d = montar(base, 2025, 2026)
    soro = d["municipios"][SOROCABA]
    assert soro["causas"][2025][0][0] == "Árvores e vegetação"
    assert soro["ocorrencias"][0]["clientes"] == 50
    html = pagina_cidade(soro, d | {"tarifa_media": 0.7}, "https://exemplo.com")
    assert "Falta de energia em Sorocaba" in html
    assert "9 h 36 min" in html  # média ponderada de 2025
    assert "R$ 0,759" in html
    assert "https://fora-do-ar.clients.zenifra.com/cidade/sorocaba-sp/" in html
    assert "acima do limite" in html  # conjunto 1: 6 h contra limite de 5 h
    vazio = pagina_cidade(d["municipios"][3500105], d | {"tarifa_media": 0.7}, "https://exemplo.com")
    assert "não publica indicadores" in vazio

    (tmp_path / "site" / "assets").mkdir(parents=True)
    (tmp_path / "site" / "assets" / "mapa.js").write_text("// mapa")
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "ibge-malha.json").write_text('{"type":"Topology","objects":{}}')
    saida = tmp_path / "site"
    assert gerar_site(d, saida, cache, "https://exemplo.com", "2026-12-10") == 3
    assert (saida / "cidade" / "sorocaba-sp" / "index.html").exists()
    assert (saida / "estado" / "sp" / "index.html").exists()
    resumo = json.loads((saida / "data" / "resumo.json").read_text())
    assert resumo["ref"] == 2025 and resumo["mesesAtual"] == 10
    assert "https://exemplo.com/cidade/votorantim-sp/" in (saida / "sitemap.xml").read_text()
    assert '/assets/mapa.js?v=' in (saida / "index.html").read_text()
