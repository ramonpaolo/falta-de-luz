"""Consumo das empresas e do setor público por cidade, a partir da BDGD da ANEEL.

A ANEEL publica, uma vez por ano, cada unidade consumidora de pessoa jurídica com o
consumo de cada mês e o código IBGE da cidade. São mais de 10 milhões de linhas
(cerca de 6 GB), então o resultado somado fica guardado em dados/ e só é refeito
quando a ANEEL publica uma base nova:

    python -m pipeline.bdgd --cache cache --saida dados
"""

from __future__ import annotations

import argparse
import json
import os
import zipfile
from pathlib import Path

from .dados import _q, conectar

DATASET = "base-de-dados-geografica-da-distribuidora-bdgd"
ARQUIVOS = {"AT": "UCAT_PJ.csv", "MT": "UCMT_PJ.csv", "BT": "UCBT_PJ.zip"}

MESES = [f"{i:02d}" for i in range(1, 13)]
ENERGIA = {
    "AT": [f"ENE_{p}_{m}" for p in "PF" for m in MESES],  # ponta e fora de ponta
    "MT": [f"ENE_{m}" for m in MESES],
    "BT": [f"ENE_{m}" for m in MESES],
}

# Uma ligação de baixa tensão vai até 75 kW: 24 horas por dia, dá 0,66 GWh por ano.
# Acima de 2 GWh é erro de digitação (há ligação de 2 kW com 117 GWh). A iluminação
# pública fica de fora do corte, porque uma só ligação pode somar a cidade toda.
LIMITE_BT_KWH = 2_000_000

# Atividade "distribuição de energia elétrica": quase tudo é o ponto em que uma distribuidora
# entrega energia a outra. Contar aqui e de novo nos clientes da outra dobraria o consumo.
CNAE_DISTRIBUICAO = "3514"

# Muda quando a regra da soma muda, para refazer mesmo sem base nova da ANEEL.
REGRA = 2

CLASSE_SQL = """CASE
    WHEN c LIKE 'IN%' THEN 'industria'
    WHEN c LIKE 'CO%' THEN 'comercio'
    WHEN c LIKE 'RU%' THEN 'rural'
    WHEN c LIKE 'PP%' THEN 'publico'
    WHEN c LIKE 'IP%' THEN 'iluminacao'
    WHEN c LIKE 'SP%' OR c LIKE 'CSPS%' THEN 'servico'
    ELSE 'outros' END"""


SO_ASCII = bytes(b if b < 0x80 else ord("?") for b in range(256))


def so_ascii(origem, destino: Path) -> None:
    """Os arquivos misturam codificações de texto. As colunas usadas aqui não têm acento."""
    with open(destino, "wb") as f:
        while bloco := origem.read(1 << 22):
            f.write(bloco.translate(SO_ASCII))


def ler_tensao(con, tensao: str, csv: Path) -> None:
    """Soma o consumo de um dos arquivos por cidade e classe, na tabela uc."""
    con.execute("""CREATE TABLE IF NOT EXISTS uc (tensao VARCHAR, mun INT, classe VARCHAR,
                   ligacoes BIGINT, kwh DOUBLE, fora BIGINT, fora_kwh DOUBLE, repasse_kwh DOUBLE)""")
    soma = " + ".join(f"coalesce(TRY_CAST(replace({c}, ',', '.') AS DOUBLE), 0)" for c in ENERGIA[tensao])
    absurdo = f"kwh > {LIMITE_BT_KWH} AND classe <> 'iluminacao'" if tensao == "BT" else "false"
    con.execute(f"""
        INSERT INTO uc
        WITH l AS (
          SELECT TRY_CAST(MUN AS INT) AS mun, coalesce(CLAS_SUB, '') AS c, {soma} AS kwh,
                 coalesce(regexp_replace(CNAE, '[^0-9]', '', 'g') LIKE '{CNAE_DISTRIBUICAO}%', false) AS repasse
          FROM read_csv({_q(csv)}, delim=';', header=true, all_varchar=true, quote='',
                        strict_mode=false, ignore_errors=true)
        ), k AS (SELECT mun, {CLASSE_SQL} AS classe, kwh, repasse FROM l WHERE mun IS NOT NULL AND kwh > 0)
        SELECT '{tensao}', mun, classe,
               count(*) FILTER (WHERE NOT repasse AND NOT ({absurdo})),
               coalesce(sum(kwh) FILTER (WHERE NOT repasse AND NOT ({absurdo})), 0),
               count(*) FILTER (WHERE NOT repasse AND {absurdo}),
               coalesce(sum(kwh) FILTER (WHERE NOT repasse AND {absurdo}), 0),
               coalesce(sum(kwh) FILTER (WHERE repasse), 0)
        FROM k GROUP BY 2, 3
    """)


def gravar(con, saida: Path, meta: dict) -> dict:
    saida.mkdir(parents=True, exist_ok=True)
    con.execute(f"""COPY (
        SELECT mun, classe, sum(ligacoes)::BIGINT AS ligacoes, round(sum(kwh))::BIGINT AS kwh,
               coalesce(round(sum(kwh) FILTER (WHERE tensao = 'AT')), 0)::BIGINT AS kwh_alta
        FROM uc GROUP BY 1, 2 HAVING sum(ligacoes) > 0 ORDER BY 1, 2
    ) TO {_q(saida / 'bdgd-municipios.csv')} (HEADER, DELIMITER ',')""")
    por_tensao = {t: {"ligacoes": n, "gwh": round(k / 1e6, 1), "descartadas": f, "descartadas_gwh": round(fk / 1e6, 1),
                      "repasse_gwh": round(r / 1e6, 1)}
                  for t, n, k, f, fk, r in con.execute("""
                      SELECT tensao, sum(ligacoes)::BIGINT, sum(kwh), sum(fora)::BIGINT, sum(fora_kwh), sum(repasse_kwh)
                      FROM uc GROUP BY 1 ORDER BY 1""").fetchall()}
    meta = meta | {"tensoes": por_tensao}
    (saida / "bdgd.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return meta


def atualizar(cache: Path, saida: Path, memoria: str = "5GB") -> bool:
    """Refaz dados/ se a ANEEL publicou uma BDGD nova. Devolve se refez."""
    import re

    from .fontes import CKAN, baixar, ler
    recursos = {x["name"]: x for x in json.loads(ler(CKAN + DATASET))["result"]["resources"]}
    versao = {t: recursos[n]["last_modified"] for t, n in ARQUIVOS.items()}
    atual = saida / "bdgd.json"
    antes = json.loads(atual.read_text(encoding="utf-8")) if atual.exists() else {}
    if (antes.get("versao"), antes.get("regra")) == (versao, REGRA):
        print("BDGD: sem novidade")
        return False
    posicao = re.search(r"(\d{2})/(\d{2})/(\d{4})", recursos[ARQUIVOS["BT"]].get("description") or "")
    if not posicao:
        raise RuntimeError("BDGD: não achei a data da posição na descrição do arquivo")

    con = conectar(memoria)
    cache.mkdir(parents=True, exist_ok=True)
    for tensao, nome in ARQUIVOS.items():
        print(f"BDGD: {nome}")
        arq = cache / nome
        if not arq.exists():
            baixar(recursos[nome]["url"], arq)
        csv = cache / f"bdgd-{tensao}.csv"
        if arq.suffix == ".zip":
            with zipfile.ZipFile(arq) as z, z.open(z.namelist()[0]) as origem:
                so_ascii(origem, csv)
        else:
            with open(arq, "rb") as origem:
                so_ascii(origem, csv)
        arq.unlink()
        ler_tensao(con, tensao, csv)
        csv.unlink()
    d, m, a = posicao.groups()
    print(json.dumps(gravar(con, saida, {"posicao": f"{a}-{m}-{d}", "versao": versao, "regra": REGRA}), ensure_ascii=False, indent=1))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--saida", default="dados")
    a = ap.parse_args()
    atualizar(Path(a.cache), Path(a.saida), os.environ.get("DUCKDB_MEMORIA") or "5GB")
