(() => {
  const svg = d3.select("#mapa-svg");
  const dica = document.getElementById("dica");
  const legenda = document.getElementById("legenda");
  const selMetrica = document.getElementById("metrica");
  const selAno = document.getElementById("ano");
  const caixa = document.querySelector(".mapa-caixa");

  const CORES = ["#fff7bc", "#fee391", "#fec44f", "#fe9929", "#ec7014", "#cc4c02", "#993404", "#662506"];
  const SEM_DADO = "#d1d5db";
  const fmtNum = (v, c = 1) => v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
  const fmtHoras = (v) => {
    const t = Math.round(v * 60);
    const h = Math.floor(t / 60);
    const m = t % 60;
    return h ? `${h.toLocaleString("pt-BR")} h ${String(m).padStart(2, "0")} min` : `${m} min`;
  };
  const METRICAS = {
    dec: { idx: 0, fmt: fmtHoras, nome: "sem luz (conta oficial)" },
    dec_total: { idx: 2, fmt: fmtHoras, nome: "sem luz (com temporais)" },
    fec: { idx: 1, fmt: (v) => `${fmtNum(v)} quedas`, nome: "quedas por cliente" },
    tarifa: { idx: null, col: 4, fmt: (v) => `R$ ${fmtNum(v, 3)}/kWh`, nome: "tarifa residencial" },
    casa: { idx: null, col: 6, fmt: (v) => `${fmtNum(v, 0)} kWh por mês`, nome: "consumo por casa (média da distribuidora)" },
    empresas: { idx: null, col: 7, fmt: (v) => `${fmtNum(v, 0)} kWh por ano`, nome: "consumo de empresas por morador" },
    solar: { idx: null, col: 8, fmt: (v) => `${fmtNum(v)}%`, nome: "casas com painel solar" },
  };

  // Link direto para um tema do mapa: /?mapa=solar#mapa
  const pedida = new URLSearchParams(location.search).get("mapa");
  if (Object.hasOwn(METRICAS, pedida)) selMetrica.value = pedida;

  Promise.all([window.__carregarResumo(), fetch("/data/municipios.topo.json").then((r) => r.json())]).then(
    ([resumo, topo]) => {
      document.getElementById("carregando").remove();
      const porCod = new Map(resumo.municipios.map((m) => [String(m[0]), m]));
      const anos = resumo.anos.slice().reverse();
      for (const a of anos) {
        const o = document.createElement("option");
        o.value = a;
        o.textContent = a === resumo.atual && resumo.mesesAtual < 12 ? `${a} (até ${["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"][resumo.mesesAtual - 1]})` : a;
        if (a === resumo.ref) o.selected = true;
        selAno.appendChild(o);
      }

      const objeto = Object.values(topo.objects)[0];
      const geo = topojson.feature(topo, objeto);
      const largura = 1000;
      const altura = 1000;
      svg.attr("viewBox", `0 0 ${largura} ${altura}`);
      const projecao = d3.geoMercator().fitExtent([[10, 10], [largura - 10, altura - 10]], geo);
      const caminho = d3.geoPath(projecao);
      const g = svg.append("g");
      const formas = g
        .append("g")
        .selectAll("path")
        .data(geo.features)
        .join("path")
        .attr("class", "mun")
        .attr("d", caminho);
      // Divisas dos estados: os 2 primeiros dígitos do código IBGE são a UF.
      const uf = (f) => String(f.properties.codarea || f.id).slice(0, 2);
      g.append("path")
        .attr("class", "divisa-uf")
        .attr("d", caminho(topojson.mesh(topo, objeto, (a, b) => a !== b && uf(a) !== uf(b))));
      g.append("path")
        .attr("class", "divisa-uf")
        .attr("d", caminho(topojson.mesh(topo, objeto, (a, b) => a === b)));
      const camadaRotulos = g.append("g").attr("class", "rotulos");

      const codigo = (f) => String(f.properties.codarea || f.id);
      const valor = (f) => {
        const m = porCod.get(codigo(f));
        if (!m) return null;
        const met = METRICAS[selMetrica.value];
        if (met.idx === null) return m[met.col];
        const v = m[5][selAno.value];
        return v ? v[met.idx] : null;
      };

      function pintar() {
        const valores = geo.features.map(valor).filter((v) => v != null);
        const escala = d3.scaleQuantile().domain(valores).range(CORES);
        formas.attr("fill", (f) => {
          const v = valor(f);
          return v == null ? SEM_DADO : escala(v);
        });
        const met = METRICAS[selMetrica.value];
        const cortes = [d3.min(valores), ...escala.quantiles(), d3.max(valores)];
        legenda.innerHTML =
          `<div>${met.nome}</div><div class="faixas">${CORES.map((c) => `<span style="background:${c}"></span>`).join("")}</div>` +
          `<div class="valores"><span>${met.fmt(cortes[0])}</span><span>${met.fmt(cortes[cortes.length - 1])}</span></div>`;
        selAno.disabled = met.idx === null;
        window.__listar?.({ resumo, metrica: selMetrica.value, met, ano: selAno.value, anoTexto: selAno.selectedOptions[0].textContent, fmtHoras });
      }

      formas
        .on("mousemove", (ev, f) => {
          const m = porCod.get(codigo(f));
          const v = valor(f);
          const met = METRICAS[selMetrica.value];
          const nome = m ? `${m[1]} (${m[2]})` : "Cidade";
          dica.innerHTML = `${nome}<br><strong>${v == null ? "sem dados" : met.fmt(v)}</strong>`;
          const r = caixa.getBoundingClientRect();
          let x = ev.clientX - r.left + 14;
          let y = ev.clientY - r.top + 14;
          if (x > r.width - 240) x -= 260;
          dica.style.left = `${x}px`;
          dica.style.top = `${y}px`;
          dica.hidden = false;
        })
        .on("mouseleave", () => (dica.hidden = true))
        .on("click", (ev, f) => {
          const m = porCod.get(codigo(f));
          if (m) location.href = `/cidade/${m[3]}/`;
        });

      // Nomes das cidades: só aparecem quando cabem dentro do desenho da cidade.
      const rotulaveis = geo.features
        .map((f) => {
          const m = porCod.get(codigo(f));
          const [[x0, y0], [x1, y1]] = caminho.bounds(f);
          const [x, y] = caminho.centroid(f);
          return { cod: codigo(f), nome: m ? m[1] : null, x, y, w: x1 - x0, h: y1 - y0 };
        })
        .filter((d) => d.nome && Number.isFinite(d.x))
        .sort((a, b) => b.w * b.h - a.w * a.h);
      const FONTE = 13;
      let transformacao = d3.zoomIdentity;
      let agendado = false;

      function rotular() {
        agendado = false;
        const r = svg.node().getBoundingClientRect();
        const escala = Math.min(r.width / largura, r.height / altura) * transformacao.k;
        const visiveis = [];
        if (transformacao.k >= 2) {
          for (const d of rotulaveis) {
            const larguraTexto = d.nome.length * FONTE * 0.58 + 6;
            if (d.w * escala < larguraTexto || d.h * escala < FONTE + 4) continue;
            const sx = transformacao.applyX(d.x);
            const sy = transformacao.applyY(d.y);
            if (sx < 0 || sx > largura || sy < 0 || sy > altura) continue;
            visiveis.push(d);
            if (visiveis.length >= 350) break;
          }
        }
        camadaRotulos
          .selectAll("text")
          .data(visiveis, (d) => d.cod)
          .join("text")
          .attr("x", (d) => d.x)
          .attr("y", (d) => d.y)
          .attr("font-size", FONTE / escala)
          .attr("stroke-width", 3 / escala)
          .text((d) => d.nome);
      }

      const zoom = d3
        .zoom()
        .scaleExtent([1, 60])
        .translateExtent([[0, 0], [largura, altura]])
        .on("zoom", (ev) => {
          transformacao = ev.transform;
          g.attr("transform", ev.transform);
          if (!agendado) {
            agendado = true;
            requestAnimationFrame(rotular);
          }
        });
      svg.call(zoom);
      window.addEventListener("resize", () => requestAnimationFrame(rotular));

      selMetrica.addEventListener("change", pintar);
      selAno.addEventListener("change", pintar);
      pintar();
    }
  );
})();
