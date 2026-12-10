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
    tarifa: { idx: null, fmt: (v) => `R$ ${fmtNum(v, 3)}/kWh`, nome: "tarifa residencial" },
  };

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
        .selectAll("path")
        .data(geo.features)
        .join("path")
        .attr("d", caminho);

      const codigo = (f) => String(f.properties.codarea || f.id);
      const valor = (f) => {
        const m = porCod.get(codigo(f));
        if (!m) return null;
        const met = METRICAS[selMetrica.value];
        if (met.idx === null) return m[4];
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
        selAno.disabled = selMetrica.value === "tarifa";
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

      const zoom = d3
        .zoom()
        .scaleExtent([1, 40])
        .translateExtent([[0, 0], [largura, altura]])
        .on("zoom", (ev) => {
          g.attr("transform", ev.transform);
          formas.style("stroke-width", 0.15 / ev.transform.k);
        });
      svg.call(zoom);

      selMetrica.addEventListener("change", pintar);
      selAno.addEventListener("change", pintar);
      pintar();
    }
  );
})();
