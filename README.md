# Falta de Luz

Quanto tempo cada cidade do Brasil fica sem energia, com dados abertos da ANEEL.

O site mostra, para os 5.570 municípios:

- horas sem luz e número de quedas por cliente em cada ano (DEC e FEC), com e sem os dias de temporal;
- as regiões da cidade (conjuntos elétricos), cada uma com o limite da ANEEL e se ele foi ultrapassado;
- as causas das quedas, os meses mais críticos e os maiores apagões recentes;
- a tarifa residencial em vigor da distribuidora;
- um mapa do Brasil, rankings por estado e das capitais.

## Fontes

| Dado | Fonte |
|---|---|
| DEC/FEC mensais por conjunto e limites | [ANEEL: Indicadores Coletivos de Continuidade](https://dadosabertos.aneel.gov.br/dataset/indicadores-coletivos-de-continuidade-dec-e-fec) |
| Conjunto elétrico ↔ município | [ANEEL: IndQual Município](https://dadosabertos.aneel.gov.br/dataset/indqual-municipio) |
| Cada interrupção (causa, duração, clientes) | [ANEEL: Interrupções de Energia Elétrica](https://dadosabertos.aneel.gov.br/dataset/interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao) |
| Tarifas | [ANEEL: Tarifas das distribuidoras](https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica) |
| Malha e nomes dos municípios | [IBGE: API de malhas e localidades](https://servicodados.ibge.gov.br/api/docs/) |

Os dados da ANEEL estão sob a licença [ODbL](https://opendatacommons.org/licenses/odbl/). A metodologia completa está na página [/sobre](site/sobre/index.html) e em `pipeline/dados.py`.

## Como funciona

```
pipeline/   Python + DuckDB: baixa as fontes, calcula e gera o site estático
site/       site pronto (HTML por cidade e por estado, mapa, JSON)
tests/      testes do cálculo e das páginas
```

O site é estático e servido por NGINX (`Dockerfile`, porta 80).

### Gerar o site

```sh
pip install -r requirements.txt
python -m pipeline --baixar --cache cache --saida site   # ~1 GB de download; usa até 5 GB de RAM
python -m pytest -q tests
```

`SITE_URL` define o endereço usado no sitemap e nos links canônicos.

### Atualização automática

O workflow `Atualizar dados` roda todo dia 16, baixa as bases novas da ANEEL, gera o site e faz commit em `site/` quando algo muda. O deploy acontece a partir desse commit.

### Ver localmente

```sh
docker build -t falta-de-luz . && docker run --rm -p 8080:80 falta-de-luz
```

## Hospedagem

Hospedado no Brasil pela [Zenifra](https://zenifra.com).
