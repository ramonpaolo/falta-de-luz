(() => {
  // Dica ao passar o mouse, tocar ou focar uma marca de gráfico.
  const dica = document.createElement("div");
  dica.className = "dica dica-fixa";
  dica.hidden = true;
  document.body.appendChild(dica);

  const mostrar = (el) => {
    dica.innerHTML = el.dataset.dica;
    dica.hidden = false;
    const r = el.getBoundingClientRect();
    const d = dica.getBoundingClientRect();
    const x = Math.min(Math.max(8, r.left + r.width / 2 - d.width / 2), window.innerWidth - d.width - 8);
    const y = r.top - d.height - 8;
    dica.style.left = `${x}px`;
    dica.style.top = `${y < 68 ? r.bottom + 8 : y}px`;
  };
  const esconder = () => (dica.hidden = true);
  for (const el of document.querySelectorAll("[data-dica]")) {
    el.addEventListener("mouseenter", () => mostrar(el));
    el.addEventListener("focus", () => mostrar(el));
    el.addEventListener("mouseleave", esconder);
    el.addEventListener("blur", esconder);
  }
  window.addEventListener("scroll", esconder, { passive: true });

  // Tabelas que ordenam ao clicar no título da coluna.
  for (const tabela of document.querySelectorAll("table.ordenavel")) {
    const titulos = [...tabela.tHead.rows[0].cells];
    titulos.forEach((th, i) => {
      th.querySelector("button").addEventListener("click", () => {
        const texto = i === 0;
        const atual = th.getAttribute("aria-sort");
        const desc = atual ? atual === "ascending" : !texto;
        titulos.forEach((t) => t.removeAttribute("aria-sort"));
        th.setAttribute("aria-sort", desc ? "descending" : "ascending");
        const valor = (l) => l.cells[i].dataset.v;
        const linhas = [...tabela.tBodies[0].rows].sort((a, b) =>
          texto ? valor(a).localeCompare(valor(b), "pt-BR") : valor(a) - valor(b));
        if (desc) linhas.reverse();
        tabela.tBodies[0].append(...linhas);
      });
    });
  }
})();
