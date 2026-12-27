# Falta de Luz

Quanto tempo cada cidade do Brasil fica sem energia, com dados abertos da ANEEL.

O site mostra, para os 5.570 municípios:

- horas sem luz e número de quedas por cliente em cada ano (DEC e FEC), com e sem os dias de temporal;
- as regiões da cidade (conjuntos elétricos), cada uma com o limite da ANEEL e se ele foi ultrapassado;
- as causas das quedas, os meses mais críticos e os maiores apagões recentes;
- a tarifa residencial em vigor da distribuidora;
- o consumo de energia: média por casa, empresas e setor público, energia solar e a energia perdida com as quedas;
- as usinas que ficam na cidade e como a região dela é abastecida;
- um mapa do Brasil, rankings por estado e das capitais.

A página [/consumo](https://falta-de-luz.clients.zenifra.com/consumo/) mostra o consumo do país desde 2004 e compara os estados. A página [/geracao](https://falta-de-luz.clients.zenifra.com/geracao/) mostra de onde vem a energia: ao vivo (o navegador consulta o ONS), nos últimos 12 meses, por região e por estado, com o mapa das usinas.

## Fontes

| Dado | Fonte |
|---|---|
| DEC/FEC mensais por conjunto e limites | [ANEEL: Indicadores Coletivos de Continuidade](https://dadosabertos.aneel.gov.br/dataset/indicadores-coletivos-de-continuidade-dec-e-fec) |
| Conjunto elétrico ↔ município | [ANEEL: IndQual Município](https://dadosabertos.aneel.gov.br/dataset/indqual-municipio) |
| Cada interrupção (causa, duração, clientes) | [ANEEL: Interrupções de Energia Elétrica](https://dadosabertos.aneel.gov.br/dataset/interrupcoes-de-energia-eletrica-nas-redes-de-distribuicao) |
| Tarifas | [ANEEL: Tarifas das distribuidoras](https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica) |
| Consumo mensal do Brasil e dos estados, por classe | [EPE: Consumo mensal de energia elétrica](https://www.epe.gov.br/pt/publicacoes-dados-abertos/publicacoes/consumo-de-energia-eletrica) |
| Consumo médio por casa de cada distribuidora | [ANEEL: SAMP](https://dadosabertos.aneel.gov.br/dataset/samp) |
| Consumo de empresas e setor público por cidade | [ANEEL: BDGD](https://dadosabertos.aneel.gov.br/dataset/base-de-dados-geografica-da-distribuidora-bdgd) |
| Energia solar por cidade | [ANEEL: Geração distribuída](https://dadosabertos.aneel.gov.br/dataset/relacao-de-empreendimentos-de-geracao-distribuida) |
| População, domicílios e PIB | IBGE/SIDRA: tabelas [6579](https://sidra.ibge.gov.br/tabela/6579), [4712](https://sidra.ibge.gov.br/tabela/4712) e [5938](https://sidra.ibge.gov.br/tabela/5938) |
| Usinas em operação e a cidade de cada uma | [ANEEL: SIGA](https://dadosabertos.aneel.gov.br/dataset/siga-sistema-de-informacoes-de-geracao-da-aneel) |
| Energia gerada por usina, balanço e troca entre as regiões | [ONS: Dados Abertos](https://dados.ons.org.br/) |
| Malha e nomes dos municípios | [IBGE: API de malhas e localidades](https://servicodados.ibge.gov.br/api/docs/) |

Os dados da ANEEL estão sob a licença [ODbL](https://opendatacommons.org/licenses/odbl/), e os do ONS, sob a [CC BY](https://creativecommons.org/licenses/by/4.0/). A metodologia completa está na página [/sobre](site/sobre/index.html) e em `pipeline/dados.py`.

## Como funciona

```
pipeline/   Python + DuckDB: baixa as fontes, calcula e gera o site estático
dados/      consumo por cidade já somado (BDGD), refeito só quando a ANEEL publica base nova
site/       site pronto (HTML por cidade e por estado, mapa, JSON)
tests/      testes do cálculo e das páginas
```

O site é estático. Na Zenifra, ele é publicado direto deste repositório com o runtime Node.js: `npm start` serve a pasta `site/` com o [`serve`](https://github.com/vercel/serve), na porta 3000. Cada push na `main` publica de novo. O `Dockerfile` (NGINX, porta 80) é uma alternativa para quem prefere publicar como imagem.

### Gerar o site

```sh
pip install -r requirements.txt
python -m pipeline --baixar --cache cache --saida site   # ~1 GB de download; usa até 5 GB de RAM
python -m pytest -q tests
```

`SITE_URL` define o endereço usado no sitemap e nos links canônicos.

### Atualização automática

O workflow `Atualizar dados` roda no dia 16 de cada mês (com novas tentativas nos dias 17 e 18, se a ANEEL recusar a conexão), baixa as bases novas da ANEEL, gera o site e faz commit em `site/` e `dados/` quando algo muda. O deploy acontece a partir desse commit.

### Ver localmente

```sh
npm install && npm start          # http://localhost:3000
# ou
docker build -t falta-de-luz . && docker run --rm -p 8080:80 falta-de-luz
```

## Hospedagem

Hospedado no Brasil pela [Zenifra](https://zenifra.com).
