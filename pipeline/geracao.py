"""De onde vem a energia: usinas (ANEEL), geração medida e troca entre regiões (ONS).

A energia de todas as usinas se mistura na rede, então não dá para dizer de qual usina
vem a luz de uma cidade. O que os dados mostram é quais usinas ficam em cada cidade,
quanto cada estado gera e quanto cada região do sistema gera, usa e troca com as outras.
"""

from __future__ import annotations

import csv
import datetime as dt
import re
from collections import defaultdict
from pathlib import Path

from .dados import _q, slug
from .formato import NOMES_UF

FONTES = {
    "agua": "Água (hidrelétricas)", "vento": "Vento", "sol": "Sol", "gas": "Gás natural",
    "nuclear": "Nuclear", "fossil": "Carvão e óleo", "bio": "Biomassa e outras térmicas",
}
# Quatro grupos, para os gráficos em que sete cores não se distinguem.
GRUPOS = {"agua": "Água", "termica": "Térmicas e nuclear", "vento": "Vento", "sol": "Sol"}
GRUPO_DE = {"agua": "agua", "vento": "vento", "sol": "sol"}  # o resto é térmica

# Regiões do sistema interligado, como o ONS divide. Não são as regiões do IBGE.
REGIOES = {"SE": "Sudeste e Centro-Oeste", "NE": "Nordeste", "S": "Sul", "N": "Norte"}
REGIAO_DA_UF = {uf: "SE" for uf in NOMES_UF} | {
    uf: r for r, ufs in {"N": "AM AP MA PA RR TO", "NE": "AL BA CE PB PE PI RN SE", "S": "PR RS SC"}.items()
    for uf in ufs.split()}
# Estados com cidades e vilas fora da rede nacional, que usam usinas próprias.
COM_ISOLADOS = {"AC", "AM", "AP", "MT", "PA", "PE", "RO", "RR"}

MAPA_MINIMO_MW = 5

# Cidades com grafia antiga ou trocada no cadastro de usinas.
GRAFIAS = {
    ("chiapeta", "RS"): "chiapetta", ("iaurete", "AM"): "sao-gabriel-da-cachoeira", ("vila-bittencourt", "AM"): "japura",
    ("acu", "RN"): "assu", ("ares", "RN"): "arez", ("armacao-de-buzios", "RJ"): "armacao-dos-buzios",
    ("trajano-de-morais", "RJ"): "trajano-de-moraes", ("lagoa-do-itaenga", "PE"): "lagoa-de-itaenga",
    ("santana-do-livramento", "RS"): "sant-ana-do-livramento", ("bataipora", "MS"): "bataypora",
    ("embu", "SP"): "embu-das-artes", ("ipaucu", "SP"): "ipaussu", ("moji-das-cruzes", "SP"): "mogi-das-cruzes",
    ("moji-mirim", "SP"): "mogi-mirim", ("lagoas", "MG"): "sete-lagoas", ("poxoreo", "MT"): "poxoreu",
    ("santo-antonio-do-leverger", "MT"): "santo-antonio-de-leverger", ("alto-alegre-do-parecis", "RO"): "alto-alegre-dos-parecis",
}
NOMES_USINA = {
    "UTN.UR.RJ.000101": "Angra 2", "UTN.UR.RJ.000100": "Angra 1", "UHE.PH.PR.001161": "Itaipu",
}


def grupo(fonte: str) -> str:
    return GRUPO_DE.get(fonte, "termica")


def fonte_siga(origem: str, combustivel: str) -> str:
    """Fonte de uma usina no cadastro da ANEEL."""
    o = slug(origem)
    if o == "fossil":
        return "gas" if slug(combustivel) == "gas-natural" else "fossil"
    return {"hidrica": "agua", "undi-eletrica": "agua", "eolica": "vento", "solar": "sol", "nuclear": "nuclear"}.get(o, "bio")


FONTE_ONS_SQL = """CASE
    WHEN nom_tipousina LIKE 'HIDRO%' THEN 'agua'
    WHEN nom_tipousina LIKE 'E_LI%' THEN 'vento'
    WHEN nom_tipousina LIKE 'FOTO%' THEN 'sol'
    WHEN nom_tipousina LIKE 'NUCL%' THEN 'nuclear'
    WHEN nom_tipocombustivel LIKE 'G_s%' THEN 'gas'
    WHEN nom_tipocombustivel LIKE 'Carv%' OR nom_tipocombustivel LIKE '%leo%' THEN 'fossil'
    ELSE 'bio' END"""


def nome_usina(ceg: str, nome: str) -> str:
    """Sem os apelidos antigos e os nomes de engenheiros que vêm entre parênteses."""
    if ceg in NOMES_USINA:
        return NOMES_USINA[ceg]
    return re.sub(r"\s*\(\s*(Antiga|Antigo|Eng)[^)]*\)", "", nome).strip()


def tipo_usina(fonte: str, combustivel: str) -> str | None:
    """Combustível, para as térmicas: "Óleo Diesel" -> "Óleo diesel"; "Biogás - RU" -> "Biogás"."""
    if fonte not in ("fossil", "bio"):
        return None
    nome = re.sub(r"\s*-\s*\w+$", "", combustivel).strip().capitalize()
    return {"Bagaço de cana de açúcar": "Bagaço de cana"}.get(nome, nome) or None


def _num(texto: str) -> float:
    return float((texto or "0").replace(".", "").replace(",", ".") or 0)


def ler_siga(caminho: Path) -> list[dict]:
    """Usinas em operação no cadastro da ANEEL."""
    bruto = caminho.read_bytes()
    try:
        texto = bruto.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = bruto.decode("latin-1")
    out, vistos = [], set()
    for l in csv.DictReader(texto.splitlines(), delimiter=";"):
        if not slug(l["DscFaseUsina"]).startswith("operacao") or l["CodCEG"] in vistos:
            continue
        vistos.add(l["CodCEG"])
        mw = _num(l["MdaPotenciaFiscalizadaKw"]) / 1000
        if mw <= 0:
            continue
        cidades = []
        for c in l["DscMuninicpios"].split(","):
            nome, _, uf = c.strip().rpartition(" - ")
            if uf in NOMES_UF:
                cidades.append((GRAFIAS.get((slug(nome), uf), slug(nome)), uf))
        ceg = l["CodCEG"].split("-")[0]
        fonte = fonte_siga(l["DscOrigemCombustivel"], l["DscFonteCombustivel"])
        out.append({"ceg": ceg, "nome": nome_usina(ceg, l["NomEmpreendimento"]), "uf": l["SigUFPrincipal"],
                    "fonte": fonte, "tipo": tipo_usina(fonte, l["NomFonteCombustivel"]), "mw": mw, "cidades": cidades,
                    "lat": _num(l["NumCoordNEmpreendimento"]), "lon": _num(l["NumCoordEEmpreendimento"])})
    return out


def periodo(con, arquivos: list[Path]) -> tuple[dt.date, dt.date]:
    """Últimos 12 meses completos na base do ONS: (primeiro dia, dia seguinte ao fim)."""
    ultimo = con.execute(f"SELECT max(din_instante) FROM {_ler(arquivos)}").fetchone()[0]
    fim = (ultimo + dt.timedelta(hours=1)).date().replace(day=1)
    return fim.replace(year=fim.year - 1), fim


def _ler(arquivos: list[Path]) -> str:
    return "read_parquet([" + ", ".join(_q(a) for a in arquivos) + "], union_by_name=true)"


def ler_ons(con, cache: Path) -> dict:
    usinas = sorted(cache.glob("usinas-*.parquet"))
    balanco = sorted(cache.glob("balanco-*.parquet"))
    trocas = sorted(cache.glob("intercambio-*.parquet"))
    ini, fim = periodo(con, usinas)
    quando = f"din_instante >= DATE '{ini}' AND din_instante < DATE '{fim}'"
    num = lambda c: f"coalesce(TRY_CAST({c} AS DOUBLE), 0)"
    con.execute(f"""CREATE OR REPLACE TABLE ons_usina AS
        SELECT trim(id_subsistema) AS regiao, CASE WHEN id_estado = 'I' THEN 'PR' ELSE id_estado END AS uf,
               {FONTE_ONS_SQL} AS fonte, split_part(ceg, '-', 1) AS ceg, sum({num('val_geracao')}) AS mwh
        FROM {_ler(usinas)} WHERE {quando} GROUP BY ALL""")
    meses = con.execute(f"SELECT count(DISTINCT date_trunc('month', din_instante)) FROM {_ler(usinas)} WHERE {quando}").fetchone()[0]
    if meses != 12:
        raise RuntimeError(f"geração por usina: esperava 12 meses e vieram {meses}")
    por = lambda campo: con.execute(f"SELECT {campo}, fonte, sum(mwh) FROM ons_usina GROUP BY 1, 2").fetchall()
    estados: dict[str, dict] = defaultdict(dict)
    for uf, f, mwh in por("uf"):
        estados[uf][f] = mwh
    regioes: dict[str, dict] = {r: {"fontes": {}} for r in REGIOES}
    for r, f, mwh in por("regiao"):
        regioes[r]["fontes"][f] = mwh
    for r, carga, saldo in con.execute(f"""
            SELECT trim(id_subsistema), sum({num('val_carga')}), sum({num('val_intercambio')})
            FROM {_ler(balanco)} WHERE {quando} GROUP BY 1""").fetchall():
        if r in regioes:
            regioes[r] |= {"usa": carga, "saldo": saldo}  # saldo positivo: manda para fora
    liquido: dict[tuple[str, str], float] = defaultdict(float)
    for o, dest, mwh in con.execute(f"""
            SELECT trim(id_subsistema_origem), trim(id_subsistema_destino), sum({num('val_intercambiomwmed')})
            FROM {_ler(trocas)} WHERE {quando} GROUP BY 1, 2""").fetchall():
        a, b = sorted((o, dest))
        liquido[a, b] += mwh if (a, b) == (o, dest) else -mwh
    horas = con.execute(f"""
        SELECT hour(din_instante), avg({num('val_gerhidraulica')}), avg({num('val_gertermica')}),
               avg({num('val_gereolica')}), avg({num('val_gersolar')}), avg({num('val_carga')})
        FROM {_ler(balanco)} WHERE {quando} AND trim(id_subsistema) = 'SIN' GROUP BY 1 ORDER BY 1""").fetchall()
    return {
        "fim": ((fim - dt.timedelta(days=1)).year, (fim - dt.timedelta(days=1)).month),
        "estados": dict(estados), "regioes": regioes,
        "trocas": sorted(((a, b, v) if v >= 0 else (b, a, -v) for (a, b), v in liquido.items()), key=lambda t: -t[2]),
        "horas": [{"h": h, "agua": a, "termica": t, "vento": v, "sol": s, "usa": c} for h, a, t, v, s, c in horas],
        "por_ceg": dict(con.execute("SELECT ceg, sum(mwh) FROM ons_usina WHERE length(ceg) > 5 GROUP BY 1").fetchall()),
    }


def montar_geracao(con, d: dict, cache: Path) -> None:
    """Acrescenta d["geracao"] e m["usinas"] nas cidades que têm usina."""
    ons = ler_ons(con, cache)
    usinas = ler_siga(cache / "siga.csv")
    for u in usinas:
        u["mwh"] = ons["por_ceg"].get(u["ceg"])
    por_nome = {(slug(m["nome"]), m["uf"]): m for m in d["municipios"].values()}

    sem_cidade = 0
    for u in usinas:
        achadas = [por_nome[c] for c in u["cidades"] if c in por_nome]
        sem_cidade += not achadas
        u["cods"] = [m["cod"] for m in achadas]
        for m in achadas:
            m.setdefault("usinas", []).append(u)
    if sem_cidade > 0.02 * len(usinas):
        raise RuntimeError(f"usinas: {sem_cidade} de {len(usinas)} sem cidade reconhecida")
    for m in d["municipios"].values():
        m.get("usinas", []).sort(key=lambda u: -u["mw"])

    consumo = (d.get("consumo") or {}).get("estados", {})
    total = sum(sum(f.values()) for f in ons["estados"].values())
    estados = {}
    for uf in NOMES_UF:
        fontes = ons["estados"].get(uf, {})
        # Uma hidrelétrica na divisa aparece nos dois estados.
        do_estado = sorted((u for u in usinas if u["uf"] == uf or uf in {x for _, x in u["cidades"]}), key=lambda u: -u["mw"])
        estados[uf] = {
            "fontes": fontes, "mwh": sum(fontes.values()), "pct": 100 * sum(fontes.values()) / total,
            "pct_consumo": 100 * consumo[uf]["mwh"] / consumo["BR"]["mwh"] if uf in consumo else None,
            "usinas": do_estado[:8], "n": len(do_estado), "mw": sum(u["mw"] for u in do_estado),
        }
    brasil: dict[str, float] = defaultdict(float)
    for f in ons["estados"].values():
        for k, v in f.items():
            brasil[k] += v
    d["geracao"] = {
        "fim": ons["fim"], "brasil": dict(brasil), "mwh": total, "estados": estados, "regioes": ons["regioes"],
        "trocas": ons["trocas"], "horas": ons["horas"], "n": len(usinas), "mw": sum(u["mw"] for u in usinas),
        "maiores": sorted((u for u in usinas if u["mwh"]), key=lambda u: -u["mwh"])[:12],
        "mapa": [[u["nome"], u["uf"], list(GRUPOS).index(grupo(u["fonte"])), list(FONTES).index(u["fonte"]), round(u["mw"], 1),
                  round(u["lat"], 3), round(u["lon"], 3), d["municipios"][u["cods"][0]]["slug"] if u["cods"] else None]
                 for u in sorted(usinas, key=lambda u: -u["mw"])
                 if u["mw"] >= MAPA_MINIMO_MW and -34 < u["lat"] < 6 and -74 < u["lon"] < -32],
    }
