"""Fontes públicas usadas pelo site e download para o cache local."""

from __future__ import annotations

import datetime as dt
import http.client
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

CKAN = "https://dadosabertos.aneel.gov.br/api/3/action/package_show?id="
IBGE_MALHA = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
    "?formato=application/json&qualidade=minima&intrarregiao=municipio"
)
IBGE_UFS = IBGE_MALHA.replace("intrarregiao=municipio", "intrarregiao=UF")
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
SIDRA = "https://apisidra.ibge.gov.br/values/t/{tabela}/n6/all/v/{variavel}/p/last%201?formato=json"
# (arquivo no cache, tabela e variável do SIDRA): população estimada, domicílios ocupados (Censo) e PIB.
IBGE_SIDRA = [
    ("ibge-populacao.json", 6579, 9324),
    ("ibge-domicilios.json", 4712, 381),
    ("ibge-pib.json", 5938, 37),
]
EPE_PAGINA = "https://www.epe.gov.br/pt/publicacoes-dados-abertos/publicacoes/consumo-de-energia-eletrica"
GERACAO = "relacao-de-empreendimentos-de-geracao-distribuida"
SAMP = "samp"
SIGA = "siga-sistema-de-informacoes-de-geracao-da-aneel"
ONS = "https://ons-aws-prod-opendata.s3.amazonaws.com/dataset"
INTERRUPCOES = "interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao"

# Páginas públicas de cada fonte, citadas no site.
PAGINAS = {
    "continuidade": "https://dadosabertos.aneel.gov.br/dataset/indicadores-coletivos-de-continuidade-dec-e-fec",
    "interrupcoes": "https://dadosabertos.aneel.gov.br/dataset/interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao",
    "municipios": "https://dadosabertos.aneel.gov.br/dataset/indqual-municipio",
    "tarifas": "https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica",
    "epe": EPE_PAGINA,
    "samp": "https://dadosabertos.aneel.gov.br/dataset/samp",
    "bdgd": "https://dadosabertos.aneel.gov.br/dataset/base-de-dados-geografica-da-distribuidora-bdgd",
    "geracao": "https://dadosabertos.aneel.gov.br/dataset/relacao-de-empreendimentos-de-geracao-distribuida",
    "siga": "https://dadosabertos.aneel.gov.br/dataset/siga-sistema-de-informacoes-de-geracao-da-aneel",
    "ons_usina": "https://dados.ons.org.br/dataset/geracao-usina-2",
    "ons_balanco": "https://dados.ons.org.br/dataset/balanco-energia-subsistema",
    "ons_trocas": "https://dados.ons.org.br/dataset/intercambio-nacional",
    "ons_agora": "https://www.ons.org.br/paginas/energia-agora/carga-e-geracao",
    "populacao": "https://sidra.ibge.gov.br/tabela/6579",
    "domicilios": "https://sidra.ibge.gov.br/tabela/4712",
    "pib": "https://sidra.ibge.gov.br/tabela/5938",
    "ibge": "https://servicodados.ibge.gov.br/api/docs/malhas?versao=3",
}

AGENTE = "falta-de-luz/1.0 (+https://github.com/ramonpaolo/falta-de-luz)"


def _abrir(url: str, timeout: int = 120, extra: dict | None = None):
    req = urllib.request.Request(url, headers={"User-Agent": AGENTE} | (extra or {}))
    return urllib.request.urlopen(req, timeout=timeout)


def tentar(acao, vezes: int = 5, espera: float = 10):
    """Os sites do governo às vezes cortam a conexão no meio. Tenta de novo, esperando cada vez mais."""
    for i in range(1, vezes + 1):
        try:
            return acao()
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429:
                raise
            if i == vezes:
                raise
            print(f"  falhou ({e}); tentativa {i + 1} de {vezes} em {espera * i:.0f} s")
            time.sleep(espera * i)


def ler(url: str) -> bytes:
    def acao():
        with _abrir(url) as r:
            return r.read()
    return tentar(acao)


def recursos(dataset: str) -> dict[str, str]:
    """Nome do recurso -> URL de download, lido da API CKAN da ANEEL."""
    dados = json.loads(ler(CKAN + dataset))["result"]
    return {res["name"]: res["url"] for res in dados["resources"]}


def url_epe() -> str:
    """A EPE troca o nome da planilha de tempos em tempos; o link vem da página."""
    html = ler(EPE_PAGINA).decode("utf-8", "replace")
    for href in re.findall(r'href="([^"]+\.xlsx)"', html, flags=re.I):
        if "CONSUMO" in href.upper() and "MENSAL" in href.upper():
            return urllib.parse.urljoin(EPE_PAGINA, href)
    raise RuntimeError("EPE: não achei a planilha de consumo mensal na página")


def _continuacao(r, inicio: int) -> bool:
    """Se a resposta traz só o que faltava, a partir do byte pedido."""
    return r.status == 206 and (r.headers.get("Content-Range") or "").startswith(f"bytes {inicio}-")


def baixar(url: str, destino: Path, sem_avanco: int = 5, espera: float = 10) -> None:
    """Baixa para o disco. Se a conexão cair no meio, continua de onde parou.

    Só desiste depois de várias tentativas seguidas sem receber nada: os maiores
    arquivos têm alguns GB e o servidor da ANEEL corta conexões longas.
    """
    tmp = destino.with_suffix(destino.suffix + ".tmp")
    tmp.unlink(missing_ok=True)
    versao, falhas, maior = None, 0, 0
    while True:
        inicio = tmp.stat().st_size if versao and tmp.exists() else 0
        try:
            # If-Range: se o arquivo mudou no servidor, ele manda tudo de novo em vez da continuação.
            extra = {"Range": f"bytes={inicio}-", "If-Range": versao} if inicio else {}
            with _abrir(url, timeout=120, extra=extra) as r:
                continua = _continuacao(r, inicio) if inicio else False
                if not continua:
                    inicio = 0
                etag = r.headers.get("ETag")
                versao = etag if etag and not etag.startswith("W/") else r.headers.get("Last-Modified")
                falta = r.headers.get("Content-Length")
                with open(tmp, "ab" if continua else "wb") as f:
                    shutil.copyfileobj(r, f, length=1 << 20)
            veio = tmp.stat().st_size - inicio
            if falta and veio != int(falta):
                raise OSError(f"veio {veio} de {falta} bytes")
            break
        except (OSError, http.client.HTTPException) as e:
            if isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code not in (416, 429):
                raise
            if isinstance(e, urllib.error.HTTPError) and e.code == 416:
                versao = None  # recomeça do zero
            tamanho = tmp.stat().st_size if tmp.exists() else 0
            falhas = 1 if tamanho > maior else falhas + 1  # só conta como avanço passar do ponto mais longe
            maior = max(maior, tamanho)
            if falhas >= sem_avanco:
                raise
            print(f"  caiu com {tamanho / 1e6:.0f} MB ({e}); nova tentativa em {espera * falhas:.0f} s", flush=True)
            time.sleep(espera * falhas)
    os.replace(tmp, destino)


def anos_interrupcoes(ano_atual: int) -> list[int]:
    """Ano corrente e o anterior (o último ano completo)."""
    return [ano_atual - 1, ano_atual]


def fontes_ons(hoje: dt.date) -> list[tuple[str, str]]:
    """Geração por usina, balanço e troca entre as regiões, para somar 12 meses.

    São 13 meses: no começo do mês, os últimos dias do anterior podem ainda não ter saído.
    """
    ultimo = hoje.replace(day=1) - dt.timedelta(days=1)
    meses = []
    a, m = ultimo.year, ultimo.month
    for _ in range(13):
        meses.append((a, m))
        a, m = (a, m - 1) if m > 1 else (a - 1, 12)
    out = [(f"usinas-{a}-{m:02d}.parquet", f"{ONS}/geracao_usina_2_ho/GERACAO_USINA-2_{a}_{m:02d}.parquet") for a, m in meses]
    for a in sorted({a for a, _ in meses}):
        out.append((f"balanco-{a}.parquet", f"{ONS}/balanco_energia_subsistema_ho/BALANCO_ENERGIA_SUBSISTEMA_{a}.parquet"))
        out.append((f"intercambio-{a}.parquet", f"{ONS}/intercambio_nacional_ho/INTERCAMBIO_NACIONAL_{a}.parquet"))
    return out


def baixar_tudo(cache: Path, hoje: dt.date, forcar: bool = False) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    ano_atual = hoje.year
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
    samp = recursos(SAMP)
    for ano in anos_interrupcoes(ano_atual):
        if f"samp-{ano}.parquet" in samp:
            pendentes.append((f"samp-{ano}.parquet", samp[f"samp-{ano}.parquet"]))
    pendentes.append(("geracao.parquet", recursos(GERACAO)["empreendimento-geracao-distribuida.parquet"]))
    pendentes.append(("epe.xlsx", url_epe()))
    for arquivo, tabela, variavel in IBGE_SIDRA:
        pendentes.append((arquivo, SIDRA.format(tabela=tabela, variavel=variavel)))
    pendentes.append(("ibge-malha.json", IBGE_MALHA))
    pendentes.append(("ibge-municipios.json", IBGE_MUNICIPIOS))
    pendentes.append(("ibge-ufs.json", IBGE_UFS))
    pendentes.append(("siga.csv", recursos(SIGA)["siga-empreendimentos-geracao.csv"]))
    pendentes += fontes_ons(hoje)

    for arquivo, url in pendentes:
        destino = cache / arquivo
        if destino.exists() and destino.stat().st_size > 0 and not forcar:
            print(f"cache: {arquivo}")
            continue
        print(f"baixando {arquivo}")
        baixar(url, destino)
