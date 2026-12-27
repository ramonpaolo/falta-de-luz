"""Gera o site: python -m pipeline [--baixar] [--cache cache] [--saida site]."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
from collections import defaultdict
from pathlib import Path

from . import consumo, dados, geracao, paginas
from .consultas import montar
from .fontes import anos_interrupcoes, baixar_tudo
from .formato import NOMES_UF


def escrever(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8")


def poucos_meses(d: dict) -> dict[str, list[int]]:
    """Cidades fora dos rankings de cada ano: com meses faltando, a soma parece menor do que é."""
    out = {}
    for ano in d["anos"]:
        meses = {m["cod"]: m["anos"][ano]["meses"] for m in d["municipios"].values() if ano in m["anos"]}
        fora = [cod for cod, n in meses.items() if n < max(meses.values()) - 2]
        if fora:
            out[str(ano)] = fora
    return out


def resumo_json(d: dict, gerado: str) -> dict:
    mun = []
    for m in d["municipios"].values():
        tarifa = m["distribuidoras"][0]["rs_kwh"] if m["distribuidoras"] else None
        anos = {str(a): [v["dec"], v["fec"], v["dec_total"]] for a, v in m["anos"].items()}
        c = m.get("consumo") or {}
        arred = lambda campo, casas: None if c.get(campo) is None else round(c[campo], casas)
        mun.append([m["cod"], m["nome"], m["uf"], m["slug"], tarifa, anos,
                    arred("casa", 0), arred("pj_por_pessoa", 0), arred("solar_pct", 1)])
    return {
        "gerado": gerado, "ref": d["ref"], "atual": d["atual"],
        "mesesAtual": d["brasil"][d["atual"]]["meses"], "anos": d["anos"],
        "brasil": {str(a): v for a, v in d["brasil"].items()},
        "ufs": {uf: {str(a): [v["dec"], v["fec"], v["dec_total"]] for a, v in anos.items()}
                for uf, anos in d["ufs"].items() if uf in NOMES_UF},
        "poucosMeses": poucos_meses(d),
        "municipios": mun,
    }


def gerar_site(d: dict, saida: Path, cache: Path, site_url: str, gerado: str) -> int:
    import hashlib
    for arq in (saida / "assets").glob("*"):
        paginas.VERSOES[arq.name] = hashlib.md5(arq.read_bytes()).hexdigest()[:8]
    for pasta in ("cidade", "estado", "consumo", "geracao", "sobre", "data"):
        shutil.rmtree(saida / pasta, ignore_errors=True)
    (saida / "data").mkdir(parents=True, exist_ok=True)

    tarifas = {dist["cnpj"]: dist["rs_kwh"] for m in d["municipios"].values()
               for dist in m["distribuidoras"] if dist["rs_kwh"]}
    d["tarifa_media"] = sum(tarifas.values()) / len(tarifas) if tarifas else None

    escrever(saida / "data" / "resumo.json",
             json.dumps(resumo_json(d, gerado), ensure_ascii=False, separators=(",", ":")))
    shutil.copyfile(cache / "ibge-malha.json", saida / "data" / "municipios.topo.json")

    if d.get("geracao"):
        escrever(saida / "data" / "usinas.json", json.dumps(d["geracao"]["mapa"], ensure_ascii=False, separators=(",", ":")))
        shutil.copyfile(cache / "ibge-ufs.json", saida / "data" / "ufs.topo.json")
        escrever(saida / "geracao" / "index.html", paginas.pagina_geracao(d, site_url))

    n = 0
    por_uf = defaultdict(list)
    for m in d["municipios"].values():
        escrever(saida / "cidade" / m["slug"] / "index.html", paginas.pagina_cidade(m, d, site_url))
        por_uf[m["uf"]].append(m)
        n += 1
    for uf, cidades in por_uf.items():
        escrever(saida / "estado" / uf.lower() / "index.html", paginas.pagina_estado(uf, cidades, d, site_url))
    escrever(saida / "index.html", paginas.pagina_inicio(d, site_url))
    escrever(saida / "sobre" / "index.html", paginas.pagina_sobre(d, site_url, gerado))
    if d.get("consumo"):
        escrever(saida / "consumo" / "index.html", paginas.pagina_consumo(d, site_url))
    escrever(saida / "404.html", paginas.pagina_404(site_url))

    base = site_url.rstrip("/")
    urls = ["/"] + [f"/{p}/" for p in ("consumo", "geracao") if d.get(p)] + ["/sobre/"] + [f"/estado/{uf.lower()}/" for uf in sorted(por_uf)] + \
           [f"/cidade/{m['slug']}/" for m in d["municipios"].values()]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    sitemap += [f"<url><loc>{base}{u}</loc><lastmod>{gerado}</lastmod></url>" for u in urls]
    sitemap.append("</urlset>")
    escrever(saida / "sitemap.xml", "\n".join(sitemap) + "\n")
    escrever(saida / "robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="cache")
    ap.add_argument("--saida", default="site")
    ap.add_argument("--dados", default="dados", help="consumo por cidade já somado (python -m pipeline.bdgd)")
    ap.add_argument("--baixar", action="store_true", help="baixa as fontes que faltam no cache")
    ap.add_argument("--hoje", default=dt.date.today().isoformat())
    args = ap.parse_args()

    cache, saida = Path(args.cache), Path(args.saida)
    ano_atual = int(args.hoje[:4])
    if args.baixar:
        baixar_tudo(cache, dt.date.fromisoformat(args.hoje))

    site_url = os.environ.get("SITE_URL") or "https://falta-de-luz.clients.zenifra.com"
    con = dados.conectar(os.environ.get("DUCKDB_MEMORIA", "5GB"))
    print("indicadores…")
    dados.carregar_indicadores(con, cache / "indicadores.parquet")
    dados.carregar_limites(con, cache / "limites.csv")
    dados.carregar_municipios(con, cache / "municipios.csv", cache / "ibge-municipios.json")
    dados.carregar_tarifas(con, cache / "tarifas.csv", args.hoje)
    print("interrupções…")
    parquets = [cache / f"interrupcoes-{a}.parquet" for a in anos_interrupcoes(ano_atual)]
    dados.carregar_interrupcoes(con, [p for p in parquets if p.exists()])
    dados.calcular_agregados(con)
    ref, atual, meses = dados.ano_referencia(con)
    print(f"ano de referência {ref}, corrente {atual} ({meses} meses)")
    d = montar(con, ref, atual)
    print("consumo…")
    consumo.montar_consumo(con, d, cache, Path(args.dados), ano_atual)
    print("geração…")
    geracao.montar_geracao(con, d, cache)
    n = gerar_site(d, saida, cache, site_url, args.hoje)
    print(f"{n} páginas de cidade geradas em {saida}")


if __name__ == "__main__":
    main()
