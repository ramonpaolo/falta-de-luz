"""HTML estático das páginas (cidade, estado, início, sobre)."""

from __future__ import annotations

import json

from . import paginas_consumo as pc
from . import paginas_geracao as pg
from .fontes import PAGINAS
from .formato import MESES, MESES_CURTOS, NOMES_UF, data_br, esc, horas, num, periodo_ano, reais, vezes

CONSUMO_EXEMPLO = 150  # kWh por mês, quando a distribuidora não tem média própria

# Versão de cada arquivo de assets/ (hash do conteúdo), para o CDN não servir cópia antiga.
VERSOES: dict[str, str] = {}


def asset(nome: str) -> str:
    v = VERSOES.get(nome)
    return f"/assets/{nome}?v={v}" if v else f"/assets/{nome}"

# Verificação do Google Search Console (propriedade https://falta-de-luz.clients.zenifra.com/).
GOOGLE_VERIFICACAO = '<meta name="google-site-verification" content="v6_sIQzsDmKIoPCGn7SsdoMoA4Od8Or0WckVCdtUfeU">'

RAIO = ('<svg class="raio" viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M13 2 4 14h6l-1 8 9-12h-6z"/></svg>')


def layout(titulo: str, descricao: str, corpo: str, caminho: str, site_url: str,
           extra_head: str = "", scripts: str = "") -> str:
    canonical = site_url.rstrip("/") + caminho
    return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo)}</title>
<meta name="description" content="{esc(descricao)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:title" content="{esc(titulo)}">
<meta property="og:description" content="{esc(descricao)}">
<meta property="og:type" content="website">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="pt_BR">
<meta name="theme-color" content="#111827">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{asset('estilo.css')}">
{extra_head}
</head>
<body>
<header class="topo">
  <div class="conteudo topo-linha">
    <a class="marca" href="/">{RAIO}<span>Falta de Luz</span></a>
    <nav class="menu">
      <a href="/#mapa">Mapa</a>
      <a href="/#estados">Estados</a>
      <a href="/consumo/">Consumo</a>
      <a href="/geracao/">Geração</a>
      <a href="/sobre/">Sobre os dados</a>
      <a href="https://fora-do-ar.clients.zenifra.com/" rel="noopener">Internet</a>
    </nav>
    <form class="busca" role="search" data-busca>
      <label class="sr" for="busca-topo">Buscar cidade</label>
      <input id="busca-topo" type="search" placeholder="Buscar cidade…" autocomplete="off" data-busca-input>
      <ul class="sugestoes" data-busca-lista hidden></ul>
    </form>
  </div>
</header>
<main>
{corpo}
</main>
<footer class="rodape">
  <div class="conteudo">
    <p>Dados abertos da <a href="https://dadosabertos.aneel.gov.br/" rel="noopener">ANEEL</a>, da
    <a href="https://www.epe.gov.br/" rel="noopener">EPE</a>, do
    <a href="https://dados.ons.org.br/" rel="noopener">ONS</a> e do <a href="https://www.ibge.gov.br/" rel="noopener">IBGE</a>. Site independente, sem ligação
    com esses órgãos ou com as distribuidoras. <a href="/sobre/">Como calculamos</a> ·
    <a href="https://github.com/ramonpaolo/falta-de-luz" rel="noopener">Código aberto</a></p>
    <p class="cruzado">Veja também: <a href="https://fora-do-ar.clients.zenifra.com/" rel="noopener"><strong>Fora do Ar</strong></a>, o histórico de quedas de internet por cidade e operadora.</p>
    <p class="hospedado">Hospedado no Brasil pela <a href="https://zenifra.com/?utm_source=faltadeluz&amp;utm_medium=rodape" rel="noopener"><strong>Zenifra</strong></a>.</p>
  </div>
</footer>
<script src="{asset('busca.js')}" defer></script>
{scripts}
</body>
</html>
"""


def _barra(pct: float, classe: str = "") -> str:
    pct = max(0.0, min(100.0, pct))
    return f'<span class="barra {classe}"><span style="width:{pct:.1f}%"></span></span>'


def grafico_anos(m: dict, brasil: dict, anos: list[int]) -> str:
    linhas = []
    maximo = max([m["anos"].get(a, {}).get("dec_total") or 0 for a in anos] + [0.01])
    for a in anos:
        d = m["anos"].get(a)
        if not d:
            linhas.append(f'<div class="ano-linha"><span class="ano">{a}</span><span class="sem-dado">sem dados</span></div>')
            continue
        of = d["dec"] or 0
        tot = d["dec_total"] or of
        rotulo = periodo_ano(a, d["meses"])
        extra = ""
        if tot - of >= 0.05:
            extra = f' <small>({horas(tot)} com temporais)</small>'
        linhas.append(
            f'<div class="ano-linha"><span class="ano">{esc(rotulo)}</span>'
            f'<span class="trilho"><span class="total" style="width:{100*tot/maximo:.1f}%"></span>'
            f'<span class="oficial" style="width:{100*of/maximo:.1f}%"></span></span>'
            f'<span class="valor">{horas(of)}{extra}</span></div>')
    return '<div class="anos">' + "".join(linhas) + "</div>"


def tabela_conjuntos(lista: list[dict], ano: int, meses: int) -> str:
    if not lista:
        return "<p>Sem dados de regiões para este período.</p>"
    parcial = meses < 12
    linhas = []
    for c in lista:
        status = ""
        if c["lim_dec"] and c["dec"] is not None:
            if c["dec"] > c["lim_dec"]:
                status = '<span class="selo ruim">acima do limite</span>' if not parcial else '<span class="selo ruim">já passou do limite</span>'
            elif not parcial:
                status = '<span class="selo bom">dentro do limite</span>'
        cidades = ""
        if c["cidades"] > 1:
            cidades = f'<small>atende {c["cidades"]} cidades'
            if c.get("parte") and c["parte"] < 0.95:
                cidades += f', cerca de {num(100 * c["parte"], 0)}% nesta'
            cidades += "</small>"
        linhas.append(
            f"<tr><td><strong>{esc(c['nome'].title())}</strong><br><small>{esc(c['agente'])}</small> {cidades}</td>"
            f"<td class='n'>{num(c['clientes'], 0)}</td>"
            f"<td class='n'>{horas(c['dec'])}</td>"
            f"<td class='n'>{vezes(c['fec'])}</td>"
            f"<td class='n'>{horas(c['lim_dec']) if c['lim_dec'] else '–'}</td>"
            f"<td>{status}</td></tr>")
    return f"""<div class="tabela-rolagem"><table class="tabela">
<thead><tr><th>Região (conjunto elétrico)</th><th class="n">Clientes</th><th class="n">Horas sem luz</th>
<th class="n">Quedas</th><th class="n">Limite ANEEL</th><th></th></tr></thead>
<tbody>{''.join(linhas)}</tbody></table></div>"""


def bloco_tarifa(m: dict, media_br: float | None) -> str:
    dists = [d for d in m["distribuidoras"] if d["rs_kwh"]]
    if not dists:
        return ""
    itens = []
    for d in dists:
        consumo = d.get("casa") or CONSUMO_EXEMPLO
        conta = d["rs_kwh"] * consumo
        quem = (f"Uma casa com o consumo médio da distribuidora ({num(consumo, 0)} kWh por mês)" if d.get("casa")
                else f"Uma casa que gasta {CONSUMO_EXEMPLO} kWh por mês")
        var = ""
        if d["rs_kwh_anterior"]:
            pct = 100 * (d["rs_kwh"] / d["rs_kwh_anterior"] - 1)
            sinal = "+" if pct >= 0 else ""
            var = f'<p class="nota">Reajuste de {sinal}{num(pct, 1)}% em relação à tarifa anterior.</p>'
        comp = ""
        if media_br:
            dif = 100 * (d["rs_kwh"] / media_br - 1)
            comp = (f'<p class="nota">{num(abs(dif), 0)}% {"acima" if dif > 0 else "abaixo"} da média das '
                    f'distribuidoras do país ({reais(media_br, 3)}/kWh).</p>')
        itens.append(f"""<div class="cartao tarifa">
<p class="rotulo">{esc(d['agente'])}</p>
<p class="grande">{reais(d['rs_kwh'], 3)}<small>/kWh</small></p>
<p>{quem} paga cerca de <strong>{reais(conta)}</strong> de energia,
antes de impostos (ICMS, PIS/Cofins), iluminação pública e bandeira tarifária.</p>
<p class="nota">Tarifa residencial convencional (B1) em vigor desde {data_br(d['inicio'])}.</p>
{var}{comp}</div>""")
    return ('<section class="secao"><h2>Quanto custa a energia</h2><div class="grade">'
            + "".join(itens) + "</div></section>")


def bloco_causas(m: dict, ano: int, meses: int) -> str:
    causas = m["causas"].get(ano)
    if not causas:
        return ""
    linhas = "".join(
        f'<li><span class="causa-nome">{esc(nome)}</span>{_barra(pct, "laranja")}<span class="causa-pct">{num(pct, 0)}%</span></li>'
        for nome, pct in causas)
    return f"""<div class="cartao"><h3>Por que a luz caiu em {esc(periodo_ano(ano, meses))}</h3>
<ul class="causas">{linhas}</ul>
<p class="nota">Peso de cada causa no total de horas sem luz somadas de todos os clientes atingidos.</p></div>"""


def bloco_meses(m: dict, ano: int | None, ate: int) -> str:
    meses = m["meses"]
    if not meses or not ano:
        return ""
    maximo = max(meses.values()) or 1
    pior = max(meses, key=meses.get)
    barras = "".join(
        f'<div class="mes"><span class="coluna" style="height:{100*meses.get(i, 0)/maximo:.0f}%" '
        f'title="{MESES[i-1]}"></span><small>{MESES_CURTOS[i-1]}</small></div>'
        for i in range(1, ate + 1))
    return f"""<div class="cartao"><h3>Meses mais críticos em {esc(periodo_ano(ano, ate))}</h3>
<div class="meses">{barras}</div>
<p class="nota">O pior mês foi <strong>{MESES[pior-1]}</strong>.</p></div>"""


def bloco_ocorrencias(m: dict) -> str:
    oc = m["ocorrencias"][:5]
    if not oc:
        return ""
    linhas = "".join(
        f"<tr><td>{data_br(o['inicio'])} {o['inicio'][11:16]}</td><td class='n'>{horas(o['horas'])}</td>"
        f"<td class='n'>{num(o['clientes'], 0)}</td><td>{esc(o['motivo'])}</td></tr>" for o in oc)
    return f"""<section class="secao"><h2>Os maiores apagões recentes</h2>
<div class="tabela-rolagem"><table class="tabela">
<thead><tr><th>Início</th><th class="n">Duração (até religar o último cliente)</th><th class="n">Clientes atingidos</th><th>Causa</th></tr></thead>
<tbody>{linhas}</tbody></table></div>
<p class="nota">Ocorrências registradas pela distribuidora nesta cidade, ordenadas pelo total de horas sem luz somadas de todos os clientes atingidos.</p></section>"""


def pagina_cidade(m: dict, d: dict, site_url: str) -> str:
    ref, atual = d["ref"], d["atual"]
    nome, uf = m["nome"], m["uf"]
    br = d["brasil"]
    ufd = d["ufs"].get(uf, {})
    r = m["anos"].get(ref)
    a = m["anos"].get(atual)
    titulo = f"Falta de energia em {nome} ({uf}): quanto tempo fica sem luz"
    if not r and not a:
        corpo = f"""<div class="conteudo"><nav class="trilha"><a href="/">Brasil</a> › <a href="/estado/{uf.lower()}/">{esc(NOMES_UF[uf])}</a></nav>
<h1>Falta de energia em {esc(nome)} ({uf})</h1>
<p>A ANEEL não publica indicadores de continuidade para esta cidade. Ela pode ser atendida por uma cooperativa
de eletrificação, que fica fora da base.</p>
{pc.bloco_cidade(m, d)}
{pg.bloco_cidade(m, d)}</div>"""
        return layout(titulo, f"Dados de falta de energia em {nome} ({uf}).", corpo,
                      f"/cidade/{m['slug']}/", site_url)

    destaque = ""
    if r:
        comp_br = br.get(ref, {}).get("dec")
        comp_uf = ufd.get(ref, {}).get("dec")
        rel = ""
        if comp_br:
            fator = r["dec"] / comp_br if comp_br else 0
            if fator >= 1.15:
                rel = f'<span class="selo ruim">{num(fator, 1)}× a média do Brasil</span>'
            elif fator <= 0.85:
                rel = f'<span class="selo bom">{num(100*(1-fator), 0)}% abaixo da média do Brasil</span>'
            else:
                rel = '<span class="selo neutro">perto da média do Brasil</span>'
        ranking = ""
        if m.get("pos_uf"):
            ranking = (f'<p class="nota">É a {m["pos_uf"]}ª cidade com mais tempo sem luz entre '
                       f'{m["total_uf"]} de {esc(NOMES_UF[uf])} e a {num(m["pos_br"], 0)}ª entre '
                       f'{num(d["total_br"], 0)} do país em {ref}.</p>')
        temporais = ""
        if (r["dec_total"] or 0) - (r["dec"] or 0) >= 0.05:
            temporais = (f'<p>Contando também os dias de temporal e as situações de emergência, que a ANEEL '
                         f'tira da conta oficial, foram <strong>{horas(r["dec_total"])}</strong>.</p>')
        destaque = f"""<div class="destaque">
<div class="numero"><span class="rotulo">Em {ref}, cada cliente ficou em média</span>
<span class="grande">{horas(r['dec'])}</span><span class="rotulo">sem luz, em {vezes(r['fec'])} quedas</span></div>
<div class="comparacao">{rel}
<p>Média do Brasil: <strong>{horas(comp_br)}</strong> · Média de {esc(NOMES_UF[uf])}: <strong>{horas(comp_uf)}</strong></p>
{temporais}{ranking}</div></div>"""

    parcial = ""
    if a and atual != ref:
        parcial = (f'<p class="aviso">Em {periodo_ano(atual, a["meses"])}, até agora: <strong>{horas(a["dec"])}</strong> '
                   f'sem luz em {vezes(a["fec"])} quedas por cliente.</p>')

    regioes = ""
    for ano in (atual, ref):
        lista = m["conjuntos"].get(ano)
        if lista:
            meses = max(c["meses"] for c in lista)
            regioes += (f'<h3>{esc(periodo_ano(ano, meses))}</h3>' + tabela_conjuntos(lista, ano, meses))

    media_tarifa = d.get("tarifa_media")
    mi = d.get("meses_intr", {})
    ano_causas = ref if m["causas"].get(ref) else atual
    causas = bloco_causas(m, ano_causas, mi.get(ano_causas, 12))
    ano_meses = d.get("ano_meses")
    meses_bloco = bloco_meses(m, ano_meses, mi.get(ano_meses, 12))
    analise = ""
    if causas or meses_bloco:
        analise = f'<section class="secao"><h2>Quando e por quê</h2><div class="grade">{causas}{meses_bloco}</div></section>'

    descricao = (f"{nome} ({uf}) ficou em média {horas(r['dec']) if r else '–'} sem energia por cliente em {ref}. "
                 f"Veja as regiões com mais quedas, as causas, a tarifa e o consumo de energia da cidade.")
    dados_ld = {
        "@context": "https://schema.org", "@type": "Dataset",
        "name": f"Falta de energia em {nome} ({uf})",
        "description": descricao,
        "spatialCoverage": {"@type": "Place", "name": f"{nome}, {uf}, Brasil"},
        "creator": {"@type": "Organization", "name": "ANEEL"},
        "license": "https://opendatacommons.org/licenses/odbl/",
        "isBasedOn": [PAGINAS["continuidade"], PAGINAS["interrupcoes"], PAGINAS["tarifas"]],
    }
    corpo = f"""<div class="conteudo">
<nav class="trilha"><a href="/">Brasil</a> › <a href="/estado/{uf.lower()}/">{esc(NOMES_UF[uf])}</a> › {esc(nome)}</nav>
<h1>Falta de energia em {esc(nome)} <span class="uf">{uf}</span></h1>
{destaque}
<a class="cruzado-cidade" data-cruzado href="https://fora-do-ar.clients.zenifra.com/cidade/{m['slug']}/" rel="noopener">📶 E a internet? Veja quanto tempo a internet fixa e a rede móvel ficaram fora do ar em {esc(nome)} →</a>
{parcial}
<section class="secao"><h2>Horas sem luz por ano</h2>
{grafico_anos(m, br, d['anos'])}
<p class="legenda"><span class="ponto oficial"></span> conta oficial da ANEEL <span class="ponto total"></span> com dias de temporal e emergência</p>
</section>
<section class="secao"><h2>As regiões da cidade</h2>
<p>A distribuidora divide a área que atende em <strong>conjuntos elétricos</strong>, cada um ligado a uma subestação
e com um limite de horas sem luz por ano definido pela ANEEL. Quando a distribuidora passa do limite, os clientes
daquela região recebem um desconto (compensação) na conta.</p>
{regioes}
</section>
{analise}
{bloco_ocorrencias(m)}
{pc.bloco_cidade(m, d)}
{pg.bloco_cidade(m, d)}
{bloco_tarifa(m, media_tarifa)}
<p class="nota fonte">Fonte: ANEEL, indicadores de continuidade (DEC/FEC), interrupções, tarifas homologadas, mercado das distribuidoras, BDGD, geração distribuída e cadastro de usinas; ONS; IBGE.
<a href="/sobre/">Como calculamos</a>.</p>
</div>"""
    extra = '<script type="application/ld+json">' + json.dumps(dados_ld, ensure_ascii=False) + "</script>"
    return layout(titulo, descricao, corpo, f"/cidade/{m['slug']}/", site_url, extra_head=extra)


def pagina_estado(uf: str, cidades: list[dict], d: dict, site_url: str) -> str:
    ref = d["ref"]
    nome = NOMES_UF[uf]
    ufd = d["ufs"].get(uf, {}).get(ref, {})
    com = [c for c in cidades if ref in c["anos"]]
    com.sort(key=lambda c: -(c["anos"][ref]["dec"] or 0))
    sem = [c for c in cidades if ref not in c["anos"]]
    maximo = max([c["anos"][ref]["dec"] or 0 for c in com] + [0.01])
    linhas = "".join(
        f"<tr><td class='n'>{i}</td><td><a href='/cidade/{c['slug']}/'>{esc(c['nome'])}</a></td>"
        f"<td class='n'>{horas(c['anos'][ref]['dec'])}</td><td>{_barra(100*(c['anos'][ref]['dec'] or 0)/maximo)}</td>"
        f"<td class='n'>{vezes(c['anos'][ref]['fec'])}</td></tr>"
        for i, c in enumerate(com, 1))
    sem_html = ""
    if sem:
        sem_html = ("<p class='nota'>Sem dados na ANEEL (em geral, atendidas por cooperativas): "
                    + ", ".join(f"<a href='/cidade/{c['slug']}/'>{esc(c['nome'])}</a>" for c in sem) + ".</p>")
    corpo = f"""<div class="conteudo">
<nav class="trilha"><a href="/">Brasil</a> › {esc(nome)}</nav>
<h1>Falta de energia em {esc(nome)}</h1>
<p class="lead">Em {ref}, cada cliente de {esc(nome)} ficou em média <strong>{horas(ufd.get('dec'))}</strong> sem luz,
em {vezes(ufd.get('fec'))} quedas. Média do Brasil: {horas(d['brasil'].get(ref, {}).get('dec'))}.</p>
<section class="secao"><h2>Cidades com mais tempo sem luz em {ref}</h2>
<div class="tabela-rolagem"><table class="tabela ranking">
<thead><tr><th class="n">#</th><th>Cidade</th><th class="n">Horas sem luz</th><th></th><th class="n">Quedas</th></tr></thead>
<tbody>{linhas}</tbody></table></div>{sem_html}</section>
{pc.bloco_estado(uf, d)}
{pg.bloco_estado(uf, d)}</div>"""
    return layout(f"Falta de energia em {nome}: ranking das cidades",
                  f"Quanto tempo cada cidade de {nome} fica sem energia por ano, segundo a ANEEL.",
                  corpo, f"/estado/{uf.lower()}/", site_url,
                  scripts=f'<script src="{asset("graficos.js")}" defer></script>')


# Só funciona com JavaScript, então nasce escondido.
INVERTER = '<button type="button" class="inverter" data-inverter hidden>Ver com menos</button>'


def pagina_inicio(d: dict, site_url: str) -> str:
    ref, atual = d["ref"], d["atual"]
    br = d["brasil"][ref]
    com = [m for m in d["municipios"].values() if ref in m["anos"]]
    piores = sorted(com, key=lambda m: -(m["anos"][ref]["dec"] or 0))[:15]
    capitais = [m for m in com if m["cod"] in CAPITAIS]
    capitais.sort(key=lambda m: -(m["anos"][ref]["dec"] or 0))

    def lista(ms):
        return "".join(
            f"<li><a href='/cidade/{m['slug']}/'>{esc(m['nome'])} <small>{m['uf']}</small></a>"
            f"<span>{horas(m['anos'][ref]['dec'])}</span></li>" for m in ms)

    estados = sorted(d["ufs"].items(), key=lambda kv: -(kv[1].get(ref, {}).get("dec") or 0))
    maximo = max([v.get(ref, {}).get("dec") or 0 for _, v in estados] + [0.01])
    linhas_uf = "".join(
        f"<tr data-uf='{uf}'><td><a href='/estado/{uf.lower()}/'>{esc(NOMES_UF[uf])}</a></td>"
        f"<td class='n'>{horas(v.get(ref, {}).get('dec'))}</td><td>{_barra(100*(v.get(ref, {}).get('dec') or 0)/maximo)}</td>"
        f"<td class='n'>{vezes(v.get(ref, {}).get('fec'))}</td></tr>" for uf, v in estados if uf in NOMES_UF)
    corpo = f"""<section class="hero"><div class="conteudo">
<h1>Quanto tempo a sua cidade fica <span class="destaque-texto">sem luz</span>?</h1>
<p class="lead">Em {ref}, cada cliente de energia do Brasil ficou em média <strong>{horas(br['dec'])}</strong> sem luz,
em {vezes(br['fec'])} quedas, segundo a ANEEL. Veja a sua cidade, as regiões dela e quanto custa a energia.</p>
<form class="busca grande" role="search" data-busca>
<label class="sr" for="busca-hero">Buscar cidade</label>
<input id="busca-hero" type="search" placeholder="Digite sua cidade, ex.: Sorocaba" autocomplete="off" data-busca-input>
<ul class="sugestoes" data-busca-lista hidden></ul>
</form></div></section>
<div class="conteudo">
<section class="secao" id="mapa"><h2>Mapa do Brasil</h2>
<div class="controles">
<label>Mostrar <select id="metrica">
<option value="dec">Horas sem luz (conta oficial)</option>
<option value="dec_total">Horas sem luz (com temporais)</option>
<option value="fec">Quedas por ano</option>
<option value="tarifa">Tarifa residencial (R$/kWh)</option>
<option value="casa">Consumo por casa (média da distribuidora)</option>
<option value="empresas">Consumo de empresas por morador</option>
<option value="solar">Casas com painel solar</option>
</select></label>
<label>Ano <select id="ano"></select></label>
</div>
<div class="mapa-caixa"><svg id="mapa-svg" role="img" aria-label="Mapa dos municípios do Brasil"></svg>
<div id="dica" class="dica" hidden></div><div id="legenda" class="legenda-mapa"></div>
<p id="carregando" class="carregando">Carregando o mapa…</p></div>
<p class="nota">Clique numa cidade para ver os detalhes. Role para aproximar. Em cinza, cidades sem dados na ANEEL (em geral, atendidas por cooperativas).</p>
</section>
<div class="grade" id="listas">
<section class="cartao" data-lista="cidades"><div class="lista-topo"><h2>As {len(piores)} cidades com mais tempo sem luz em {ref}</h2>{INVERTER}</div><ol class="lista-cidades">{lista(piores)}</ol><p class="nota" data-nota hidden></p></section>
<section class="cartao" data-lista="capitais" data-codigos="{','.join(str(c) for c in sorted(CAPITAIS))}"><div class="lista-topo"><h2>As capitais com mais tempo sem luz em {ref}</h2>{INVERTER}</div><ol class="lista-cidades">{lista(capitais)}</ol></section>
</div>
<section class="secao" id="estados" data-lista="estados"><div class="lista-topo"><h2>Os estados com mais tempo sem luz em {ref}</h2>{INVERTER}</div>
<div class="tabela-rolagem"><table class="tabela ranking">
<thead><tr><th>Estado</th><th class="n">Horas sem luz</th><th></th><th class="n">Quedas</th></tr></thead>
<tbody>{linhas_uf}</tbody></table></div></section>
{pc.bloco_inicio(d)}
{pg.bloco_inicio(d)}
<section class="secao"><h2>Como ler os números</h2>
<div class="grade">
<div class="cartao"><h3>Horas sem luz (DEC)</h3><p>Quanto tempo, em média, cada cliente ficou sem energia no ano. Só entram as quedas de 3 minutos ou mais.</p></div>
<div class="cartao"><h3>Quedas (FEC)</h3><p>Quantas vezes, em média, a energia de cada cliente caiu no ano.</p></div>
<div class="cartao"><h3>Conta oficial × com temporais</h3><p>A ANEEL tira da conta oficial os dias críticos, como grandes temporais, e as situações de emergência. Mostramos os dois números.</p></div>
</div></section>
</div>"""
    scripts = ('<script src="/vendor/d3.min.js" defer></script>'
               '<script src="/vendor/topojson-client.min.js" defer></script>'
               f'<script src="{asset("listas.js")}" defer></script>'
               f'<script src="{asset("mapa.js")}" defer></script>')
    return layout("Falta de Luz: quanto tempo a sua cidade fica sem energia",
                  f"Mapa da falta de energia no Brasil: horas sem luz e quedas por cidade e por região, causas e tarifa, com dados oficiais da ANEEL até {atual}.",
                  corpo, "/", site_url, extra_head=GOOGLE_VERIFICACAO, scripts=scripts)


def pagina_sobre(d: dict, site_url: str, gerado: str) -> str:
    corpo = f"""<div class="conteudo texto">
<h1>Sobre os dados</h1>
<p>Este site reúne dados abertos da Agência Nacional de Energia Elétrica (ANEEL) para mostrar quanto tempo cada
cidade e cada região fica sem energia. Os dados foram atualizados em {data_br(gerado)}.</p>
<h2>De onde vêm os números</h2>
<ul>
<li><a href="{PAGINAS['continuidade']}" rel="noopener">Indicadores coletivos de continuidade (DEC e FEC)</a>: horas sem luz e quedas por mês em cada conjunto elétrico, e os limites de cada um.</li>
<li><a href="{PAGINAS['municipios']}" rel="noopener">IndQual Município</a>: em quais cidades fica cada conjunto elétrico.</li>
<li><a href="{PAGINAS['interrupcoes']}" rel="noopener">Interrupções de energia nas redes de distribuição</a>: cada queda registrada, com data, duração, clientes atingidos e causa.</li>
<li><a href="{PAGINAS['tarifas']}" rel="noopener">Tarifas homologadas das distribuidoras</a>: tarifa residencial em vigor.</li>
<li><a href="{PAGINAS['ibge']}" rel="noopener">Malha municipal do IBGE</a>: o desenho das cidades no mapa.</li>
</ul>
<h2>Como calculamos</h2>
<ul>
<li><strong>Conjunto elétrico</strong> é a menor área para a qual a ANEEL publica esses indicadores. Em geral, corresponde à área atendida por uma subestação e cobre alguns bairros. Não existe dado público por bairro.</li>
<li>O número de <strong>cada cidade</strong> é a média dos conjuntos que a atendem, com peso pelo número de clientes de cada conjunto que fica na cidade. Um conjunto pode atender várias cidades. A ANEEL diz quais, mas não quantos clientes ficam em cada uma. Estimamos essa parte pela fatia dos clientes atingidos por quedas do conjunto em cada cidade, com o registro de interrupções mais recente. Por isso, a página de uma cidade pode listar regiões de cidades vizinhas, com a parte estimada que fica nela. Para Sorocaba (SP), o cálculo dá 3,3 horas em 2025. A CPFL divulgou 2,9 horas.</li>
<li>O ano usa a soma dos 12 meses. O ano corrente mostra os meses já publicados pela ANEEL, que costuma ter alguns meses de atraso.</li>
<li><strong>Conta oficial</strong> é o DEC/FEC apurado como manda a regulação (sem dias críticos, situações de emergência e falhas de fora da rede de distribuição). <strong>Com temporais</strong> soma todas essas parcelas.</li>
<li>Nas causas e nos maiores apagões, tiramos os registros que não são falta de energia na rede: corte por falta de pagamento, defeito só na instalação do cliente e obras pedidas pelo próprio cliente.</li>
<li>A <strong>tarifa</strong> é a residencial convencional (subgrupo B1), soma da TE e da TUSD, sem impostos, iluminação pública e bandeira tarifária.</li>
<li>A base da ANEEL repete cada linha dos indicadores. Removemos as repetições antes de somar. Com isso, a média da CPFL Piratininga em 2025 dá 3,86 horas, o mesmo número divulgado pela distribuidora.</li>
<li>Cidades atendidas por cooperativas de eletrificação não aparecem nas bases da ANEEL.</li>
</ul>
{pc.sobre_consumo(d)}
{pg.sobre_geracao(d)}
<h2>Código aberto</h2>
<p>O código que baixa, calcula e gera este site está em <a href="https://github.com/ramonpaolo/falta-de-luz" rel="noopener">github.com/ramonpaolo/falta-de-luz</a>.
Os dados são da ANEEL, sob a licença <a href="https://opendatacommons.org/licenses/odbl/" rel="noopener">ODbL</a>, e os do ONS, sob a <a href="https://creativecommons.org/licenses/by/4.0/" rel="noopener">CC BY</a>.</p>
</div>"""
    return layout("Sobre os dados | Falta de Luz",
                  "De onde vêm e como são calculados os números de falta de energia do site.",
                  corpo, "/sobre/", site_url)


def pagina_consumo(d: dict, site_url: str) -> str:
    return layout("Consumo de energia no Brasil: por estado, por cidade e por casa",
                  "Quanta energia o Brasil consome, quem consome mais, quanto gasta uma casa em cada estado e a relação com a conta de luz, as quedas e a energia solar.",
                  pc.corpo_consumo(d), "/consumo/", site_url,
                  scripts=f'<script src="{asset("graficos.js")}" defer></script>')


def pagina_geracao(d: dict, site_url: str) -> str:
    return layout("Geração de energia no Brasil agora: água, vento, sol e térmicas",
                  "De onde vem a energia do Brasil agora e nos últimos 12 meses: fontes, mapa das usinas, quem gera e quem usa em cada estado e a troca entre as regiões.",
                  pg.corpo_geracao(d), "/geracao/", site_url,
                  scripts=('<script src="/vendor/d3.min.js" defer></script>'
                           '<script src="/vendor/topojson-client.min.js" defer></script>'
                           f'<script src="{asset("graficos.js")}" defer></script>'
                           f'<script src="{asset("geracao.js")}" defer></script>'))


def pagina_404(site_url: str) -> str:
    corpo = """<div class="conteudo texto"><h1>Página não encontrada</h1>
<p>Use a busca acima para achar sua cidade ou <a href="/">volte para o mapa</a>.</p></div>"""
    return layout("Página não encontrada | Falta de Luz", "Página não encontrada.", corpo, "/404.html", site_url)


# Códigos IBGE das capitais.
CAPITAIS = {
    1200401, 2704302, 1600303, 1302603, 2927408, 2304400, 5300108, 3205309, 5208707,
    2111300, 5103403, 5002704, 3106200, 1501402, 2507507, 4106902, 2611606, 2211001,
    3304557, 2408102, 4314902, 1100205, 1400100, 4205407, 3550308, 2800308, 1721000,
}
