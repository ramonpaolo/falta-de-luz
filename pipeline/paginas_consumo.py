"""Blocos e página de consumo de energia."""

from __future__ import annotations

from .consumo import CLASSES_BDGD
from .fontes import PAGINAS
from .formato import MESES, MESES_CURTOS, NOMES_UF, energia, esc, horas, mes_ano, num, reais

# Cores validadas para daltonismo na ordem em que aparecem empilhadas.
CLASSES = [("casas", "Casas"), ("industria", "Indústria"), ("comercio", "Comércio e serviços"),
           ("outros", "Outros (agro, setor público, iluminação)")]
POP_MINIMA = 20_000  # para rankings de cidades: tira distorções de cidades muito pequenas


def compara(valor: float | None, base: float | None, nome: str, inicio: bool = False) -> str:
    """'18% acima da média do Brasil'; com inicio=True, começa com maiúscula."""
    t = _compara(valor, base, nome)
    return t[:1].upper() + t[1:] if inicio else t


def _compara(valor: float | None, base: float | None, nome: str) -> str:
    if not valor or not base:
        return ""
    dif = 100 * (valor / base - 1)
    if abs(dif) < 3:
        return f"igual à {nome}" if abs(dif) < 0.5 else f"perto da {nome}"
    if dif >= 150:
        return f"{num(valor / base, 1)} vezes a {nome}"
    return f"{num(abs(dif), 0)}% {'acima' if dif > 0 else 'abaixo'} da {nome}"


def barras_partes(partes: list[tuple[str, float, str]]) -> str:
    """Lista com barra: (nome, %, texto do valor)."""
    return '<ul class="causas partes">' + "".join(
        f'<li><span class="causa-nome">{esc(n)}</span><span class="barra azul"><span style="width:{max(p, 0.5):.1f}%"></span></span>'
        f'<span class="causa-pct" title="{esc(t)}">{num(p, 0) if p >= 1 else "&lt;1"}%</span></li>' for n, p, t in partes) + "</ul>"


# --------------------------------------------------------------------- cidade

def bloco_cidade(m: dict, d: dict) -> str:
    c, g = m.get("consumo"), d.get("consumo")
    if not c or not g:
        return ""
    br, uf = g["estados"]["BR"], NOMES_UF[m["uf"]]
    cartoes = []

    if c["casa"]:
        if c["casa_origem"] == "distribuidora":
            nomes = [x["agente"] for x in m["distribuidoras"] if x.get("casa")]
            origem = (f'Média das casas atendidas por {esc(" e ".join(nomes[:3]))} nos 12 meses até {mes_ano(*g["samp_fim"])}, '
                      "sem contar as que têm painel solar.")
        else:
            origem = f'Média das casas de {esc(uf)} nos 12 meses até {mes_ano(*g["fim"])}.'
        cartoes.append(f"""<div class="cartao numero-cartao"><p class="rotulo">Cada casa usa em média</p>
<p class="grande">{num(c['casa'], 0)}<small> kWh por mês</small></p>
<p>{compara(c['casa'], c['casa_brasil'], 'média do Brasil', True)} ({num(c['casa_brasil'], 0)} kWh).</p>
<p class="nota">{origem} A ANEEL não publica o consumo das casas por cidade.</p></div>""")

    if c["pj"] and c["pj_incompleto"]:
        cartoes.append(f"""<div class="cartao numero-cartao"><p class="rotulo">Empresas e setor público em {g['ano_pj']}</p>
<p class="grande">Dado incompleto</p>
<p>A distribuidora declarou à ANEEL só uma parte das empresas da cidade. As que aparecem usaram <strong>{energia(c['pj'])}</strong> no ano. O total real é maior.</p>
<p class="nota">Por isso a cidade fica fora das comparações de consumo de empresas.</p></div>""")
    elif c["pj"]:
        partes = [(CLASSES_BDGD[k], 100 * kwh / c["pj"], energia(kwh)) for k, _, kwh in c["classes"]]
        por_pessoa = ""
        if c["pj_por_pessoa"]:
            por_pessoa = (f'<p>São {num(c["pj_por_pessoa"], 0)} kWh por morador, '
                          f'{compara(c["pj_por_pessoa"], br["pj"]["por_pessoa"], "média do Brasil")} '
                          f'({num(br["pj"]["por_pessoa"], 0)} kWh).</p>')
        cartoes.append(f"""<div class="cartao numero-cartao"><p class="rotulo">Empresas e setor público usaram em {g['ano_pj']}</p>
<p class="grande">{energia(c['pj']).replace(' ', '<small> ', 1)}</small></p>
{por_pessoa}{barras_partes(partes)}
<p class="nota">Soma das ligações com CNPJ. Não entram a iluminação das ruas, empresas ligadas direto às linhas de transmissão nem produtores rurais sem CNPJ.</p></div>""")

    s = c["solar"]
    if s:
        if s["casas"] and c["solar_pct"]:
            um_em = 100 / c["solar_pct"]
            frase = (f'<p class="grande">1 em cada {num(um_em, 0)}<small> casas</small></p>' if um_em >= 1.5 else
                     '<p class="grande">A maioria<small> das casas</small></p>')
            pos = c.get("pos_solar")
            rank = f' É a {pos[0]}ª cidade com mais painéis por casa entre as {pos[1]} do estado.' if pos and pos[1] > 1 else ""
            cartoes.append(f"""<div class="cartao numero-cartao"><p class="rotulo">Casas com painel solar</p>
{frase}<p>São {num(s['casas'], 0)} casas com painel próprio ({num(c['solar_pct'], 1)}%). Média do Brasil: {num(br['solar']['pct'], 1)}%.{rank}</p>
<p>Somando comércio, indústria e agro, a cidade tem <strong>{num(s['kw'] / 1000, 1)} MW</strong> de energia solar conectada à rede.</p></div>""")
        else:
            cartoes.append(f"""<div class="cartao numero-cartao"><p class="rotulo">Energia solar conectada à rede</p>
<p class="grande">{num(s['kw'] / 1000, 1)}<small> MW</small></p><p>Em {num(s['sistemas'], 0)} sistemas na cidade.</p></div>""")

    fatos = []
    if c["pj"] and not c["pj_incompleto"] and c["casas_kwh"]:
        total = c["pj"] + c["casas_kwh"]
        fatos.append(f'A cidade toda usa cerca de <strong>{energia(total)} por ano</strong>: '
                     f'{num(100 * c["casas_kwh"] / total, 0)}% nas casas e {num(100 * c["pj"] / total, 0)}% nas empresas e no setor público.')
    if c["nao_entregue"]:
        casas = c["nao_entregue"] / c["casa"]
        fatos.append(f'Nas quedas de {g["ano_pj"]}, cerca de <strong>{energia(c["nao_entregue"])}</strong> deixaram de chegar aos clientes. '
                     f'É o que {num(casas, 0)} {"casa gasta" if round(casas) == 1 else "casas gastam"} em um mês.')
    if c["pj_por_pib"]:
        fatos.append(f'Para cada R$ 1.000 que a economia da cidade produz, empresas e setor público usam '
                     f'<strong>{num(c["pj_por_pib"], 0 if c["pj_por_pib"] >= 10 else 1)} kWh</strong> '
                     f'(Brasil: {num(br["pj"]["por_pib"], 0)} kWh).')
    if fatos:
        cartoes.append('<div class="cartao"><h3>Cruzando os dados</h3><ul class="fatos">'
                       + "".join(f"<li>{f}</li>" for f in fatos)
                       + '</ul><p class="nota">O consumo das casas da cidade é uma estimativa. <a href="/sobre/#consumo">Como calculamos</a>.</p></div>')
    if not cartoes:
        return ""
    return (f'<section class="secao" id="consumo"><h2>Quanta energia {esc(m["nome"])} consome</h2><div class="grade dupla">'
            + "".join(cartoes) + '</div><p class="nota"><a href="/consumo/">Veja o consumo do Brasil e compare os estados</a>.</p></section>')


# ------------------------------------------------------------------- gráficos

def legenda() -> str:
    return '<p class="legenda">' + "".join(
        f'<span class="chave"><span class="ponto c-{k}"></span> {esc(n)}</span>' for k, n in CLASSES) + "</p>"


def grafico_classes(anos: dict[int, dict]) -> str:
    """Colunas empilhadas por ano e classe, com a tabela equivalente."""
    lista = list(anos)
    maximo = max(anos[a]["total"] for a in lista)
    cols = []
    for i, a in enumerate(lista):
        v = anos[a]
        dica = f"<strong>{a}: {energia(v['total'] * 1000)}</strong><br>" + "<br>".join(
            f"{esc(n)}: {energia(v[k] * 1000)}" for k, n in CLASSES)
        rot = f'<span class="topo-valor{" primeiro" if i == 0 else ""}">{energia(v["total"] * 1000)}</span>' if i in (0, len(lista) - 1) else ""
        pilha = "".join(f'<span class="c-{k}" style="flex-grow:{v[k]:.0f}"></span>' for k, _ in reversed(CLASSES))
        ano = f"<small>{a}</small>" if (lista[-1] - a) % 3 == 0 else "<small></small>"
        cols.append(f'<div class="col" tabindex="0" data-dica="{esc(dica)}">{rot}'
                    f'<span class="pilha" style="height:{88 * v["total"] / maximo:.1f}%">{pilha}</span>{ano}</div>')
    tabela = "".join(f"<tr><td>{a}</td><td class='n'>{energia(anos[a]['total'] * 1000)}</td>"
                     + "".join(f"<td class='n'>{energia(anos[a][k] * 1000)}</td>" for k, _ in CLASSES) + "</tr>"
                     for a in reversed(lista))
    return (f'{legenda()}<div class="colunas">{"".join(cols)}</div>'
            '<details class="tabela-dados"><summary>Ver os números</summary><div class="tabela-rolagem"><table class="tabela">'
            '<thead><tr><th>Ano</th><th class="n">Total</th>' + "".join(f'<th class="n">{esc(n)}</th>' for _, n in CLASSES)
            + f"</tr></thead><tbody>{tabela}</tbody></table></div></details>")


def grafico_casa_meses(serie: list) -> str:
    maximo = max(v for *_, v in serie)
    minimo = min(v for *_, v in serie)
    return '<div class="colunas baixas">' + "".join(
        f'<div class="col" tabindex="0" data-dica="{esc(f"{mes_ano(a, m).capitalize()}: <strong>{num(v, 0)} kWh por casa</strong>")}">'
        + (f'<span class="topo-valor">{num(v, 0)}</span>' if v in (maximo, minimo) else "")
        + f'<span class="pilha" style="height:{82 * v / maximo:.1f}%"><span class="c-casas" style="flex-grow:1"></span></span>'
        f'<small>{MESES_CURTOS[m - 1]}</small></div>' for a, m, v in serie) + "</div>"


def grafico_dispersao(pontos: list[tuple[str, float, float, str]], eixo_x: str, eixo_y: str) -> str:
    """Um ponto por estado: (UF, x, y, dica)."""
    def passo(maximo):
        return next(p for p in (5, 10, 20, 50, 100, 200) if maximo / p <= 6)
    mx, my = max(p[1] for p in pontos), max(p[2] for p in pontos)
    px, py = passo(mx), passo(my)
    tx, ty = (int(mx // px) + 1) * px, (int(my // py) + 1) * py
    grade = "".join(f'<span class="linha-h" style="bottom:{100 * v / ty:.1f}%"><small>{v}</small></span>' for v in range(0, ty + 1, py))
    grade += "".join(f'<span class="marca-x" style="left:{100 * v / tx:.1f}%"><small>{v}</small></span>' for v in range(0, tx + 1, px))
    dots = "".join(f'<a class="ponto-uf" href="/estado/{uf.lower()}/" data-dica="{esc(dica)}" aria-label="{esc(NOMES_UF[uf])}" '
                   f'style="left:{100 * x / tx:.1f}%;bottom:{100 * y / ty:.1f}%">{uf}</a>' for uf, x, y, dica in pontos)
    return (f'<p class="eixo">{esc(eixo_y)}</p><div class="dispersao">{grade}{dots}</div><p class="eixo eixo-x">{esc(eixo_x)}</p>')


# --------------------------------------------------------------------- estado

def bloco_estado(uf: str, d: dict) -> str:
    g = d.get("consumo")
    if not g:
        return ""
    e, br, nome = g["estados"][uf], g["estados"]["BR"], NOMES_UF[uf]
    anos = e["anos"]
    a0, a1 = min(anos), max(anos)
    var = ""
    if e["variacao"] is not None:
        var = f'{num(abs(e["variacao"]), 1)}% {"a mais" if e["variacao"] >= 0 else "a menos"} que nos 12 meses anteriores.'
    return f"""<section class="secao" id="consumo"><h2>Quanta energia {esc(nome)} consome</h2>
<div class="grade">
<div class="cartao numero-cartao"><p class="rotulo">Nos 12 meses até {mes_ano(*g['fim'])}</p><p class="grande">{energia(e['mwh'] * 1000).replace(' ', '<small> ', 1)}</small></p>
<p>{var} É {num(100 * e['mwh'] / br['mwh'], 1)}% do consumo do Brasil.</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Cada casa usa em média</p><p class="grande">{num(e['casa'], 0)}<small> kWh por mês</small></p>
<p>{compara(e['casa'], br['casa'], 'média do Brasil', True)} ({num(br['casa'], 0)} kWh).</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Casas com painel solar</p><p class="grande">{num(e['solar']['pct'], 1)}<small>%</small></p>
<p>São {num(e['solar']['casas'], 0)} casas. Média do Brasil: {num(br['solar']['pct'], 1)}%.</p></div>
</div>
<h3>Consumo por ano, de {a0} a {a1}</h3>{grafico_classes(anos)}
<p class="nota">Fonte: <a href="{PAGINAS['epe']}" rel="noopener">EPE</a>, consumo na rede. <a href="/consumo/">Compare com os outros estados</a>.</p></section>"""


# ------------------------------------------------------------ página nacional

def correlacao(xs: list[float], ys: list[float]) -> float:
    import statistics
    return statistics.correlation(xs, ys)


def tabela_estados(d: dict) -> str:
    g, ref = d["consumo"], d["ref"]
    linhas = ""
    for uf, e in sorted(((u, x) for u, x in g["estados"].items() if u != "BR"), key=lambda kv: -kv[1]["mwh"]):
        dec = d["ufs"].get(uf, {}).get(ref, {}).get("dec")
        conta = e["casa"] * e["tarifa"] if e["tarifa"] else None
        cel = [(e["mwh"], energia(e["mwh"] * 1000)), (e["por_pessoa"], num(e["por_pessoa"], 0)), (e["casa"], num(e["casa"], 0)),
               (conta, reais(conta, 0)), (dec, horas(dec)), (e["solar"]["pct"], num(e["solar"]["pct"], 1) + "%")]
        linhas += (f"<tr><td data-v='{esc(NOMES_UF[uf])}'><a href='/estado/{uf.lower()}/'>{esc(NOMES_UF[uf])}</a></td>"
                   + "".join(f"<td class='n' data-v='{v or 0:.4f}'>{t}</td>" for v, t in cel) + "</tr>")
    cab = ["Estado", "Consumo em 12 meses", "Por morador (kWh/ano)", "Por casa (kWh/mês)", "Conta média da casa",
           f"Horas sem luz em {ref}", "Casas com painel solar"]
    return ('<div class="tabela-rolagem"><table class="tabela ordenavel"><thead><tr>'
            + "".join(f'<th{" class=n" if i else ""}{" aria-sort=descending" if i == 1 else ""}><button type="button">{esc(c)}</button></th>' for i, c in enumerate(cab))
            + f"</tr></thead><tbody>{linhas}</tbody></table></div>")


def lista_cidades(ms: list[dict], texto) -> str:
    return '<ol class="lista-cidades">' + "".join(
        f"<li><a href='/cidade/{m['slug']}/'>{esc(m['nome'])} <small>{m['uf']}</small></a><span>{texto(m)}</span></li>" for m in ms) + "</ol>"


def corpo_consumo(d: dict) -> str:
    g, ref = d["consumo"], d["ref"]
    est, br = g["estados"], g["estados"]["BR"]
    anos = br["anos"]
    a0, a1 = min(anos), max(anos)
    cresce = {k: 100 * (anos[a1][k] / anos[a0][k] - 1) for k, _ in CLASSES}
    serie = br["casa_meses"]
    alto, baixo = max(serie, key=lambda x: x[2]), min(serie, key=lambda x: x[2])

    pontos = []
    for uf, e in est.items():
        dec = d["ufs"].get(uf, {}).get(ref, {}).get("dec")
        if uf != "BR" and e["tarifa"] and dec:
            conta = e["casa"] * e["tarifa"]
            pontos.append((uf, conta, dec, f"<strong>{esc(NOMES_UF[uf])}</strong><br>Conta média: {reais(conta, 0)}<br>Sem luz: {horas(dec)}"))
    r = correlacao([p[1] for p in pontos], [p[2] for p in pontos]) if len(pontos) > 2 else 0
    if r >= 0.4:
        leitura = "Nos estados onde a conta média é mais alta, a luz também costuma faltar por mais tempo."
    elif r <= -0.4:
        leitura = "Nos estados onde a conta média é mais alta, a luz costuma faltar por menos tempo."
    else:
        leitura = "Pagar uma conta mais alta não quer dizer ter menos quedas: os dois números quase não andam juntos."
    extremo = max(pontos, key=lambda p: p[2])

    grandes = [m for m in d["municipios"].values() if (m["consumo"]["pop"] or 0) >= POP_MINIMA]
    solar = sorted((m for m in grandes if m["consumo"]["solar_pct"]), key=lambda m: -m["consumo"]["solar_pct"])[:10]
    pj = sorted((m for m in grandes if m["consumo"]["pj_por_pessoa"]), key=lambda m: -m["consumo"]["pj_por_pessoa"])[:10]
    perdas = sorted((m for m in grandes if m["consumo"]["nao_entregue"]), key=lambda m: -m["consumo"]["nao_entregue"])[:10]

    return f"""<div class="conteudo">
<nav class="trilha"><a href="/">Brasil</a> › Consumo</nav>
<h1>Quanta energia o Brasil consome</h1>
<div class="grade">
<div class="cartao numero-cartao"><p class="rotulo">Nos 12 meses até {mes_ano(*g['fim'])}</p>
<p class="grande">{energia(br['mwh'] * 1000).replace(' ', '<small> ', 1)}</small></p>
<p>{num(abs(br['variacao']), 1)}% {'a mais' if br['variacao'] >= 0 else 'a menos'} que nos 12 meses anteriores. São {num(br['por_pessoa'], 0)} kWh por morador em um ano.</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Cada casa usa em média</p>
<p class="grande">{num(br['casa'], 0)}<small> kWh por mês</small></p>
<p>Com a tarifa média do país, dá {reais(br['casa'] * br['tarifa'], 0)} por mês, antes de impostos.</p></div>
<div class="cartao numero-cartao"><p class="rotulo">Casas com painel solar</p>
<p class="grande">{num(br['solar']['pct'], 1)}<small>%</small></p>
<p>São {num(br['solar']['casas'] / 1e6, 1)} milhões de casas. Com empresas e agro, o país tem {num(br['solar']['kw'] / 1e6, 0)} GW solares ligados à rede de distribuição.</p></div>
</div>
<section class="secao"><h2>As casas puxam o crescimento</h2>
<p>De {a0} a {a1}, o consumo das casas cresceu {num(cresce['casas'], 0)}% e o do comércio, {num(cresce['comercio'], 0)}%. Na indústria, a alta foi de {num(cresce['industria'], 0)}%.</p>
{grafico_classes(anos)}</section>
<section class="secao"><h2>O gasto das casas muda com a estação</h2>
<p>Em {mes_ano(alto[0], alto[1])}, cada casa usou em média {num(alto[2], 0)} kWh, {num(100 * (alto[2] / baixo[2] - 1), 0)}% a mais que em {mes_ano(baixo[0], baixo[1])}.</p>
{grafico_casa_meses(serie)}<p class="nota">Consumo médio por casa em cada mês, em kWh.</p></section>
<section class="secao"><h2>Quem paga mais tem mais luz?</h2>
<p>{leitura} O caso extremo é {esc(NOMES_UF[extremo[0]])}: conta média de {reais(extremo[1], 0)} e {horas(extremo[2])} sem luz em {ref}.</p>
{grafico_dispersao(pontos, 'Conta média da casa por mês, em R$, antes de impostos →', '↑ Horas sem luz por cliente em ' + str(ref))}
<p class="nota">Cada ponto é um estado. Os dois números andarem juntos não quer dizer que um causa o outro.</p></section>
<section class="secao" id="estados"><h2>Compare os estados</h2>
<p>Clique no título de uma coluna para ordenar.</p>{tabela_estados(d)}
<p class="nota">Conta média: consumo médio por casa no estado vezes a tarifa residencial em vigor, sem impostos, iluminação pública e bandeira.</p></section>
<section class="secao"><h2>As cidades que se destacam</h2>
<div class="grade">
<div class="cartao"><h3>Mais casas com painel solar</h3>{lista_cidades(solar, lambda m: num(m['consumo']['solar_pct'], 0) + '%')}</div>
<div class="cartao"><h3>Mais consumo de empresas por morador</h3>{lista_cidades(pj, lambda m: num(m['consumo']['pj_por_pessoa'] / 1000, 1) + ' MWh')}</div>
<div class="cartao"><h3>Mais energia perdida com as quedas</h3>{lista_cidades(perdas, lambda m: energia(m['consumo']['nao_entregue']))}</div>
</div>
<p class="nota">Cidades com pelo menos {num(POP_MINIMA, 0)} moradores. Consumo de empresas e quedas de {g['ano_pj']}. A energia perdida com as quedas é uma estimativa. {num(g['pj_incompletas'], 0)} cidades, entre elas o Rio de Janeiro, ficam fora das duas listas de empresas e quedas porque a distribuidora não declarou todas as empresas.
<a href="/?mapa=solar#mapa">Veja a energia solar no mapa</a> ou <a href="/?mapa=empresas#mapa">o consumo das empresas</a>.</p></section>
<p class="nota fonte">Fontes: <a href="{PAGINAS['epe']}" rel="noopener">EPE</a>, ANEEL (<a href="{PAGINAS['samp']}" rel="noopener">mercado das distribuidoras</a>,
<a href="{PAGINAS['bdgd']}" rel="noopener">BDGD</a>, <a href="{PAGINAS['geracao']}" rel="noopener">geração distribuída</a>) e IBGE. <a href="/sobre/#consumo">Como calculamos</a>.</p>
</div>"""


def bloco_inicio(d: dict) -> str:
    g = d.get("consumo")
    if not g:
        return ""
    br = g["estados"]["BR"]
    return f"""<section class="secao" id="consumo"><h2>Quanta energia o Brasil consome</h2>
<div class="grade">
<div class="cartao numero-cartao"><p class="rotulo">Nos 12 meses até {mes_ano(*g['fim'])}</p><p class="grande">{energia(br['mwh'] * 1000).replace(' ', '<small> ', 1)}</small></p></div>
<div class="cartao numero-cartao"><p class="rotulo">Cada casa usa em média</p><p class="grande">{num(br['casa'], 0)}<small> kWh por mês</small></p></div>
<div class="cartao numero-cartao"><p class="rotulo">Casas com painel solar</p><p class="grande">{num(br['solar']['pct'], 1)}<small>%</small></p></div>
</div><p><a href="/consumo/">Veja quem consome mais, compare os estados e cruze com as quedas →</a></p></section>"""


def sobre_consumo(d: dict) -> str:
    g = d.get("consumo")
    if not g:
        return ""
    bt = g["bdgd"].get("BT", {})
    return f"""<h2 id="consumo">Consumo de energia</h2>
<ul>
<li><strong>Brasil e estados</strong>: <a href="{PAGINAS['epe']}" rel="noopener">consumo mensal na rede, da EPE</a>, até {mes_ano(*g['fim'])}. Não inclui a energia que uma empresa ou casa gera e usa sem passar pela rede.</li>
<li><strong>Média por casa em cada cidade</strong>: é a média da distribuidora que atende a cidade, da base de <a href="{PAGINAS['samp']}" rel="noopener">mercado das distribuidoras da ANEEL (SAMP)</a>. Todas as cidades da mesma distribuidora têm o mesmo número. Tiramos as casas com painel solar, porque elas aparecem com o consumo já descontado.</li>
<li><strong>Empresas e setor público por cidade</strong>: soma do consumo de cada ligação com CNPJ na <a href="{PAGINAS['bdgd']}" rel="noopener">BDGD da ANEEL</a>, com o ano de {g['ano_pj']}. A ANEEL só abre os dados de pessoas jurídicas. Tiramos {num(bt.get('descartadas', 0), 0)} ligações de baixa tensão com mais de 2 GWh no ano, valor impossível para esse tipo de ligação. Também saem os pontos em que uma distribuidora entrega energia a outra, que seriam contados duas vezes. A iluminação das ruas não entra, porque quase nenhuma distribuidora declara. Em {num(g['pj_incompletas'], 0)} cidades, a maioria no Rio de Janeiro, a distribuidora declarou só parte das empresas: a página da cidade avisa, e ela fica fora das comparações. Comparamos o resultado com o consumo medido em 521 cidades paulistas em 2024: na soma, a base ficou 6% abaixo. Ela é de outro ano e não traz as indústrias ligadas direto à transmissão. Em cada cidade, a diferença típica foi de 11%.</li>
<li><strong>Consumo das casas da cidade</strong> (usado só no total da cidade e na energia perdida com as quedas): estimativa. Multiplicamos os domicílios ocupados do <a href="{PAGINAS['domicilios']}" rel="noopener">Censo {g['ano_dom']}</a> pelo número de ligações por domicílio no estado e pela média por casa da distribuidora. Comparamos o método com o consumo medido em 521 cidades paulistas em 2024: na soma, a diferença foi de 2%. Em cada cidade, a diferença típica foi de 18%, e é maior em cidades pequenas e de veraneio.</li>
<li><strong>Energia perdida com as quedas</strong>: consumo médio por hora da cidade vezes as horas sem luz do ano, com os temporais. Deixamos de fora as empresas ligadas em alta tensão, que não dependem da rede dos bairros. Para o resto, supomos que as quedas atingem casas e empresas por igual.</li>
<li><strong>Casas com painel solar</strong>: sistemas residenciais instalados na própria casa, da <a href="{PAGINAS['geracao']}" rel="noopener">base de geração distribuída da ANEEL</a>, divididos pelo número estimado de ligações residenciais. Parte dos cadastros está na cidade errada (Ladainha, em Minas Gerais, tem milhares de sistemas com CEP de Uberlândia). Corrigimos pelo CEP.</li>
<li><strong>Por morador e por PIB</strong>: <a href="{PAGINAS['populacao']}" rel="noopener">população estimada de {g['ano_pop']}</a> e <a href="{PAGINAS['pib']}" rel="noopener">PIB de {g['ano_pib']}</a>, do IBGE. São os anos mais recentes de cada base.</li>
</ul>"""
