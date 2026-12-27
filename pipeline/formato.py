"""Formatação de números e textos em pt-BR."""

from __future__ import annotations

import html

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set",
                "out", "nov", "dez"]


NOMES_UF = {
    "AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia",
    "CE": "Ceará", "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás",
    "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul",
    "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
    "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro",
    "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul", "RO": "Rondônia",
    "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe",
    "TO": "Tocantins",
}


def esc(texto) -> str:
    return html.escape(str(texto), quote=True)


def num(valor: float | None, casas: int = 1) -> str:
    if valor is None:
        return "–"
    s = f"{valor:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def horas(valor: float | None) -> str:
    """6.79 -> '6 h 47 min'; 0.5 -> '30 min'."""
    if valor is None:
        return "–"
    total_min = int(round(valor * 60))
    h, m = divmod(total_min, 60)
    if h == 0:
        return f"{m} min"
    if m == 0:
        return f"{num(h, 0)} h"
    return f"{num(h, 0)} h {m:02d} min"


def vezes(valor: float | None) -> str:
    if valor is None:
        return "–"
    return num(valor, 1).removesuffix(",0")


def reais(valor: float | None, casas: int = 2) -> str:
    if valor is None:
        return "–"
    return "R$ " + num(valor, casas)


def data_br(iso: str) -> str:
    a, m, d = str(iso)[:10].split("-")
    return f"{d}/{m}/{a}"


def periodo_ano(ano: int, meses: int) -> str:
    if meses >= 12:
        return str(ano)
    return f"{ano} (jan–{MESES_CURTOS[meses - 1]})"
