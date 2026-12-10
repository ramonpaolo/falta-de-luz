"""Monta, a partir das tabelas do DuckDB, os dados de cada página."""

from __future__ import annotations

from collections import defaultdict

from .dados import rotulo_causa


def _r(v, casas=2):
    return None if v is None else round(float(v), casas)


def montar(con, ref: int, atual: int) -> dict:
    anos = [a for (a,) in con.execute("SELECT DISTINCT ano FROM br_ano ORDER BY 1").fetchall()]

    brasil = {a: {"dec": _r(d), "fec": _r(f), "dec_total": _r(t), "meses": m}
              for a, d, f, t, m in con.execute(
                  "SELECT ano, dec, fec, dec_total, meses FROM br_ano").fetchall()}

    ufs: dict[str, dict] = defaultdict(dict)
    for uf, a, d, f, t in con.execute(
            "SELECT uf, ano, dec, fec, dec_total FROM uf_ano").fetchall():
        ufs[uf][a] = {"dec": _r(d), "fec": _r(f), "dec_total": _r(t)}

    municipios = {}
    for cod, nome, uf, slug in con.execute(
            "SELECT mun, nome, uf, slug FROM mun ORDER BY uf, nome").fetchall():
        municipios[cod] = {"cod": cod, "nome": nome, "uf": uf, "slug": slug,
                           "anos": {}, "conjuntos": {}, "distribuidoras": [],
                           "causas": {}, "ocorrencias": [], "meses": {}}

    for cod, a, d, f, t, ft, n, m in con.execute(
            "SELECT mun, ano, dec, fec, dec_total, fec_total, conjuntos, meses FROM mun_ano").fetchall():
        if cod in municipios:
            municipios[cod]["anos"][a] = {"dec": _r(d), "fec": _r(f), "dec_total": _r(t),
                                          "fec_total": _r(ft), "conjuntos": n, "meses": m}

    # Conjuntos (regiões) de cada cidade no ano de referência e no corrente.
    cidades_por_conj = dict(con.execute(
        "SELECT conj, count(*) FROM peso WHERE parte >= 0.01 GROUP BY 1").fetchall())
    for cod, conj, nome, agente, a, d, f, t, cli, meses, ld, lf, parte in con.execute(f"""
        SELECT p.mun, c.conj, c.nome, c.agente, ca.ano, ca.dec, ca.fec, ca.dec_parc,
               ca.clientes, ca.meses, l.lim_dec, l.lim_fec, p.parte
        FROM peso p
        JOIN conj c USING (conj)
        JOIN conj_ano ca USING (conj)
        LEFT JOIN lim l ON l.conj = ca.conj AND l.ano = ca.ano
        WHERE ca.ano IN ({ref}, {atual}) AND ca.clientes > 0 AND ca.meses > 0
          AND (p.parte >= 0.05 OR ca.clientes * p.parte >= 1000)
    """).fetchall():
        if cod not in municipios:
            continue
        municipios[cod]["conjuntos"].setdefault(a, []).append({
            "id": conj, "nome": nome, "agente": agente, "dec": _r(d), "fec": _r(f),
            "dec_total": _r(t), "clientes": int(round(cli or 0)), "meses": meses,
            "lim_dec": _r(ld), "lim_fec": _r(lf),
            "cidades": cidades_por_conj.get(conj, 1), "parte": round(parte, 3),
        })
    for m in municipios.values():
        for lista in m["conjuntos"].values():
            lista.sort(key=lambda c: -(c["dec"] or 0))

    # Distribuidoras e tarifa residencial vigente.
    for cod, agente, cnpj, rs, ini, rs_ant, ini_ant, clientes in con.execute(f"""
        SELECT p.mun, any_value(c.agente), c.cnpj, any_value(t.rs_kwh), any_value(t.inicio),
               any_value(t.rs_kwh_anterior), any_value(t.inicio_anterior), sum(ca.clientes * p.parte)
        FROM peso p JOIN conj c USING (conj)
        JOIN conj_ano ca ON ca.conj = c.conj AND ca.ano = {atual} AND ca.clientes > 0
        LEFT JOIN tarifa t ON t.cnpj = c.cnpj
        GROUP BY p.mun, c.cnpj
        HAVING sum(ca.clientes * p.parte) >= 200 OR max(p.parte) >= 0.2
    """).fetchall():
        if cod in municipios:
            municipios[cod]["distribuidoras"].append({
                "agente": agente, "cnpj": cnpj, "rs_kwh": _r(rs, 4),
                "inicio": str(ini) if ini else None, "rs_kwh_anterior": _r(rs_ant, 4),
                "inicio_anterior": str(ini_ant) if ini_ant else None,
                "clientes": int(round(clientes or 0)),
            })
    for m in municipios.values():
        m["distribuidoras"].sort(key=lambda d: -d["clientes"])

    # Causas, por ano (clientes x horas).
    totais: dict[tuple, float] = {}
    for cod, a, motivo, ch in con.execute(f"""
        SELECT mun, ano, motivo, sum(ch) FROM intr
        WHERE ano IN ({ref}, {atual}) GROUP BY 1, 2, 3
    """).fetchall():
        if cod not in municipios:
            continue
        municipios[cod]["causas"].setdefault(a, []).append([rotulo_causa(motivo), ch])
        totais[(cod, a)] = totais.get((cod, a), 0) + ch
    for cod, m in municipios.items():
        for a, lista in list(m["causas"].items()):
            soma: dict[str, float] = defaultdict(float)
            for rot, ch in lista:
                soma[rot] += ch
            total = totais[(cod, a)] or 1
            ordenado = sorted(soma.items(), key=lambda x: -x[1])
            topo = ordenado[:6]
            resto = sum(v for _, v in ordenado[6:])
            saida = [[r, round(100 * v / total, 1)] for r, v in topo]
            if resto > 0:
                saida.append(["Outras causas", round(100 * resto / total, 1)])
            m["causas"][a] = saida

    # Piores ocorrências (somando as etapas de cada ocorrência).
    for cod, oc, ini, h, afet, ch, motivo in con.execute(f"""
        WITH oc AS (
          SELECT mun, oc, min(ini) AS ini, max(horas) AS horas, sum(afet) AS afet,
                 sum(ch) AS ch, arg_max(motivo, ch) AS motivo
          FROM intr WHERE ano IN ({ref}, {atual}) AND oc IS NOT NULL AND oc <> ''
          GROUP BY 1, 2
        )
        SELECT mun, oc, ini, horas, afet, ch, motivo FROM (
          SELECT *, row_number() OVER (PARTITION BY mun ORDER BY ch DESC) AS n FROM oc
        ) WHERE n <= 5
    """).fetchall():
        if cod in municipios:
            municipios[cod]["ocorrencias"].append({
                "inicio": ini.isoformat(sep=" ")[:16], "horas": _r(h), "clientes": int(afet),
                "clientes_horas": round(ch), "motivo": rotulo_causa(motivo)})
    for m in municipios.values():
        m["ocorrencias"].sort(key=lambda o: -o["clientes_horas"])

    # Meses mais críticos (clientes x horas por mês), no ano mais completo disponível.
    meses_intr = dict(con.execute("SELECT ano, max(mes) FROM intr GROUP BY 1").fetchall())
    ano_meses = ref if ref in meses_intr else (atual if atual in meses_intr else None)
    for cod, mes, ch in con.execute(f"""
        SELECT mun, mes, sum(ch) FROM intr WHERE ano = {ano_meses or 0} GROUP BY 1, 2
    """).fetchall():
        if cod in municipios and mes:
            municipios[cod]["meses"][mes] = ch

    # Posição no ranking do ano de referência (1 = mais tempo sem luz).
    com_dado = [m for m in municipios.values() if ref in m["anos"]]
    com_dado.sort(key=lambda m: -(m["anos"][ref]["dec"] or 0))
    for i, m in enumerate(com_dado, 1):
        m["pos_br"] = i
    por_uf: dict[str, list] = defaultdict(list)
    for m in com_dado:
        por_uf[m["uf"]].append(m)
    for uf, lista in por_uf.items():
        for i, m in enumerate(lista, 1):
            m["pos_uf"] = i
            m["total_uf"] = len(lista)
    total_br = len(com_dado)

    return {"anos": anos, "ref": ref, "atual": atual, "brasil": brasil,
            "meses_intr": meses_intr, "ano_meses": ano_meses,
            "ufs": dict(ufs), "municipios": municipios, "total_br": total_br}
