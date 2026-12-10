"""Cálculos sobre os dados da ANEEL com DuckDB.

Unidades:
- DEC: horas sem energia por cliente (soma dos meses do ano).
- FEC: número de interrupções por cliente (soma dos meses do ano).
- "oficial" segue a apuração regulatória (sem dias críticos, emergências e
  origem externa). "total" soma todas as parcelas, inclusive essas.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import duckdb

PARCELAS_DEC = ["DECIND", "DECINE", "DECINC", "DECINO", "DECIP", "DECIPC",
                "DECXN", "DECXNC", "DECXP", "DECXPC"]
PARCELAS_FEC = [p.replace("DEC", "FEC", 1) for p in PARCELAS_DEC]

# Registros que não são falta de energia na rede (são do próprio cliente).
EXPURGOS_FORA = (
    "Falha nas instalações da unidade consumidora sem afetar terceiros",
    "Suspensão por inadimplemento do consumidor",
    "Obras de interesse exclusivo do usuário",
)

ROTULOS_CAUSA = {
    "Falha de material ou equipamento": "Falha de equipamento da rede",
    "Árvore ou vegetação": "Árvores e vegetação",
    "Descarga atmosférica": "Raios",
    "Vento": "Vento",
    "Animais": "Animais na rede",
    "Sobrecarga": "Sobrecarga",
    "Desligamento para manutenção emergencial": "Manutenção de emergência",
    "Interferência de terceiros": "Interferência de terceiros",
    "Abalroamento": "Batida de veículo em poste",
    "Objeto na rede": "Objeto na rede (pipa, galho...)",
    "Queima ou incêndio": "Queimada ou incêndio",
    "Roubo": "Furto de cabos",
    "Vandalismo": "Vandalismo",
    "Corrosão": "Corrosão",
    "Não identificada": "Causa não identificada",
    "Sem detalhamento": "Causa não informada",
}


def slug(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    out = []
    for ch in base.lower():
        out.append(ch if ch.isalnum() else "-")
    s = "".join(out)
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-")


def _lista(valores) -> str:
    return ", ".join("'" + v.replace("'", "''") + "'" for v in valores)


def _q(caminho: Path | str) -> str:
    return "'" + str(caminho).replace("'", "''") + "'"


def codificacao(caminho: Path) -> str:
    """As bases da ANEEL vêm ora em UTF-8, ora em Latin-1."""
    import codecs
    dec = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(caminho, "rb") as f:
            while bloco := f.read(1 << 20):
                dec.decode(bloco)
            dec.decode(b"", final=True)
        return "utf-8"
    except UnicodeDecodeError:
        return "latin-1"


def conectar(memoria: str = "5GB") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{memoria}'")
    con.execute("SET preserve_insertion_order=false")
    return con


# ---------------------------------------------------------------- indicadores

def carregar_indicadores(con, parquet: Path) -> None:
    """Indicadores mensais por conjunto, sem as linhas duplicadas da base."""
    con.execute(f"""
        CREATE OR REPLACE TABLE ind AS
        SELECT IdeConjUndConsumidoras::BIGINT AS conj,
               trim(SigIndicador) AS ind,
               AnoIndice::INT AS ano,
               NumPeriodoIndice::INT AS mes,
               max(VlrIndiceEnviado)::DOUBLE AS v,
               any_value(trim(DscConjUndConsumidoras)) AS dsc,
               any_value(trim(SigAgente)) AS agente,
               any_value(lpad(NumCNPJ::VARCHAR, 14, '0')) AS cnpj
        FROM read_parquet({_q(parquet)})
        WHERE NumPeriodoIndice BETWEEN 1 AND 12
        GROUP BY 1, 2, 3, 4
    """)
    # No ano corrente, cada distribuidora publica num ritmo. Corta no mês que a
    # maioria dos conjuntos já tem, para o total do país não misturar períodos.
    con.execute("""
        DELETE FROM ind WHERE ano = (SELECT max(ano) FROM ind) AND mes > (
          SELECT mode(n) FROM (
            SELECT conj, count(*) AS n FROM ind
            WHERE ano = (SELECT max(ano) FROM ind) AND ind = 'DEC' GROUP BY 1))
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE conj_ano AS
        SELECT conj, ano,
               sum(v) FILTER (WHERE ind = 'DEC') AS dec,
               sum(v) FILTER (WHERE ind = 'FEC') AS fec,
               sum(v) FILTER (WHERE ind IN ({_lista(PARCELAS_DEC)})) AS dec_parc,
               sum(v) FILTER (WHERE ind IN ({_lista(PARCELAS_FEC)})) AS fec_parc,
               count(*) FILTER (WHERE ind = 'DEC') AS meses,
               avg(v) FILTER (WHERE ind = 'NumCon') AS clientes
        FROM ind GROUP BY 1, 2
    """)
    con.execute("""
        UPDATE conj_ano SET
          dec_parc = greatest(coalesce(dec_parc, 0), coalesce(dec, 0)),
          fec_parc = greatest(coalesce(fec_parc, 0), coalesce(fec, 0))
    """)
    con.execute("""
        CREATE OR REPLACE TABLE conj AS
        SELECT conj,
               arg_max(dsc, ano * 100 + mes) AS nome,
               arg_max(agente, ano * 100 + mes) AS agente,
               arg_max(cnpj, ano * 100 + mes) AS cnpj
        FROM ind GROUP BY 1
    """)


def carregar_limites(con, csv: Path) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE lim AS
        SELECT IdeConjUndConsumidoras::BIGINT AS conj,
               AnoLimiteQualidade::INT AS ano,
               max(TRY_CAST(replace(VlrLimite, ',', '.') AS DOUBLE))
                   FILTER (WHERE SigIndicador = 'DEC') AS lim_dec,
               max(TRY_CAST(replace(VlrLimite, ',', '.') AS DOUBLE))
                   FILTER (WHERE SigIndicador = 'FEC') AS lim_fec
        FROM read_csv({_q(csv)}, delim=';', header=true, all_varchar=true,
                      encoding='{codificacao(csv)}')
        WHERE TRY_CAST(IdeConjUndConsumidoras AS BIGINT) IS NOT NULL
        GROUP BY 1, 2
    """)


def carregar_municipios(con, csv_conj_mun: Path, ibge_json: Path) -> None:
    con.execute(f"""
        CREATE OR REPLACE TABLE conj_mun AS
        SELECT DISTINCT IdeConjUnidConsumidoras::BIGINT AS conj,
                        CodMunicipio::INT AS mun
        FROM read_csv({_q(csv_conj_mun)}, delim=';', header=true,
                      all_varchar=true, encoding='{codificacao(csv_conj_mun)}')
        WHERE TRY_CAST(CodMunicipio AS INT) IS NOT NULL
    """)
    linhas = []
    for m in json.loads(Path(ibge_json).read_text(encoding="utf-8")):
        uf = None
        micro = m.get("microrregiao")
        if micro:
            uf = micro["mesorregiao"]["UF"]["sigla"]
        else:
            uf = m["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]
        linhas.append((int(m["id"]), m["nome"], uf))
    con.execute("CREATE OR REPLACE TABLE mun (mun INT, nome VARCHAR, uf VARCHAR, slug VARCHAR)")
    con.executemany("INSERT INTO mun VALUES (?, ?, ?, ?)",
                    [(c, n, u, f"{slug(n)}-{u.lower()}") for c, n, u in linhas])


def calcular_pesos(con) -> None:
    """Parte de cada conjunto em cada cidade.

    A base IndQual Município liga o conjunto a toda cidade que ele toca, mesmo
    que só um pedaço pequeno. A parte de cada cidade é estimada pela fatia dos
    clientes atingidos por interrupções do conjunto que ficam nela. Conjuntos sem
    interrupções com município dividem igualmente entre as cidades ligadas.
    """
    con.execute("""
        CREATE OR REPLACE TABLE peso AS
        WITH s AS (
          SELECT conj, mun, sum(afet)::DOUBLE AS a FROM intr
          WHERE conj IS NOT NULL GROUP BY 1, 2
        ), t AS (
          SELECT conj, sum(a) AS tot FROM s GROUP BY 1
        ), pares AS (
          SELECT conj, mun FROM conj_mun
          UNION SELECT conj, mun FROM s
        )
        SELECT p.conj, p.mun,
               CASE WHEN t.tot IS NULL OR t.tot = 0
                    THEN 1.0 / count(*) OVER (PARTITION BY p.conj, t.tot IS NULL)
                    ELSE coalesce(s.a, 0) / t.tot END AS parte
        FROM pares p
        LEFT JOIN t USING (conj)
        LEFT JOIN s USING (conj, mun)
        WHERE p.mun IN (SELECT mun FROM mun)
    """)
    con.execute("DELETE FROM peso WHERE parte <= 0")


def calcular_agregados(con) -> None:
    """Município, UF e Brasil por ano, ponderando cada conjunto pelos clientes."""
    calcular_pesos(con)
    con.execute("""
        CREATE OR REPLACE TABLE conj_uf AS
        SELECT p.conj, arg_max(m.uf, p.parte) AS uf
        FROM peso p JOIN mun m USING (mun) GROUP BY 1
    """)
    con.execute("""
        CREATE OR REPLACE TABLE mun_ano AS
        SELECT p.mun, c.ano,
               sum(c.dec * c.clientes * p.parte) / sum(c.clientes * p.parte) AS dec,
               sum(c.fec * c.clientes * p.parte) / sum(c.clientes * p.parte) AS fec,
               sum(c.dec_parc * c.clientes * p.parte) / sum(c.clientes * p.parte) AS dec_total,
               sum(c.fec_parc * c.clientes * p.parte) / sum(c.clientes * p.parte) AS fec_total,
               count(*) AS conjuntos,
               max(c.meses) AS meses
        FROM peso p JOIN conj_ano c USING (conj)
        WHERE c.clientes > 0 AND c.meses > 0 AND c.dec IS NOT NULL
        GROUP BY 1, 2
    """)
    con.execute("""
        CREATE OR REPLACE TABLE uf_ano AS
        SELECT u.uf, c.ano,
               sum(c.dec * c.clientes) / sum(c.clientes) AS dec,
               sum(c.fec * c.clientes) / sum(c.clientes) AS fec,
               sum(c.dec_parc * c.clientes) / sum(c.clientes) AS dec_total,
               sum(c.clientes) AS clientes
        FROM conj_ano c JOIN conj_uf u USING (conj)
        WHERE c.clientes > 0 AND c.meses > 0 AND c.dec IS NOT NULL
        GROUP BY 1, 2
    """)
    con.execute("""
        CREATE OR REPLACE TABLE br_ano AS
        SELECT ano,
               sum(dec * clientes) / sum(clientes) AS dec,
               sum(fec * clientes) / sum(clientes) AS fec,
               sum(dec_parc * clientes) / sum(clientes) AS dec_total,
               sum(clientes) AS clientes,
               max(meses) AS meses
        FROM conj_ano
        WHERE clientes > 0 AND meses > 0 AND dec IS NOT NULL
        GROUP BY 1
    """)


# ------------------------------------------------------------------- tarifas

def carregar_tarifas(con, csv: Path, hoje: str) -> None:
    """Tarifa residencial convencional (B1) vigente, por distribuidora, sem impostos."""
    con.execute(f"""
        CREATE OR REPLACE TABLE tarifa_hist AS
        SELECT lpad(NumCNPJDistribuidora, 14, '0') AS cnpj,
               trim(SigAgente) AS agente,
               DatInicioVigencia::DATE AS inicio,
               TRY_CAST(DatFimVigencia AS DATE) AS fim,
               (TRY_CAST(replace(VlrTUSD, ',', '.') AS DOUBLE)
                + TRY_CAST(replace(VlrTE, ',', '.') AS DOUBLE)) / 1000 AS rs_kwh
        FROM read_csv({_q(csv)}, delim=';', header=true, all_varchar=true,
                      encoding='{codificacao(csv)}')
        WHERE DscSubGrupo = 'B1' AND DscClasse = 'Residencial'
          AND DscSubClasse = 'Residencial'
          AND DscModalidadeTarifaria = 'Convencional'
          AND DscBaseTarifaria = 'Tarifa de Aplicação'
          AND DscDetalhe = 'Não se aplica'
          AND NomPostoTarifario = 'Não se aplica'
          AND DscUnidadeTerciaria = 'MWh'
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE tarifa AS
        WITH vig AS (
          SELECT * FROM tarifa_hist
          WHERE inicio <= DATE '{hoje}' AND rs_kwh > 0
        ), ord AS (
          SELECT *, row_number() OVER (PARTITION BY cnpj ORDER BY inicio DESC) AS n
          FROM vig
        )
        SELECT a.cnpj, a.agente, a.inicio, a.rs_kwh,
               b.rs_kwh AS rs_kwh_anterior, b.inicio AS inicio_anterior
        FROM ord a LEFT JOIN ord b ON a.cnpj = b.cnpj AND b.n = 2
        WHERE a.n = 1
    """)


# -------------------------------------------------------------- interrupções

def com_municipio(con, parquet: Path) -> bool:
    """Só o layout novo (a partir de 2026) traz o município de cada interrupção."""
    colunas = {c for (c, *_) in con.execute(f"DESCRIBE SELECT * FROM read_parquet({_q(parquet)})").fetchall()}
    return "CodMunicipioIBGE" in colunas


def carregar_interrupcoes(con, parquets: list[Path]) -> None:
    parquets = [p for p in parquets if com_municipio(con, p)]
    if not parquets:
        con.execute("""CREATE OR REPLACE TABLE intr (mun INT, conj BIGINT, oc VARCHAR, ano INT, mes INT,
                       ini TIMESTAMP, afet INT, expurgo VARCHAR, horas DOUBLE, motivo VARCHAR, ch DOUBLE)""")
        return
    arquivos = "[" + ", ".join(_q(p) for p in parquets) + "]"
    con.execute(f"""
        CREATE OR REPLACE TABLE intr AS
        WITH base AS (
          SELECT TRY_CAST(CodMunicipioIBGE AS INT) AS mun,
                 TRY_CAST(CodConjUnidadeConsumidora AS BIGINT) AS conj,
                 CodOcorrencia AS oc,
                 TRY_CAST(AnoCompetencia AS INT) AS ano,
                 TRY_CAST(MesCompetencia AS INT) AS mes,
                 TRY_CAST(DatInicioInterrupcao AS TIMESTAMP) AS ini,
                 TRY_CAST(DatFimInterrupcao AS TIMESTAMP) AS fim,
                 TRY_CAST(QtdConsumidoresAfetados AS INT) AS afet,
                 DscFatoGeradorTipo AS tipo,
                 DscFatoGeradorCausa AS causa,
                 DscFatoGeradorDetalhe AS detalhe,
                 DscMotivoExpurgo AS expurgo
          FROM read_parquet({arquivos}, union_by_name=true)
        )
        SELECT mun, conj, oc, ano, mes, ini, afet, expurgo,
               date_diff('second', ini, fim) / 3600.0 AS horas,
               CASE WHEN tipo = 'Programada' THEN 'Desligamento programado'
                    WHEN detalhe IS NULL OR detalhe = '' THEN coalesce(nullif(causa, ''), 'Causa não informada')
                    ELSE detalhe END AS motivo
        FROM base
        WHERE mun IS NOT NULL AND ini IS NOT NULL AND fim IS NOT NULL
          AND afet > 0
          AND expurgo NOT IN ({_lista(EXPURGOS_FORA)})
          AND date_diff('second', ini, fim) >= 180
          AND date_diff('second', ini, fim) <= 15 * 86400
    """)
    con.execute("ALTER TABLE intr ADD COLUMN ch DOUBLE")
    con.execute("UPDATE intr SET ch = afet * horas")
    # Os últimos meses chegam incompletos (as distribuidoras enviam com atraso).
    # Tira do fim do ano os meses com menos da metade da mediana.
    for ano, corte in cortes_meses(con).items():
        con.execute("DELETE FROM intr WHERE ano = ? AND mes > ?", [ano, corte])


def cortes_meses(con) -> dict[int, int]:
    import statistics
    por_ano: dict[int, dict[int, float]] = {}
    for ano, mes, ch in con.execute("SELECT ano, mes, sum(ch) FROM intr GROUP BY 1, 2").fetchall():
        if ano and mes:
            por_ano.setdefault(ano, {})[mes] = ch
    cortes = {}
    for ano, meses in por_ano.items():
        mediana = statistics.median(meses.values())
        corte = max(meses)
        while corte > min(meses) and meses.get(corte, 0) < 0.5 * mediana:
            corte -= 1
        cortes[ano] = corte
    return cortes


def rotulo_causa(motivo: str) -> str:
    return ROTULOS_CAUSA.get(motivo, motivo)


@dataclass
class Municipio:
    cod: int
    nome: str
    uf: str
    slug: str
    anos: dict = field(default_factory=dict)


def ano_referencia(con) -> tuple[int, int, int]:
    """(último ano completo, ano corrente, meses do ano corrente)."""
    linhas = con.execute("SELECT ano, meses FROM br_ano ORDER BY ano").fetchall()
    completos = [a for a, m in linhas if m == 12]
    ref = max(completos)
    atual, meses = linhas[-1]
    return ref, atual, meses
