(() => {
  const ONS = "https://tr.ons.org.br/Content/";
  const CORES = { agua: "#257de0", termica: "#a83279", vento: "#00b894", sol: "#f2a600" };
  const GRUPOS = { agua: "Água", termica: "Térmicas e nuclear", vento: "Vento", sol: "Sol" };
  const FONTES = ["Água", "Vento", "Sol", "Gás natural", "Nuclear", "Carvão e óleo", "Biomassa e outras térmicas"];
  const REGIOES = { sudesteECentroOeste: "Sudeste e Centro-Oeste", nordeste: "Nordeste", sul: "Sul", norte: "Norte" };
  const $ = (id) => document.getElementById(id);
  const num = (v, c = 1) => v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
  const gw = (mw) => `${num(mw / 1000)} GW`;
  const esc = (t) => String(t).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  const buscar = async (url) => {
    const r = await fetch(url, { signal: AbortSignal.timeout(15000), cache: "no-store" });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  };
  // Uma leitura que não veio vale zero.
  const val = (v) => (Number.isFinite(v) ? v : 0);

  // ------------------------------------------------------------------- agora
  let temAgora = false;
  function mostrarAgora(b) {
    const quando = new Date(b.Data);
    const regioes = Object.keys(REGIOES).map((k) => ({ nome: REGIOES[k], ...b[k] }));
    const soma = (f) => regioes.reduce((t, r) => t + f(r), 0);
    const uso = soma((r) => val(r.cargaVerificada));
    const fontes = [
      ["Água (hidrelétricas)", soma(({ geracao: g }) => val(g.hidraulica) + val(g.itaipu50HzBrasil) + val(g.itaipu60Hz))],
      ["Vento", soma(({ geracao: g }) => val(g.eolica))],
      ["Sol (usinas e telhados)", soma(({ geracao: g }) => val(g.solar) + val(g.mmgd))],
      ["Térmicas", soma(({ geracao: g }) => val(g.termica))],
      ["Nuclear", soma(({ geracao: g }) => val(g.nuclear))],
    ].sort((x, y) => y[1] - x[1]);
    const total = fontes.reduce((t, f) => t + f[1], 0);
    if (!(uso > 0 && total > 0) || Number.isNaN(quando.getTime())) throw new Error("resposta incompleta");

    const hora = quando.toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });
    $("agora-hora").textContent = `${hora} (Brasília)`;
    $("agora-carga").innerHTML = `${num(uso / 1000)}<small> GW</small>`;
    $("agora-fontes").innerHTML = `<ul class="causas partes">${fontes.map(([n, v]) => {
      const p = (100 * v) / total;
      return `<li><span class="causa-nome">${n}<small class="sub">${gw(v)}</small></span><span class="barra azul"><span style="width:${Math.max(p, 0).toFixed(1)}%"></span></span><span class="causa-pct">${p >= 1 || p < 0.05 ? num(p, 0) : "&lt;1"}%</span></li>`;
    }).join("")}</ul>`;
    $("agora-regioes").innerHTML = `<table class="tabela regioes"><thead><tr><th>Região</th><th class="n">Gera</th><th class="n">Usa</th><th class="n">Agora</th></tr></thead><tbody>${regioes.map((r) => {
      const saldo = val(r.exportacao) - val(r.importacao);
      const texto = Math.abs(saldo) < 50 ? "equilibrada" : `${saldo > 0 ? "manda" : "recebe"} ${gw(Math.abs(saldo))}`;
      return `<tr><td>${r.nome}</td><td class="n">${gw(val(r.geracao.total))}</td><td class="n">${gw(val(r.cargaVerificada))}</td><td class="n">${texto}</td></tr>`;
    }).join("")}</tbody></table>`;
    temAgora = true;
  }
  async function atualizar() {
    if (document.hidden) return;
    try {
      mostrarAgora(await buscar(`${ONS}GetBalancoEnergetico/null`));
      $("agora").classList.remove("parado");
    } catch {
      // Com um número já na tela, a hora dele continua valendo.
      if (!temAgora) {
        $("agora").classList.add("parado");
        $("agora-hora").textContent = "O ONS não respondeu. Tentamos de novo a cada minuto.";
      }
    }
  }
  atualizar();
  setInterval(atualizar, 60000);
  document.addEventListener("visibilitychange", atualizar);

  // -------------------------------------------------------------------- hoje
  const PASSO = 10; // minutos
  const ORDEM = ["termica", "agua", "vento", "sol"]; // de baixo para cima
  function juntar(series) {
    const pontos = new Map();
    let dia = "";
    for (const [chave, lista] of Object.entries(series)) {
      for (const x of lista) {
        const m = /^(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)/.exec(x.instante);
        const v = x.geracao ?? x.carga;
        if (!m || !Number.isFinite(v)) continue;
        if (m[1] > dia) dia = m[1];
        const min = Math.floor((m[2] * 60 + +m[3]) / PASSO) * PASSO;
        const k = `${m[1]} ${min}`;
        if (!pontos.has(k)) pontos.set(k, { dia: m[1], min, s: {} });
        const s = pontos.get(k).s;
        (s[chave] ??= []).push(v);
      }
    }
    const media = (l) => l.reduce((a, b) => a + b, 0) / l.length;
    const chaves = Object.keys(series);
    return {
      dia,
      pontos: [...pontos.values()]
        .filter((p) => p.dia === dia && chaves.every((c) => p.s[c]))
        .sort((a, b) => a.min - b.min)
        .map(({ min, s }) => {
          const v = Object.fromEntries(chaves.map((c) => [c, Math.max(0, media(s[c]))]));
          const usinas = v.hidro + v.termo + v.nuclear + v.eolica + v.solar;
          // O ONS não publica a série dos telhados: é o que falta para fechar com o uso.
          const telhados = v.solar > 100 ? Math.max(0, v.carga - usinas) : 0;
          return { min, agua: v.hidro, termica: v.termo + v.nuclear, vento: v.eolica, sol: v.solar + telhados, solar: v.solar, telhados, carga: v.carga };
        }),
    };
  }
  const horaDe = (min) => `${Math.floor(min / 60)} h${min % 60 ? ` ${String(min % 60).padStart(2, "0")}` : ""}`;

  let desenharHoje = () => {};
  let esconderDica = () => {};
  document.addEventListener("pointerdown", (ev) => ev.target.closest?.("#hoje svg") || esconderDica());
  function montarHoje({ dia, pontos }) {
    const caixa = $("hoje");
    const [, mes, d] = dia.split("-");
    $("hoje-titulo").textContent = `A geração de hoje, ${+d}/${+mes}`;
    desenharHoje = () => {
      const L = caixa.clientWidth;
      const A = L < 600 ? 260 : 320;
      const m = { e: 56, d: 8, c: 12, b: 26 };
      const x = d3.scaleLinear([0, 1440], [m.e, L - m.d]);
      const pilhas = d3.stack().keys(ORDEM)(pontos);
      const y = d3.scaleLinear([0, d3.max(pilhas.at(-1), (p) => p[1])], [A - m.b, m.c]).nice(4);
      const area = d3.area().x((p) => x(p.data.min)).y0((p) => y(p[0])).y1((p) => y(p[1]));
      const svg = d3.create("svg").attr("viewBox", `0 0 ${L} ${A}`).attr("width", L).attr("height", A).attr("role", "img")
        .attr("aria-label", "Energia gerada hoje no Brasil, por fonte. Os números estão na tabela abaixo.");
      const eixoY = svg.append("g").attr("class", "eixo-hoje").selectAll("g").data(y.ticks(4)).join("g").attr("transform", (v) => `translate(0,${y(v)})`);
      eixoY.append("line").attr("x1", m.e).attr("x2", L - m.d);
      eixoY.append("text").attr("x", m.e - 6).attr("dy", ".32em").attr("text-anchor", "end").text((v) => (v ? `${num(v / 1000, 0)} GW` : "0"));
      svg.append("g").attr("class", "eixo-hoje").selectAll("text").data([0, 6, 12, 18, 24]).join("text")
        .attr("x", (h) => x(h * 60)).attr("y", A - 6).attr("text-anchor", (h) => (h === 24 ? "end" : h ? "middle" : "start")).text((h) => `${h} h`);
      svg.append("g").selectAll("path").data(pilhas).join("path").attr("fill", (p) => CORES[p.key]).attr("d", area).attr("class", "area");
      const mira = svg.append("line").attr("class", "mira").attr("y1", m.c).attr("y2", A - m.b).attr("visibility", "hidden");
      const dica = document.createElement("div");
      dica.className = "dica";
      dica.hidden = true;
      const mover = (ev) => {
        const r = svg.node().getBoundingClientRect();
        const alvo = x.invert(ev.clientX - r.left);
        const p = pontos[d3.minIndex(pontos, (q) => Math.abs(q.min - alvo))];
        mira.attr("x1", x(p.min)).attr("x2", x(p.min)).attr("visibility", "visible");
        const partes = ORDEM.slice().reverse().map((k) => `<span class="ponto g-${k}"></span> ${GRUPOS[k]}: ${gw(p[k])}`);
        if (p.telhados > 0) partes.splice(1, 0, `<small>usinas ${gw(p.solar)}, telhados ${gw(p.telhados)}</small>`);
        dica.innerHTML = `<strong>${horaDe(p.min)}</strong><br>O país usou ${gw(p.carga)}<br>${partes.join("<br>")}`;
        dica.hidden = false;
        const px = x(p.min);
        dica.style.left = `${px + 14 + dica.offsetWidth > L ? Math.max(0, px - dica.offsetWidth - 14) : px + 14}px`;
        dica.style.top = "8px";
      };
      const sair = () => {
        dica.hidden = true;
        mira.attr("visibility", "hidden");
      };
      svg.on("pointermove", mover).on("pointerdown", mover).on("pointerleave", (ev) => ev.pointerType === "mouse" && sair());
      esconderDica = sair; // no toque, a dica fica até tocar fora
      const aberta = caixa.querySelector("details")?.open;
      const tabela = document.createElement("details");
      tabela.className = "tabela-dados";
      tabela.open = !!aberta;
      tabela.innerHTML = `<summary>Ver os números (GW)</summary><div class="tabela-rolagem"><table class="tabela"><thead><tr><th>Hora</th>${Object.values(GRUPOS).map((n) => `<th class="n">${n}</th>`).join("")}<th class="n">O país usou</th></tr></thead><tbody>${pontos
        .filter((p) => p.min % 60 === 0)
        .map((p) => `<tr><td>${horaDe(p.min)}</td>${[...Object.keys(GRUPOS), "carga"].map((k) => `<td class="n">${num(p[k] / 1000)}</td>`).join("")}</tr>`)
        .join("")}</tbody></table></div>`;
      const nota = document.createElement("p");
      nota.className = "nota";
      nota.textContent = "O sol inclui os painéis nos telhados. O ONS não publica essa parte minuto a minuto, então ela é uma estimativa: a diferença entre o que o país usou e o que as usinas geraram.";
      caixa.replaceChildren(svg.node(), dica, nota, tabela);
    };
    desenharHoje();
  }
  async function carregarHoje() {
    const nomes = { hidro: "Geracao_SIN_Hidraulica", termo: "Geracao_SIN_Termica", nuclear: "Geracao_SIN_Nuclear", solar: "Geracao_SIN_Solar", eolica: "Geracao_SIN_Eolica", carga: "Carga_SIN" };
    try {
      const listas = await Promise.all(Object.values(nomes).map((n) => buscar(`${ONS}Get/${n}_json`)));
      const hoje = juntar(Object.fromEntries(Object.keys(nomes).map((k, i) => [k, listas[i]])));
      if (hoje.pontos.length < 2) throw new Error("dia sem dados");
      montarHoje(hoje);
    } catch {
      $("hoje").innerHTML = '<p class="nota">O ONS não respondeu com a curva de hoje. Recarregue a página para tentar de novo.</p>';
    }
  }
  const aoAparecer = (el, fn) => {
    const o = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      o.disconnect();
      fn();
    }, { rootMargin: "300px" });
    o.observe(el);
  };
  aoAparecer($("hoje"), carregarHoje);
  let larguraAntes = window.innerWidth;
  window.addEventListener("resize", () => {
    if (window.innerWidth === larguraAntes) return;
    larguraAntes = window.innerWidth;
    desenharHoje();
  });

  // -------------------------------------------------------------------- mapa
  async function montarMapa() {
    const caixa = document.querySelector("#mapa-usinas .mapa-caixa");
    const dica = $("usinas-dica");
    let usinas, topo;
    try {
      [usinas, topo] = await Promise.all(["/data/usinas.json", "/data/ufs.topo.json"].map((u) => fetch(u).then((r) => (r.ok ? r.json() : Promise.reject(r.status)))));
    } catch {
      caixa.innerHTML = '<p class="nota" style="padding:16px">Não deu para carregar o mapa. Recarregue a página.</p>';
      return;
    }
    const T = 1000;
    const svg = d3.select("#usinas-svg").attr("viewBox", `0 0 ${T} ${T}`);
    const geo = topojson.feature(topo, Object.values(topo.objects)[0]);
    const proj = d3.geoMercator().fitExtent([[10, 10], [T - 10, T - 10]], geo);
    const g = svg.append("g");
    g.append("g").selectAll("path").data(geo.features).join("path").attr("class", "uf").attr("d", d3.geoPath(proj));
    const chaves = Object.keys(GRUPOS);
    const pontos = usinas.map(([nome, uf, grupo, fonte, mw, lat, lon, slug]) => {
      const [x, y] = proj([lon, lat]);
      return { nome, uf, grupo, fonte, mw, slug, x, y, r: Math.max(2.6, Math.sqrt(mw) * 0.28) };
    });
    const circulos = g.append("g").selectAll("circle").data(pontos).join("circle")
      .attr("cx", (p) => p.x).attr("cy", (p) => p.y).attr("r", (p) => p.r).attr("fill", (p) => CORES[chaves[p.grupo]]);
    let filtro = "";
    let k = 1;
    let presa = null;
    const visivel = (p) => filtro === "" || p.grupo === +filtro;
    // Em telas pequenas o mapa encolhe, mas os círculos não podem sumir.
    const escala = () => Math.max(1, (0.72 * T) / Math.max(1, Math.min(caixa.clientWidth, svg.node().clientHeight)));
    let fator = escala();
    const raio = (p) => (p.r * fator) / Math.pow(k, 0.65);
    circulos.attr("r", raio);
    window.addEventListener("resize", () => {
      fator = escala();
      circulos.attr("r", raio);
    });

    const achar = (ev) => {
      const [x, y] = d3.pointer(ev, g.node());
      const folga = 9 / k;
      let melhor = null;
      let menor = Infinity;
      for (const p of pontos) {
        if (!visivel(p)) continue;
        const dist = Math.hypot(p.x - x, p.y - y);
        if (dist > raio(p) + folga) continue;
        // Entre círculos sobrepostos, vale o de centro mais perto.
        if (dist < menor) [melhor, menor] = [p, dist];
      }
      return melhor;
    };
    const mostrar = (p, ev, fixa) => {
      circulos.classed("ativa", (q) => q === p);
      dica.hidden = !p;
      if (!p) return;
      const pot = p.mw >= 1000 ? gw(p.mw) : `${num(p.mw, p.mw >= 10 ? 0 : 1)} MW`;
      dica.innerHTML = `${esc(p.nome)} (${esc(p.uf)})<br><strong>${pot}</strong> · ${FONTES[p.fonte]}` + (fixa && p.slug ? `<br><a href="/cidade/${encodeURIComponent(p.slug)}/#geracao">Ver a cidade →</a>` : "");
      dica.classList.toggle("fixa", fixa);
      const r = caixa.getBoundingClientRect();
      const x = ev.clientX - r.left;
      const y = ev.clientY - r.top;
      dica.style.left = `${Math.max(4, x + 14 + dica.offsetWidth > r.width ? x - dica.offsetWidth - 14 : x + 14)}px`;
      dica.style.top = `${Math.max(4, y + 14 + dica.offsetHeight > r.height ? y - dica.offsetHeight - 14 : y + 14)}px`;
    };
    svg.on("mousemove", (ev) => presa || mostrar(achar(ev), ev, false))
      .on("mouseleave", () => presa || mostrar(null))
      .on("click", (ev) => {
        presa = achar(ev);
        mostrar(presa, ev, true);
      });
    svg.call(d3.zoom().scaleExtent([1, 40]).translateExtent([[0, 0], [T, T]]).on("zoom", (ev) => {
      const mudou = ev.transform.k !== k;
      k = ev.transform.k;
      g.attr("transform", ev.transform);
      if (mudou) circulos.attr("r", raio);
      presa = null;
      mostrar(null);
    }));
    for (const el of document.querySelectorAll('[name="fonte"]')) {
      const aplicar = () => {
        if (!el.checked) return;
        filtro = el.value;
        presa = null;
        mostrar(null);
        circulos.attr("display", (p) => (visivel(p) ? null : "none"));
      };
      el.addEventListener("change", aplicar);
      aplicar();
    }
  }
  aoAparecer($("mapa-usinas"), montarMapa);
})();
