// Listas da página inicial: seguem o tema e o ano escolhidos no mapa, e cada uma pode ser invertida.
(() => {
  const QUANTAS = 15;
  // [com mais, com menos] de cada tema do mapa.
  const FRASES = {
    dec: ["mais tempo sem luz", "menos tempo sem luz"],
    dec_total: ["mais tempo sem luz", "menos tempo sem luz"],
    fec: ["mais quedas de energia", "menos quedas de energia"],
    tarifa: ["a tarifa mais cara", "a tarifa mais barata"],
    casa: ["mais consumo por casa", "menos consumo por casa"],
    empresas: ["mais consumo de empresas por morador", "menos consumo de empresas por morador"],
    solar: ["mais casas com painel solar", "menos casas com painel solar"],
  };
  // Nestes temas, o número é da distribuidora: todas as cidades dela empatam.
  const POR_DISTRIBUIDORA = new Set(["tarifa", "casa"]);
  const invertida = { cidades: false, capitais: false, estados: false };
  let estado = null;

  const caixa = (nome) => document.querySelector(`[data-lista="${nome}"]`);
  const ordenar = (itens, crescente) =>
    itens.filter((i) => i.v != null).sort((a, b) => (crescente ? a.v - b.v : b.v - a.v) || a.nome.localeCompare(b.nome, "pt-BR"));

  function titulo(nome, inicio, metrica, sufixo) {
    const c = caixa(nome);
    const [mais, menos] = FRASES[metrica];
    const temporais = metrica === "dec_total" ? ", contando temporais" : "";
    c.querySelector("h2").textContent = `${inicio} com ${invertida[nome] ? menos : mais}${sufixo}${temporais}`;
    const b = c.querySelector("[data-inverter]");
    b.textContent = metrica === "tarifa" ? `Ver a mais ${invertida[nome] ? "cara" : "barata"}` : `Ver com ${invertida[nome] ? "mais" : "menos"}`;
    b.hidden = false;
  }

  function item({ m, v }, fmt) {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = `/cidade/${m[3]}/`;
    a.append(`${m[1]} `);
    const uf = document.createElement("small");
    uf.textContent = m[2];
    a.append(uf);
    const s = document.createElement("span");
    s.textContent = fmt(v);
    li.append(a, s);
    return li;
  }

  function listar() {
    const { resumo, metrica, met, ano, anoTexto, fmtHoras } = estado;
    const anual = met.idx !== null;
    const sufixo = anual ? ` em ${anoTexto}` : "";
    const fora = new Set(anual ? resumo.poucosMeses?.[ano] : []);
    const valor = (m) => (anual ? m[5][ano]?.[met.idx] : m[met.col]) ?? null;
    const itens = resumo.municipios.filter((m) => !fora.has(m[0])).map((m) => ({ m, nome: m[1], v: valor(m) }));
    const capitais = new Set(caixa("capitais").dataset.codigos.split(",").map(Number));

    let cidades = itens;
    const nota = caixa("cidades").querySelector("[data-nota]");
    nota.hidden = true;
    if (POR_DISTRIBUIDORA.has(metrica)) {
      const porValor = new Map();
      for (const i of itens) if (!porValor.has(i.v) || capitais.has(i.m[0])) porValor.set(i.v, i);
      cidades = [...porValor.values()];
      nota.textContent = "Uma cidade de cada distribuidora, porque todas as que ela atende têm o mesmo número.";
      nota.hidden = false;
    } else if (anual && Number(ano) === resumo.atual && resumo.mesesAtual < 12) {
      nota.textContent = "Algumas distribuidoras ainda não enviaram os últimos meses.";
      nota.hidden = false;
    }
    cidades = ordenar(cidades, invertida.cidades).slice(0, QUANTAS);
    titulo("cidades", `As ${cidades.length} cidades`, metrica, sufixo);
    caixa("cidades").querySelector("ol").replaceChildren(...cidades.map((i) => item(i, met.fmt)));
    titulo("capitais", "As capitais", metrica, sufixo);
    caixa("capitais").querySelector("ol")
      .replaceChildren(...ordenar(itens.filter((i) => capitais.has(i.m[0])), invertida.capitais).map((i) => item(i, met.fmt)));

    if (!resumo.ufs) return; // cópia antiga do resumo no navegador: fica a tabela que veio na página
    // A tabela dos estados é sempre de quedas. Nos temas sem ano, fica no último ano completo.
    const tema = anual ? metrica : "dec";
    const anoUf = anual ? ano : String(resumo.ref);
    const col = tema === "dec_total" ? 2 : 0;
    const ordem = tema === "fec" ? 1 : col;
    const linhas = [...caixa("estados").querySelectorAll("tr[data-uf]")].map((tr) => {
      const n = resumo.ufs[tr.dataset.uf]?.[anoUf];
      return { tr, n, nome: tr.cells[0].textContent, v: n?.[ordem] ?? null };
    });
    const maximo = Math.max(0.01, ...linhas.map((l) => l.n?.[col] ?? 0));
    for (const { tr, n } of linhas) {
      tr.cells[1].textContent = n?.[col] == null ? "–" : fmtHoras(n[col]);
      tr.cells[2].querySelector(".barra > span").style.width = `${(100 * (n?.[col] ?? 0)) / maximo}%`;
      tr.cells[3].textContent = n?.[1] == null ? "–" : n[1].toLocaleString("pt-BR", { maximumFractionDigits: 1 });
    }
    titulo("estados", "Os estados", tema, ` em ${anual ? anoTexto : resumo.ref}`);
    caixa("estados").querySelector("tbody")
      .append(...ordenar(linhas, invertida.estados).map((l) => l.tr), ...linhas.filter((l) => l.v == null).map((l) => l.tr));
  }

  for (const nome of Object.keys(invertida)) {
    caixa(nome).querySelector("[data-inverter]").addEventListener("click", () => {
      invertida[nome] = !invertida[nome];
      listar();
    });
  }
  window.__listar = (novo) => {
    estado = novo;
    listar();
  };
})();
