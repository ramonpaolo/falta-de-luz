(() => {
  let cidades = null;
  let carregando = null;

  const normalizar = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

  function carregar() {
    if (cidades) return Promise.resolve(cidades);
    if (!carregando) {
      carregando = fetch("/data/resumo.json")
        .then((r) => r.json())
        .then((d) => {
          window.__resumo = d;
          cidades = d.municipios.map((m) => ({ nome: m[1], uf: m[2], slug: m[3], chave: normalizar(m[1]) }));
          return cidades;
        });
    }
    return carregando;
  }
  window.__carregarResumo = () => carregar().then(() => window.__resumo);

  function buscar(texto) {
    const q = normalizar(texto);
    if (q.length < 2) return [];
    const [nomeQ, ufQ] = q.split(/\s*[-,/]\s*|\s+(?=[a-z]{2}$)/);
    const comeca = [];
    const contem = [];
    for (const c of cidades) {
      if (ufQ && c.uf.toLowerCase() !== ufQ) continue;
      if (c.chave.startsWith(nomeQ)) comeca.push(c);
      else if (c.chave.includes(nomeQ)) contem.push(c);
      if (comeca.length >= 12) break;
    }
    return comeca.concat(contem).slice(0, 12);
  }

  for (const form of document.querySelectorAll("[data-busca]")) {
    const input = form.querySelector("[data-busca-input]");
    const lista = form.querySelector("[data-busca-lista]");
    let ativo = -1;
    let atuais = [];

    const desenhar = () => {
      lista.innerHTML = "";
      atuais.forEach((c, i) => {
        const li = document.createElement("li");
        const a = document.createElement("a");
        a.href = `/cidade/${c.slug}/`;
        a.textContent = c.nome;
        const uf = document.createElement("small");
        uf.textContent = c.uf;
        a.appendChild(uf);
        if (i === ativo) a.className = "ativo";
        li.appendChild(a);
        lista.appendChild(li);
      });
      lista.hidden = atuais.length === 0;
    };

    input.addEventListener("focus", carregar, { once: true });
    input.addEventListener("input", async () => {
      await carregar();
      atuais = buscar(input.value);
      ativo = atuais.length ? 0 : -1;
      desenhar();
    });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!atuais.length) return;
        ativo = (ativo + (e.key === "ArrowDown" ? 1 : -1) + atuais.length) % atuais.length;
        desenhar();
      } else if (e.key === "Escape") {
        lista.hidden = true;
      }
    });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      await carregar();
      atuais = buscar(input.value);
      const alvo = atuais[Math.max(ativo, 0)];
      if (alvo) location.href = `/cidade/${alvo.slug}/`;
    });
    document.addEventListener("click", (e) => {
      if (!form.contains(e.target)) lista.hidden = true;
    });
  }
})();

// Link para o mesmo lugar no Fora do Ar (quedas de internet), nas páginas geradas antes dele existir.
(() => {
  const m = location.pathname.match(/^\/cidade\/([a-z0-9-]+)\/?$/);
  const h1 = document.querySelector("main h1");
  if (m && h1 && !document.querySelector("[data-cruzado]")) {
    const nome = h1.childNodes[0].textContent.replace("Falta de energia em", "").trim();
    const a = document.createElement("a");
    a.className = "cruzado-cidade";
    a.dataset.cruzado = "";
    a.rel = "noopener";
    a.href = `https://fora-do-ar.clients.zenifra.com/cidade/${m[1]}/`;
    a.textContent = `📶 E a internet? Veja quanto tempo a internet fixa e a rede móvel ficaram fora do ar em ${nome} →`;
    (document.querySelector(".destaque") || h1).after(a);
  }
  const menu = document.querySelector(".menu");
  if (menu && !menu.querySelector('a[href^="https://fora-do-ar"]')) {
    const l = document.createElement("a");
    l.href = "https://fora-do-ar.clients.zenifra.com/";
    l.rel = "noopener";
    l.textContent = "Internet";
    menu.appendChild(l);
  }
})();

