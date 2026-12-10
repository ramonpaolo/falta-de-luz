"""Fontes públicas usadas pelo site e download para o cache local."""

from __future__ import annotations

import json
import os
import shutil
import urllib.request
from pathlib import Path

CKAN = "https://dadosabertos.aneel.gov.br/api/3/action/package_show?id="
IBGE_MALHA = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
    "?formato=application/json&qualidade=minima&intrarregiao=municipio"
)
IBGE_MUNICIPIOS = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"

# (arquivo no cache, conjunto de dados da ANEEL, nome do recurso)
ANEEL = [
    ("indicadores.parquet", "indicadores-coletivos-de-continuidade-dec-e-fec",
     "indicadores-continuidade-coletivos-2020-2029.parquet"),
    ("limites.csv", "indicadores-coletivos-de-continuidade-dec-e-fec",
     "indicadores-continuidade-coletivos-limite"),
    ("municipios.csv", "indqual-municipio", "indqual-municipio"),
    ("tarifas.csv", "tarifas-distribuidoras-energia-eletrica",
     "tarifas-homologadas-distribuidoras-energia-eletrica.csv"),
]
INTERRUPCOES = "interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao"

# Páginas públicas de cada fonte, citadas no site.
PAGINAS = {
    "continuidade": "https://dadosabertos.aneel.gov.br/dataset/indicadores-coletivos-de-continuidade-dec-e-fec",
    "interrupcoes": "https://dadosabertos.aneel.gov.br/dataset/interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao",
    "municipios": "https://dadosabertos.aneel.gov.br/dataset/indqual-municipio",
    "tarifas": "https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica",
    "ibge": "https://servicodados.ibge.gov.br/api/docs/malhas?versao=3",
}

AGENTE = "falta-de-luz/1.0 (+https://github.com/ramonpaolo/falta-de-luz)"


def _abrir(url: str, timeout: int = 120):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    return urllib.request.urlopen(req, timeout=timeout)


def recursos(dataset: str) -> dict[str, str]:
    """Nome do recurso -> URL de download, lido da API CKAN da ANEEL."""
    with _abrir(CKAN + dataset) as r:
        dados = json.load(r)["result"]
    return {res["name"]: res["url"] for res in dados["resources"]}


def baixar(url: str, destino: Path) -> None:
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    with _abrir(url, timeout=600) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, length=1 << 20)
    os.replace(tmp, destino)


def anos_interrupcoes(ano_atual: int) -> list[int]:
    """Ano corrente e o anterior (o último ano completo)."""
    return [ano_atual - 1, ano_atual]


def baixar_tudo(cache: Path, ano_atual: int, forcar: bool = False) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    pendentes: list[tuple[str, str]] = []
    por_dataset: dict[str, dict[str, str]] = {}

    def url_de(dataset: str, nome: str) -> str:
        if dataset not in por_dataset:
            por_dataset[dataset] = recursos(dataset)
        return por_dataset[dataset][nome]

    for arquivo, dataset, nome in ANEEL:
        pendentes.append((arquivo, url_de(dataset, nome)))
    for ano in anos_interrupcoes(ano_atual):
        nome = f"interrupcoes-energia-eletrica-{ano}.parquet"
        disponiveis = por_dataset.setdefault(INTERRUPCOES, recursos(INTERRUPCOES))
        if nome in disponiveis:
            pendentes.append((f"interrupcoes-{ano}.parquet", disponiveis[nome]))
    pendentes.append(("ibge-malha.json", IBGE_MALHA))
    pendentes.append(("ibge-municipios.json", IBGE_MUNICIPIOS))

    for arquivo, url in pendentes:
        destino = cache / arquivo
        if destino.exists() and destino.stat().st_size > 0 and not forcar:
            print(f"cache: {arquivo}")
            continue
        print(f"baixando {arquivo}")
        baixar(url, destino)
