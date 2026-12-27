"""Blocos e página de geração de energia."""

from __future__ import annotations

from .fontes import PAGINAS
from .formato import NOMES_UF, energia, esc, mes_ano, num
from .geracao import COM_ISOLADOS, FONTES, GRUPOS, MAPA_MINIMO_MW, REGIAO_DA_UF, REGIOES
from .paginas_consumo import barras_partes

NA_REGIAO = {"SE": "no Sudeste e Centro-Oeste", "NE": "no Nordeste", "S": "no Sul", "N": "no Norte"}
DA_REGIAO = {"SE": "do Sudeste e Centro-Oeste", "NE": "do Nordeste", "S": "do Sul", "N": "do Norte"}


def potencia(mw: float) -> str:
    if mw >= 1000:
        return f"{num(mw / 1000, 1)} GW"
    if mw >= 10:
        return f"{num(mw, 0)} MW"
    return f"{num(mw, 1)} MW" if mw >= 1 else f"{num(max(mw * 1000, 1), 0)} kW"


def grande(texto: str) -> str:
    return texto.replace(" ", "<small> ", 1) + "</small>"


def barras_fontes(fontes: dict[str, float]) -> str:
    total = sum(fontes.values())
    itens = sorted(((k, v) for k, v in fontes.items() if v > 0), key=lambda t: -t[1])
    return barras_partes([(FONTES[k], 100 * v / total, energia(v * 1000)) for k, v in itens]) if total else ""


def lista_usinas(usinas: list[dict], n: int, uf: str = "") -> str:
    itens = []
    for u in usinas[:n]:
        gerou = f" · gerou {energia(u['mwh'] * 1000)}" if u["mwh"] else ""
        sigla = f" <small>{u['uf']}</small>" if not uf else ""
        itens.append(f"<li><span>{potencia(u['mw'])}</span>{esc(u['nome'])}{sigla}"
                     f"<small class='sub'>{esc(u.get('tipo') or FONTES[u['fonte']])}{gerou}</small></li>")
    return f'<ol class="lista-cidades usinas">{"".join(itens)}</ol>'


def frase_regiao(r: str, g: dict) -> str:
    """De onde vem o que a região usa, no saldo de 12 meses."""
    x = g["regioes"][r]
    if x["saldo"] >= 0:
        gerou = x["usa"] + x["saldo"]
        return (f"Nos 12 meses até {mes_ano(*g['fim'])}, as usinas {DA_REGIAO[r]} geraram mais do que a região usou: "
                f"<strong>{num(100 * x['saldo'] / gerou, 0)}%</strong> foi para o resto do país.")
    fora = 100 * -x["saldo"] / x["usa"]
    vem = [REGIOES[a] for a, b, _ in g["trocas"] if b == r]
    de = f" Veio principalmente do {' e do '.join(vem)}." if vem else ""
    return (f"Nos 12 meses até {mes_ano(*g['fim'])}, de cada 100 kWh usados {NA_REGIAO[r]}, <strong>{num(100 - fora, 0)}</strong> "
            f"foram gerados na própria região e <strong>{num(fora, 0)}</strong> vieram de fora.{de}")


def bloco_cidade(m: dict, d: dict) -> str:
    g = d.get("geracao")
    if not g:
        return ""
    nome, r = esc(m["nome"]), REGIAO_DA_UF[m["uf"]]
    usinas = m.get("usinas", [])
    if usinas:
        mw = sum(u["mw"] for u in usinas)
        por_fonte: dict[str, float] = {}
        for u in usinas:
            por_fonte[u["fonte"]] = por_fonte.get(u["fonte"], 0) + u["mw"]
        principal = max(por_fonte, key=por_fonte.get)
        divisa = [u for u in usinas if len(u["cods"]) > 1]
        medidas = [u for u in usinas if u["mwh"]]
        c = m.get("consumo") or {}
        vezes = ""
        if medidas and c.get("pj") and not c.get("pj_incompleto") and c.get("casas_kwh"):
            razao = sum(u["mwh"] for u in medidas) * 1000 / (c["pj"] + c["casas_kwh"])
            gerou = energia(sum(u["mwh"] for u in medidas) * 1000)
            quanto = (f"cerca de {num(razao, 0 if razao >= 10 else 1)} vezes tudo o que a cidade usa" if razao >= 1.5 else
                      "perto do que a cidade usa" if razao >= 0.75 else f"cerca de {num(100 * razao, 0) if razao >= .01 else 'menos de 1'}% do que a cidade usa")
            quais = "A usina medida" if len(medidas) == 1 else f"As {len(medidas)} usinas medidas"
            vezes = f"<p>{quais} pelo ONS {'gerou' if len(medidas) == 1 else 'geraram'} <strong>{gerou}</strong> em 12 meses, {quanto}.</p>"
        resto = f'<p class="nota">E mais {num(len(usinas) - 5, 0)} usinas menores.</p>' if len(usinas) > 6 else ""
        if len(usinas) == 6:
            resto = '<p class="nota">E mais uma usina menor.</p>'
        geradores = (" A lista inclui geradores próprios de empresas, como shoppings e supermercados."
                     if any(u["fonte"] in ("fossil", "gas") and u["mw"] < 5 for u in usinas) else "")
        itaipu = " Itaipu inclui a energia que o Brasil compra do lado paraguaio." if any(u["nome"] == "Itaipu" for u in usinas) else ""
        nota_divisa = " Usina na divisa conta inteira em cada cidade." if divisa else ""
        so = len(por_fonte) == 1
        cartao = f"""<div class="cartao numero-cartao"><p class="rotulo">{'Usina que fica' if len(usinas) == 1 else 'Usinas que ficam'} em {nome}</p>
<p class="grande">{grande(potencia(mw))}</p>
<p>{'Em 1 usina' if len(usinas) == 1 else f'Em {num(len(usinas), 0)} usinas'}{f", {'' if so else 'principalmente '}de {FONTES[principal].split(' (')[0].lower()}"}.</p>{vezes}
{lista_usinas(usinas, 5, m['uf'])}{resto}
<p class="nota">Potência em operação no <a href="{PAGINAS['siga']}" rel="noopener">cadastro da ANEEL</a>. Não conta os painéis solares nos telhados.{geradores}{itaipu}{nota_divisa}</p></div>"""
    else:
        cartao = f"""<div class="cartao numero-cartao"><p class="rotulo">Usinas que ficam em {nome}</p>
<p class="grande">Nenhuma</p><p>Fora os painéis solares nos telhados, a energia da cidade vem toda de fora.</p>
<p class="nota">Segundo o <a href="{PAGINAS['siga']}" rel="noopener">cadastro de usinas da ANEEL</a>.</p></div>"""
    isolados = (" Algumas cidades e vilas do estado não estão ligadas à rede nacional e usam usinas próprias, em geral a óleo diesel."
                if m["uf"] in COM_ISOLADOS else "")
    return f"""<section class="secao" id="geracao"><h2>De onde vem a energia de {nome}</h2>
<p>A energia de todas as usinas se mistura na rede nacional. Por isso, ninguém consegue dizer de qual usina vem a luz de uma cidade. Dá para saber quais usinas ficam nela e como a região é abastecida.</p>
<div class="grade dupla">{cartao}
<div class="cartao"><h3>O que as usinas {DA_REGIAO[r]} geram</h3>{barras_fontes(g['regioes'][r]['fontes'])}
<p>{frase_regiao(r, g)}</p>
<p class="nota">Divisão de regiões do ONS, que opera a rede. Inclui painéis solares nos telhados.{isolados}</p></div>
</div><p class="nota"><a href="/geracao/">Veja a geração do Brasil agora e o mapa das usinas</a>.</p></section>"""


def bloco_estado(uf: str, d: dict) -> str:
    g = d.get("geracao")
    if not g:
        return ""
    e, nome = g["estados"][uf], esc(NOMES_UF[uf])
    compara = ""
    if e["pct_consumo"]:
        rel = "mais do que usa" if e["pct"] > e["pct_consumo"] * 1.1 else "menos do que usa" if e["pct"] < e["pct_consumo"] * .9 else "perto do que usa"
        compara = f"<p>É {num(e['pct'], 1)}% da energia gerada no país. O estado usa {num(e['pct_consumo'], 1)}%: gera {rel}.</p>"
    return f"""<section class="secao" id="geracao"><h2>Geração de energia</h2>
<div class="grade dupla">
<div class="cartao numero-cartao"><p class="rotulo">Nos 12 meses até {mes_ano(*g['fim'])}</p><p class="grande">{grande(energia(e['mwh'] * 1000))}</p>
{compara}{barras_fontes(e['fontes'])}</div>
<div class="cartao"><h3>As maiores usinas</h3>{lista_usinas(e['usinas'], 8, uf)}
<p class="nota">Usina na divisa aparece nos dois estados, mas a energia dela conta em um só. Parques de vento e de sol são cadastrados em partes, por isso parecem menores.</p></div>
</div><p class="nota">Fontes: <a href="{PAGINAS['ons_usina']}" rel="noopener">ONS</a> (energia gerada, com painéis nos telhados) e <a href="{PAGINAS['siga']}" rel="noopener">ANEEL</a> (usinas). <a href="/geracao/">Veja o Brasil</a>.</p></section>"""


def bloco_inicio(d: dict) -> str:
    g = d.get("geracao")
    if not g:
        return ""
    parte = lambda *fs: f"{num(100 * sum(g['brasil'].get(f, 0) for f in fs) / g['mwh'], 0)}<small>%</small>"
    return f"""<section class="secao" id="geracao"><h2>De onde vem a energia</h2>
<div class="grade">
<div class="cartao numero-cartao"><p class="rotulo">Água</p><p class="grande">{parte('agua')}</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Vento e sol</p><p class="grande">{parte('vento', 'sol')}</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Térmicas e nuclear</p><p class="grande">{parte('gas', 'fossil', 'bio', 'nuclear')}</p></div>
</div><p><a href="/geracao/">Veja a geração agora, ao vivo, e o mapa das usinas →</a></p></section>"""


# ------------------------------------------------------------ página nacional

def legenda() -> str:
    return '<p class="legenda">' + "".join(
        f'<span class="chave"><span class="ponto g-{k}"></span> {n}</span>' for k, n in GRUPOS.items()) + "</p>"


ORDEM_DIA = ["termica", "agua", "vento", "sol"]  # de baixo para cima no gráfico do dia


def grafico_dia(horas: list[dict]) -> str:
    """Média de cada hora do dia, por fonte."""
    maximo = max(sum(x[k] for k in ORDEM_DIA) for x in horas)
    cols = []
    for x in horas:
        total = sum(x[k] for k in ORDEM_DIA)
        dica = f"<strong>{x['h']} h: {num(total / 1000, 1)} GW</strong><br>" + "<br>".join(
            f"{GRUPOS[k]}: {num(x[k] / 1000, 1)} GW" for k in reversed(ORDEM_DIA))
        pilha = "".join(f'<span class="g-{k}" style="flex-grow:{x[k]:.0f}"></span>' for k in reversed(ORDEM_DIA) if x[k] / maximo > .003)
        rot = f"<small>{x['h']} h</small>" if x["h"] % 6 == 0 else "<small></small>"
        cols.append(f'<div class="col" tabindex="0" data-dica="{esc(dica)}"><span class="pilha" style="height:{95 * total / maximo:.1f}%">{pilha}</span>{rot}</div>')
    tabela = "".join(f"<tr><td>{x['h']} h</td>" + "".join(f"<td class='n'>{num(x[k] / 1000, 1)}</td>" for k in GRUPOS) + "</tr>" for x in horas)
    return (f'{legenda()}<div class="colunas dia">{"".join(cols)}</div>'
            '<details class="tabela-dados"><summary>Ver os números (GW)</summary><div class="tabela-rolagem"><table class="tabela"><thead><tr><th>Hora</th>'
            + "".join(f'<th class="n">{n}</th>' for n in GRUPOS.values()) + f"</tr></thead><tbody>{tabela}</tbody></table></div></details>")


def tabela_regioes(g: dict) -> str:
    linhas = []
    for r, x in sorted(g["regioes"].items(), key=lambda t: -t[1]["usa"]):
        gera = sum(x["fontes"].values())
        principal = max(x["fontes"], key=x["fontes"].get)
        saldo = f"manda {energia(x['saldo'] * 1000)}" if x["saldo"] >= 0 else f"recebe {energia(-x['saldo'] * 1000)}"
        linhas.append(f"<tr><td>{REGIOES[r]}</td><td class='n'>{energia(gera * 1000)}</td><td class='n'>{energia(x['usa'] * 1000)}</td>"
                      f"<td class='n'>{saldo}</td><td>{FONTES[principal].split(' (')[0]} ({num(100 * x['fontes'][principal] / gera, 0)}%)</td></tr>")
    return ('<div class="tabela-rolagem"><table class="tabela"><thead><tr><th>Região</th><th class="n">Gerou</th><th class="n">Usou</th>'
            f'<th class="n">No saldo</th><th>Principal fonte</th></tr></thead><tbody>{"".join(linhas)}</tbody></table></div>')


def tabela_estados(g: dict) -> str:
    cols = ["Estado", "Gerou em 12 meses", "Parte do que o país gera", "Parte do que o país usa", "Principal fonte"]
    cab = "".join(f'<th{"" if i in (0, 4) else " class=n"}{" aria-sort=descending" if i == 1 else ""}><button type="button">{c}</button></th>'
                  for i, c in enumerate(cols))
    linhas = []
    for uf, e in sorted(g["estados"].items(), key=lambda t: -t[1]["mwh"]):
        f = max(e["fontes"], key=e["fontes"].get) if e["fontes"] else None
        parte = 100 * e["fontes"][f] / e["mwh"] if f and e["mwh"] else 0
        linhas.append(
            f"<tr><td data-v='{esc(NOMES_UF[uf])}'><a href='/estado/{uf.lower()}/#geracao'>{esc(NOMES_UF[uf])}</a></td>"
            f"<td class='n' data-v='{e['mwh']:.0f}'>{energia(e['mwh'] * 1000)}</td><td class='n' data-v='{e['pct']:.3f}'>{num(e['pct'], 1)}%</td>"
            f"<td class='n' data-v='{e['pct_consumo'] or 0:.3f}'>{num(e['pct_consumo'], 1) if e['pct_consumo'] else '–'}%</td>"
            f"<td data-v='{parte:.2f}'>{FONTES[f].split(' (')[0] if f else '–'} ({num(parte, 0)}%)</td></tr>")
    return f'<div class="tabela-rolagem"><table class="tabela ordenavel"><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>'


def corpo_geracao(d: dict) -> str:
    g = d["geracao"]
    total = g["mwh"]
    limpa = 100 * sum(g["brasil"].get(k, 0) for k in ("agua", "vento", "sol")) / total
    pico = max(g["horas"], key=lambda x: x["sol"])
    noite = max(g["horas"], key=lambda x: x["agua"])
    sobra = [NOMES_UF[uf] for uf, e in sorted(g["estados"].items(), key=lambda t: (t[1]["pct_consumo"] or 0) - t[1]["pct"])][:3]
    falta = sorted(g["estados"].items(), key=lambda t: t[1]["pct"] - (t[1]["pct_consumo"] or 0))[0]
    filtros = "".join(f'<label><input type="radio" name="fonte" value="{i}"> <span class="ponto g-{k}"></span> {n}</label>'
                      for i, (k, n) in enumerate(GRUPOS.items()))
    return f"""<div class="conteudo">
<nav class="trilha"><a href="/">Brasil</a> › Geração</nav>
<h1>De onde vem a energia do Brasil</h1>
<section class="secao" id="agora" data-agora><h2>Agora <small id="agora-hora" class="ao-vivo"></small></h2>
<div class="grade dupla"><div class="cartao numero-cartao"><p class="rotulo">O Brasil está usando</p><p class="grande" id="agora-carga">…</p><div id="agora-fontes"></div></div>
<div class="cartao"><h3>Quem manda e quem recebe energia</h3><div id="agora-regioes"></div></div></div>
<p class="nota" id="agora-nota">Dados ao vivo do <a href="{PAGINAS['ons_agora']}" rel="noopener">ONS</a>, que opera a rede nacional. Atualiza sozinho a cada minuto.</p>
<h3 id="hoje-titulo">A geração de hoje, hora a hora</h3>{legenda()}<div id="hoje" class="hoje"><p class="nota">Carregando…</p></div></section>
<section class="secao"><h2>Em 12 meses, {num(limpa, 0)}% veio de água, vento e sol</h2>
<p>Até {mes_ano(*g['fim'])}, as usinas e os painéis nos telhados geraram {energia(total * 1000)}.</p>
<div class="grade dupla"><div class="cartao">{barras_fontes(g['brasil'])}</div>
<div class="cartao"><h3>As usinas que mais geraram</h3>{lista_usinas(g['maiores'], 8)}
<p class="nota">Itaipu inclui a energia que o Brasil compra do lado paraguaio.</p></div></div></section>
<section class="secao"><h2>De dia é o sol, de noite é a água</h2>
<p>Perto das {pico['h']} h, o sol gera em média {num(pico['sol'] / 1000, 0)} GW, e as hidrelétricas diminuem para guardar água. Às {noite['h']} h, já sem sol, elas chegam a {num(noite['agua'] / 1000, 0)} GW.</p>
{grafico_dia(g['horas'])}
<p class="nota">Média de cada hora do dia nos 12 meses até {mes_ano(*g['fim'])}, no horário de Brasília.</p></section>
<section class="secao" id="mapa-usinas"><h2>Onde ficam as usinas</h2>
<p>São {num(len(g['mapa']), 0)} usinas de {MAPA_MINIMO_MW} MW ou mais. Quanto maior o círculo, maior a potência.</p>
<div class="filtros" role="radiogroup" aria-label="Fonte de energia"><label><input type="radio" name="fonte" value="" checked> Todas</label>{filtros}</div>
<div class="mapa-caixa"><svg id="usinas-svg" role="img" aria-label="Mapa das usinas de energia do Brasil"></svg><div id="usinas-dica" class="dica" hidden></div></div>
<p class="nota">Clique numa usina para ver a cidade onde ela fica.</p></section>
<section class="secao"><h2>As regiões trocam energia o tempo todo</h2>
<p>O Nordeste, com vento e sol, e o Norte, com grandes hidrelétricas, abastecem parte do Sudeste, do Centro-Oeste e do Sul.</p>
{tabela_regioes(g)}<p class="nota">Nos 12 meses até {mes_ano(*g['fim'])}. As regiões são as do ONS: Acre e Rondônia ficam com o Sudeste e Centro-Oeste, e o Maranhão, com o Norte. O que cada região usa inclui as perdas na rede. A conta não fecha exata porque também há troca com Argentina e Uruguai.</p></section>
<section class="secao" id="estados"><h2>Quem gera e quem usa</h2>
<p>{sobra[0]}, {sobra[1]} e {sobra[2]} são os que mais geram além da sua parte no consumo. {NOMES_UF[falta[0]]} é o contrário: gera {num(falta[1]['pct'], 0)}% da energia do país e usa {num(falta[1]['pct_consumo'], 0)}%.</p>
{tabela_estados(g)}</section>
<p class="nota">Fontes: ONS (<a href="{PAGINAS['ons_usina']}" rel="noopener">geração por usina</a>, <a href="{PAGINAS['ons_balanco']}" rel="noopener">balanço das regiões</a>, <a href="{PAGINAS['ons_trocas']}" rel="noopener">troca entre regiões</a>), <a href="{PAGINAS['siga']}" rel="noopener">cadastro de usinas da ANEEL</a> e consumo da EPE. <a href="/sobre/#geracao">Como calculamos</a>.</p>
</div>"""


def sobre_geracao(d: dict) -> str:
    g = d.get("geracao")
    if not g:
        return ""
    return f"""<h2 id="geracao">Geração de energia</h2>
<ul>
<li><strong>De onde vem a energia de uma cidade</strong>: quase todo o país está ligado em uma só rede, e a energia de todas as usinas se mistura nela. Por isso mostramos as usinas que ficam na cidade e como a região é abastecida, e não uma usina de origem. As distribuidoras compram energia por contrato, mas não achamos esses contratos em dados abertos.</li>
<li><strong>Energia gerada</strong>: <a href="{PAGINAS['ons_usina']}" rel="noopener">geração por usina do ONS</a>, hora a hora, nos 12 meses até {mes_ano(*g['fim'])}. Inclui a estimativa do ONS para pequenas usinas e painéis solares nos telhados. Parques de vento e de sol são medidos em conjunto, então a maioria não tem número próprio.</li>
<li><strong>Usinas em cada cidade</strong>: <a href="{PAGINAS['siga']}" rel="noopener">cadastro da ANEEL (SIGA)</a>, só as que estão em operação. Potência é o máximo que a usina consegue gerar, não o que ela gera todo dia. Uma hidrelétrica na divisa conta inteira em cada cidade.</li>
<li><strong>Parte do que o país gera e usa</strong>: compara a parte do estado na geração (ONS) com a parte no consumo (<a href="{PAGINAS['epe']}" rel="noopener">EPE</a>). Comparar os totais direto daria errado, porque uma parte da energia se perde no caminho.</li>
<li><strong>Agora</strong>: a sua página busca os números direto no ONS. Se o serviço dele estiver fora do ar, essa parte some.</li>
</ul>"""
