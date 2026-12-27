"""Consumo de energia: país e estados (EPE), casas por distribuidora (ANEEL/SAMP),
empresas e setor público por cidade (ANEEL/BDGD), energia solar (ANEEL) e IBGE.

O que é medido e o que é estimado:
- medido: tudo que vem da EPE, a média por casa de cada distribuidora e o consumo
  das pessoas jurídicas de cada cidade;
- estimado: o consumo das casas de cada cidade, porque a ANEEL não publica esse
  número. Ver estimar_casas().
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

from .dados import _q, slug
from .formato import NOMES_UF

CLASSES_EPE = {"casas": "RESIDENCIAL", "industria": "INDUSTRIAL", "comercio": "COMERCIAL", "outros": "OUTROS"}
CLASSES_BDGD = {
    "industria": "Indústria", "comercio": "Comércio e serviços", "rural": "Agro",
    "publico": "Poder público", "servico": "Água, esgoto e transporte",
    "outros": "Outros",
}
MESES_EPE = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
HORAS_ANO = 8760

# Média por casa fora desta faixa (kWh por mês) é erro de envio da distribuidora.
FAIXA_CASA = (40, 600)

# Mais da metade das casas com painel é sinal de cadastro na cidade errada que o CEP não resolveu.
SOLAR_PCT_MAX = 50

# Cidade com menos de um terço dos comércios por casa que é normal no estado: a
# distribuidora não declarou todas as empresas. Em 2025, a Light só declarou as grandes.
PJ_COBERTURA_MINIMA = 1 / 3


# ----------------------------------------------------------------------- EPE

def _aba_epe(aba) -> dict[str, dict[tuple[int, int], float]]:
    """Aba "... POR UF": {UF ou 'BR': {(ano, mês): valor}}."""
    linhas = list(aba.iter_rows(values_only=True))
    topo = next(i for i, l in enumerate(linhas) if str(l[1] or "").strip() == "JAN" or "JAN" in l[1:4])
    colunas = {}
    for i, (ano, mes) in enumerate(zip(linhas[topo - 1], linhas[topo])):
        ano = str(ano or "").strip().rstrip("*")
        if ano.isdigit() and str(mes).strip() in MESES_EPE:
            colunas[i] = (int(ano), MESES_EPE.index(str(mes).strip()) + 1)
    ufs = {slug(n): uf for uf, n in NOMES_UF.items()} | {"total-por-uf": "BR"}
    saida = {}
    for l in linhas[topo + 1:]:
        uf = ufs.get(slug(str(l[0] or "")))
        if uf:
            saida[uf] = {am: float(l[i]) for i, am in colunas.items()
                         if i < len(l) and isinstance(l[i], (int, float)) and l[i] > 0}
    faltam = set(ufs.values()) - set(saida)
    if faltam:
        raise RuntimeError(f"EPE: faltam {sorted(faltam)} na aba {aba.title}")
    return saida


def ler_epe(xlsx: Path) -> dict:
    """{UF: {"total"|classe|"ligacoes": {(ano, mês): MWh ou nº de ligações}}}."""
    import openpyxl
    w = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    abas = {"total": "CONSUMO POR UF", "ligacoes": "CONSUMIDORES RES. POR UF"}
    abas |= {c: f"CONSUMO {n} POR UF" for c, n in CLASSES_EPE.items()}
    out: dict[str, dict] = defaultdict(dict)
    for chave, aba in abas.items():
        for uf, serie in _aba_epe(w[aba]).items():
            out[uf][chave] = serie
    return dict(out)


def ultimos_meses(serie: dict[tuple[int, int], float], fim: tuple[int, int], n: int = 12) -> list[tuple[int, int]]:
    a, m = fim
    meses = []
    for _ in range(n):
        meses.append((a, m))
        a, m = (a, m - 1) if m > 1 else (a - 1, 12)
    return meses[::-1]


def resumo_uf(e: dict, fim: tuple[int, int], pop: float | None) -> dict:
    ult = ultimos_meses(e["total"], fim)
    ant = [(a - 1, m) for a, m in ult]
    soma = lambda s, ms: sum(s.get(k, 0) for k in ms)
    total, antes = soma(e["total"], ult), soma(e["total"], ant)
    casas = soma(e["casas"], ult)
    lig = soma(e["ligacoes"], ult) / 12
    anos: dict[int, dict] = {}
    for a in sorted({a for a, _ in e["total"]}):
        ms = [(a, m) for m in range(1, 13)]
        if all(k in e["total"] for k in ms):
            anos[a] = {c: soma(e[c], ms) for c in CLASSES_EPE} | {"total": soma(e["total"], ms)}
    return {
        "mwh": total, "variacao": 100 * (total / antes - 1) if antes else None,
        "classes": {c: soma(e[c], ult) for c in CLASSES_EPE},
        "ligacoes": lig, "casa": 1000 * casas / lig / 12 if lig else None,
        "por_pessoa": 1000 * total / pop if pop else None,
        "casa_meses": [[a, m, 1000 * e["casas"][(a, m)] / e["ligacoes"][(a, m)]] for a, m in ult
                       if e["ligacoes"].get((a, m)) and (a, m) in e["casas"]],
        "anos": anos,
    }


# ------------------------------------------------------------- distribuidoras

def ler_samp(con, parquets: list[Path]) -> tuple[dict[str, float], tuple[int, int] | None]:
    """Média por casa (kWh por mês) de cada distribuidora nos últimos 12 meses completos.

    A chave "BR" traz a média do país, calculada do mesmo jeito.

    Só entram casas sem geração própria: quem tem painel solar aparece na base com o
    consumo já descontado, e isso puxaria a média para baixo.
    """
    if not parquets:
        return {}, None
    arquivos = "[" + ", ".join(_q(p) for p in parquets) + "]"
    con.execute(f"""
        CREATE OR REPLACE TABLE casa_mes AS
        SELECT lpad(NumCNPJAgenteDistribuidora::VARCHAR, 14, '0') AS cnpj,
               year(DatCompetencia) AS ano, month(DatCompetencia) AS mes,
               sum(VlrMercado) FILTER (WHERE DscDetalheMercado = 'Energia TUSD (kWh)') AS kwh,
               sum(VlrMercado) FILTER (WHERE lower(DscDetalheMercado) = 'número de consumidores') AS casas
        FROM read_parquet({arquivos}, union_by_name=true)
        WHERE DscClasseConsumoMercado = 'Residencial'
          AND NomTipoMercado IN ('Regular', 'Sistema Isolado - Regular')
        GROUP BY 1, 2, 3
    """)
    # O último mês só vale quando quase todas as distribuidoras já enviaram.
    fim = con.execute("""
        WITH n AS (SELECT ano, mes, count(*) AS n FROM casa_mes WHERE kwh > 0 AND casas > 0 GROUP BY 1, 2)
        SELECT ano, mes FROM n WHERE n >= 0.9 * (SELECT max(n) FROM n) ORDER BY 1 DESC, 2 DESC LIMIT 1
    """).fetchone()
    if not fim:
        return {}, None
    out: dict[str, float] = {}
    tot_kwh = tot_casas = 0.0
    for cnpj, kwh, casas, n in con.execute("""
        SELECT cnpj, sum(kwh), sum(casas), count(*) FROM casa_mes
        WHERE kwh > 0 AND casas > 0 AND ano * 12 + mes BETWEEN ? - 11 AND ?
        GROUP BY 1""", [fim[0] * 12 + fim[1]] * 2).fetchall():
        media = kwh / casas
        if n >= 10 and FAIXA_CASA[0] <= media <= FAIXA_CASA[1]:
            out[cnpj] = media
            tot_kwh += kwh
            tot_casas += casas
    if tot_casas:
        out["BR"] = tot_kwh / tot_casas
    return out, (fim[0], fim[1])


# ----------------------------------------------------------------------- IBGE

def ler_sidra(caminho: Path) -> tuple[dict[int, float], int]:
    linhas = json.loads(caminho.read_text(encoding="utf-8"))[1:]
    valores = {int(l["D1C"]): float(l["V"]) for l in linhas if l["V"].replace(".", "", 1).isdigit()}
    return valores, int(linhas[0]["D3N"])


# ------------------------------------------------------------- energia solar

def ler_solar(con, parquet: Path, ibge_json: Path) -> dict[int, dict]:
    """Sistemas solares por cidade.

    Parte dos cadastros está na cidade errada: Ladainha (MG), com 4.700 casas, tem mais
    de 4 mil sistemas com CEP de Uberlândia, na outra ponta do estado. O sistema vai para outra cidade, de outra região do país, quando na mesma faixa de CEP
    (5 primeiros dígitos):
    - a maioria dos sistemas é dessa outra região (vai para a cidade dela com mais sistemas); ou
    - o nome da cidade cadastrada termina com o nome dela, no mesmo estado
      ("São José da Varginha" com CEP de "Varginha") e aquela é a faixa principal dela.
    """
    con.execute("CREATE OR REPLACE TABLE regiao (mun INT, regiao INT, nome VARCHAR)")
    con.executemany("INSERT INTO regiao VALUES (?, ?, ?)", [
        (int(m["id"]), int(m["regiao-imediata"]["regiao-intermediaria"]["id"]), slug(m["nome"]))
        for m in json.loads(ibge_json.read_text(encoding="utf-8"))])
    con.execute(f"""
        CREATE OR REPLACE TABLE solar AS
        WITH g AS (
          SELECT CodMunicipioIbge::INT AS mun, left(lpad(trim(CodCEP), 8, '0'), 5) AS cep,
                 year(DthAtualizaCadastralEmpreend) AS ano, MdaPotenciaInstaladaKW AS kw,
                 -- Só painel na própria casa: há fazendas solares registradas em nome de residências.
                 trim(CodClasseConsumo) IN ('RE', 'REBR')
                   AND DscModalidadeHabilitado = 'Geracao na propria UC' AS casa
          FROM read_parquet({_q(parquet)})
          WHERE trim(SigTipoGeracao) = 'UFV' AND CodMunicipioIbge IS NOT NULL
        ), n AS (SELECT cep, mun, count(*) AS n FROM g GROUP BY 1, 2
        ), casa3 AS (  -- faixa de CEP principal de cada cidade (3 primeiros dígitos)
          SELECT mun, arg_max(c3, n) AS c3 FROM (SELECT mun, left(cep, 3) AS c3, sum(n) AS n FROM n GROUP BY 1, 2) GROUP BY 1
        ), nome AS (
          SELECT a.cep, a.mun, arg_max(b.mun, b.n) AS dona
          FROM n a JOIN regiao ra ON ra.mun = a.mun
          JOIN n b ON b.cep = a.cep AND b.n >= 0.25 * a.n AND b.mun // 100000 = a.mun // 100000
          JOIN casa3 ON casa3.mun = b.mun AND casa3.c3 = left(a.cep, 3)
          JOIN regiao rb ON rb.mun = b.mun AND rb.regiao <> ra.regiao
          WHERE ends_with(ra.nome, '-' || rb.nome)
          GROUP BY 1, 2
        ), n2 AS (  -- depois da troca pelo nome
          SELECT n.cep, n.mun, coalesce(nome.dona, n.mun) AS cidade, n.n
          FROM n LEFT JOIN nome USING (cep, mun)
        ), t AS (
          SELECT cep, arg_max(dona, soma) AS dona, arg_max(regiao, soma) AS regiao, max(soma) AS maior, sum(soma) AS total
          FROM (SELECT cep, regiao, arg_max(cidade, n) AS dona, sum(n) AS soma
                FROM n2 JOIN regiao r ON r.mun = n2.cidade GROUP BY 1, 2) GROUP BY 1
        ), certo AS (
          SELECT n2.cep, n2.mun,
                 CASE WHEN t.maior > 0.5 * t.total AND r.regiao <> t.regiao THEN t.dona ELSE n2.cidade END AS cidade
          FROM n2 JOIN t USING (cep) JOIN regiao r ON r.mun = n2.cidade)
        SELECT coalesce(c.cidade, g.mun) AS mun, g.ano, count(*) AS n, count(*) FILTER (WHERE casa) AS casas,
               sum(kw) AS kw, count(*) FILTER (WHERE c.cidade <> g.mun) AS trocados
        FROM g LEFT JOIN certo c ON c.cep = g.cep AND c.mun = g.mun GROUP BY 1, 2""")
    return {mun: {"sistemas": n, "casas": c, "kw": kw, "anos": dict(zip(anos, kws))}
            for mun, n, c, kw, anos, kws in con.execute("""
        SELECT mun, sum(n)::BIGINT, sum(casas)::BIGINT, sum(kw), list(ano ORDER BY ano), list(kw ORDER BY ano)
        FROM solar GROUP BY 1""").fetchall()}


# ---------------------------------------------------------------------- BDGD

def ler_bdgd(pasta: Path) -> tuple[dict[int, dict], dict]:
    """Consumo das empresas e do setor público por cidade.

    A iluminação das ruas fica de fora: quase nenhuma distribuidora declara (vem 1,3 TWh
    de uns 13), e somar só onde há dado distorceria a comparação entre cidades.
    """
    meta = json.loads((pasta / "bdgd.json").read_text(encoding="utf-8"))
    out: dict[int, dict] = defaultdict(dict)
    with open(pasta / "bdgd-municipios.csv", encoding="utf-8", newline="") as f:
        for l in csv.DictReader(f):
            if l["classe"] == "iluminacao":
                continue
            out[int(l["mun"])][l["classe"]] = {"ligacoes": int(l["ligacoes"]), "kwh": float(l["kwh"]),
                                                "kwh_alta": float(l["kwh_alta"])}
    return dict(out), meta


def pj_incompletas(bdgd: dict[int, dict], dom: dict[int, float], ufs: dict[int, str]) -> set[int]:
    """Cidades em que a base de empresas está pela metade, pelo número de comércios por domicílio."""
    por_uf: dict[str, dict[int, float]] = defaultdict(dict)
    for cod, uf in ufs.items():
        if dom.get(cod):
            por_uf[uf][cod] = bdgd.get(cod, {}).get("comercio", {}).get("ligacoes", 0) / dom[cod]
    return {cod for cidades in por_uf.values() for cod, x in cidades.items()
            if x < PJ_COBERTURA_MINIMA * median(cidades.values())}


# ----------------------------------------------------------------- cruzamento

def media_casa(m: dict, samp: dict[str, float], uf: dict) -> tuple[float | None, str]:
    """Média por casa na cidade: a das distribuidoras que a atendem, com peso pelos clientes."""
    com = [(samp[x["cnpj"]], max(x["clientes"], 1)) for x in m["distribuidoras"] if x["cnpj"] in samp]
    if com:
        return sum(k * n for k, n in com) / sum(n for _, n in com), "distribuidora"
    return uf.get("casa"), "estado"


def estimar_casas(domicilios: float | None, ligacoes_por_domicilio: float, casa_mes: float | None) -> float | None:
    """kWh por ano das casas de uma cidade.

    Domicílios ocupados do Censo x ligações residenciais por domicílio no estado
    x média por casa da distribuidora.
    """
    if not domicilios or not casa_mes:
        return None
    return domicilios * ligacoes_por_domicilio * casa_mes * 12


def montar_consumo(con, d: dict, cache: Path, pasta_dados: Path, ano_atual: int) -> None:
    """Acrescenta d["consumo"] (país e estados) e m["consumo"] em cada cidade."""
    epe = ler_epe(cache / "epe.xlsx")
    samp, samp_fim = ler_samp(con, [p for a in (ano_atual - 1, ano_atual)
                                    if (p := cache / f"samp-{a}.parquet").exists()])
    pop, ano_pop = ler_sidra(cache / "ibge-populacao.json")
    dom, ano_dom = ler_sidra(cache / "ibge-domicilios.json")
    pib, ano_pib = ler_sidra(cache / "ibge-pib.json")
    solar = ler_solar(con, cache / "geracao.parquet", cache / "ibge-municipios.json")
    bdgd, meta = ler_bdgd(pasta_dados)
    ano_pj = int(meta["posicao"][:4])

    por_uf: dict[str, list[dict]] = defaultdict(list)
    for m in d["municipios"].values():
        por_uf[m["uf"]].append(m)
        por_uf["BR"].append(m)

    incompletas = pj_incompletas(bdgd, dom, {m["cod"]: m["uf"] for m in d["municipios"].values()})

    fim = max(epe["BR"]["total"])
    estados = {}
    for uf, cidades in por_uf.items():
        soma = lambda t: sum(t.get(m["cod"], 0) for m in cidades)
        e = resumo_uf(epe[uf], fim, soma(pop))
        e["domicilios"] = soma(dom)
        e["ligacoes_por_domicilio"] = e["ligacoes"] / e["domicilios"] if e["domicilios"] else 1.0
        s = [solar[m["cod"]] for m in cidades if m["cod"] in solar]
        e["solar"] = {"sistemas": sum(x["sistemas"] for x in s), "casas": sum(x["casas"] for x in s),
                      "kw": sum(x["kw"] for x in s)}
        anos: dict[int, float] = defaultdict(float)
        for x in s:
            for a, kw in x["anos"].items():
                anos[a] += kw
        e["solar"]["anos"] = dict(sorted(anos.items()))
        e["solar"]["pct"] = 100 * e["solar"]["casas"] / e["ligacoes"] if e["ligacoes"] else None
        com = [m["cod"] for m in cidades if m["cod"] in bdgd and m["cod"] not in incompletas]
        kwh = sum(c["kwh"] for cod in com for c in bdgd[cod].values())
        e["pj"] = {"kwh": kwh, "por_pessoa": kwh / sum(pop.get(c, 0) for c in com) if com else None,
                   "por_pib": kwh / sum(pib.get(c, 0) for c in com) if com and sum(pib.get(c, 0) for c in com) else None}
        # Tarifa média do estado, com peso pelos clientes de cada distribuidora.
        t = [(x["rs_kwh"], x["clientes"]) for m in cidades for x in m["distribuidoras"] if x["rs_kwh"]]
        e["tarifa"] = sum(r * n for r, n in t) / sum(n for _, n in t) if t and sum(n for _, n in t) else None
        estados[uf] = e

    for m in d["municipios"].values():
        for x in m["distribuidoras"]:
            x["casa"] = samp.get(x["cnpj"])
        cod, uf = m["cod"], estados[m["uf"]]
        casa, origem = media_casa(m, samp, uf)
        classes = bdgd.get(cod, {})
        pj = sum(c["kwh"] for c in classes.values())
        completo = pj and cod not in incompletas
        casas = estimar_casas(dom.get(cod), uf["ligacoes_por_domicilio"], casa)
        s = solar.get(cod)
        ligacoes = (dom.get(cod) or 0) * uf["ligacoes_por_domicilio"]
        ref = m["anos"].get(ano_pj)
        c = {
            "casa": casa, "casa_origem": origem,
            "casa_brasil": samp.get("BR") if origem == "distribuidora" else estados["BR"]["casa"], "pop": pop.get(cod), "domicilios": dom.get(cod), "pib": pib.get(cod),
            "pj": pj or None, "pj_incompleto": cod in incompletas, "casas_kwh": casas,
            "classes": sorted(((k, v["ligacoes"], v["kwh"]) for k, v in classes.items()), key=lambda x: -x[2]),
            "pj_por_pessoa": pj / pop[cod] if completo and pop.get(cod) else None,
            # PIB em mil reais: kWh por R$ 1.000.
            "pj_por_pib": pj / pib[cod] if completo and pib.get(cod) else None,
            "solar": s and {k: s[k] for k in ("sistemas", "casas", "kw")},
            "solar_pct": 100 * s["casas"] / ligacoes if s and ligacoes else None,
            "nao_entregue": None,
        }
        if (c["solar_pct"] or 0) > SOLAR_PCT_MAX:
            c["solar_pct"] = None
        if completo and casas and ref and ref["meses"] == 12 and ref["dec_total"]:
            # Quem é ligado em alta tensão não depende da rede dos bairros, onde o DEC é medido.
            alta = sum(x["kwh_alta"] for x in classes.values())
            c["nao_entregue"] = (pj - alta + casas) / HORAS_ANO * ref["dec_total"]
        m["consumo"] = c

    for campo, chave in (("solar_pct", "pos_solar"), ("pj_por_pessoa", "pos_pj")):
        for uf, cidades in por_uf.items():
            if uf == "BR":
                continue
            com = sorted((m for m in cidades if m["consumo"][campo]), key=lambda m: -m["consumo"][campo])
            for i, m in enumerate(com, 1):
                m["consumo"][chave] = (i, len(com))

    d["consumo"] = {"estados": estados, "fim": fim, "samp_fim": samp_fim, "ano_pj": ano_pj,
                    "ano_pop": ano_pop, "ano_dom": ano_dom, "ano_pib": ano_pib,
                    "bdgd": meta["tensoes"], "pj_incompletas": len(incompletas), "distribuidoras": len(samp) - ("BR" in samp)}
