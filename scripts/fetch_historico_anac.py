"""
fetch_historico_anac.py — VRA/ANAC (histórico mensal) → Supabase (tabela `historico_vra`)

Baixa o arquivo VRA (Voo Regular Ativo) do mês, filtra pelos aeroportos configurados,
calcula atrasos e envia em lotes (upsert idempotente).

Execução: mensal (dia 3, via GitHub Actions) ou manual com ANO_MES=AAAA-MM.

Variáveis de ambiente:
  SUPABASE_URL, SUPABASE_SERVICE_KEY  → GitHub Secrets (obrigatórias)
  AIRPORTS            → ICAOs separados por vírgula; vazio = todos de data/airports.json
  ANO_MES             → período AAAA-MM (padrão: mês anterior)
  VRA_MESES_RETENCAO  → opcional: apaga meses mais antigos que N meses (0/vazio = mantém tudo)
  LOG_LEVEL           → INFO (padrão) ou DEBUG
"""

from __future__ import annotations

import csv
import io
import logging
import os
import re
import sys
from datetime import datetime, timedelta

import requests
from common import (
    BRT,
    ExecucaoLog,
    env_int,
    enviar_em_lotes,
    get_db,
    load_airports,
    make_session,
    setup_logging,
    status_final,
)
from parsers import (
    decodificar_vra,
    deduplicar_vra,
    mapear_colunas,
    processar_linha_vra,
)

log = logging.getLogger("etl.vra")

ON_CONFLICT = "ano_mes,icao_empresa,nr_voo,icao_origem,icao_destino,dt_referencia,partida_prevista"
COLUNAS_ESSENCIAIS = ("empresa", "voo", "origem", "destino", "partida_prev", "partida_real", "situacao")


class ErroApi(Exception):
    """Falha ao baixar ou interpretar o arquivo VRA."""


def periodo(hoje: datetime) -> str:
    informado = os.environ.get("ANO_MES", "").strip()
    if informado:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", informado):
            raise ErroApi(f"ANO_MES inválido: {informado!r} (use AAAA-MM)")
        return informado
    return (hoje.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def baixar_vra(session: requests.Session, ano_mes: str) -> str | None:
    """Retorna o texto do CSV, ou None se o arquivo ainda não foi publicado (404)."""
    ano, mes = ano_mes.split("-")
    url = f"https://siros.anac.gov.br/siros/registros/diversos/vra/{ano}/VRA_{ano}_{mes}.csv"
    log.info("GET %s", url)
    try:
        r = session.get(url, timeout=120)
        if r.status_code == 404:
            return None
        r.raise_for_status()
    except requests.RequestException as e:
        raise ErroApi(f"falha ao baixar o VRA: {e}") from e
    log.info("Baixado: %.1f MB", len(r.content) / 1_048_576)
    return decodificar_vra(r.content)


def processar(texto: str, aeroportos: set[str], ano_mes: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(texto), delimiter=";")
    mapa = mapear_colunas(reader.fieldnames)
    faltando = [c for c in COLUNAS_ESSENCIAIS if c not in mapa]
    if faltando:
        raise ErroApi(
            f"colunas não reconhecidas no VRA: {faltando}. Cabeçalho: {reader.fieldnames}"
        )
    log.debug("Mapa de colunas: %s", mapa)

    total = 0
    registros = []
    for row in reader:  # lê em fluxo, sem carregar o arquivo inteiro em listas de dicts
        total += 1
        r = processar_linha_vra(row, mapa, ano_mes)
        if r["icao_origem"] in aeroportos or r["icao_destino"] in aeroportos:
            registros.append(r)

    log.info("Linhas no arquivo: %d · passaram no filtro de aeroportos: %d", total, len(registros))
    if total and not registros:
        log.warning("Nenhum registro passou no filtro — confira AIRPORTS / data/airports.json.")
    return registros


def limpar_meses_antigos(db, meses: int, hoje: datetime) -> None:
    if meses <= 0:
        return
    ano, mes = hoje.year, hoje.month - meses
    while mes <= 0:
        mes += 12
        ano -= 1
    corte = f"{ano:04d}-{mes:02d}"
    try:
        # Uma requisição por mês: o PostgREST corta a resposta no teto de linhas, e um
        # DELETE truncado não apaga todas as linhas do período.
        total = 0
        for alvo in sorted({m for m in _meses_da_tabela(db) if m < corte}):
            total += len(db.table("historico_vra").delete().eq("ano_mes", alvo).execute().data or [])
        if total:
            log.info("Retenção: %d linha(s) de meses anteriores a %s removidas", total, corte)
    except Exception as e:
        log.warning("Não foi possível aplicar a retenção do histórico: %s", e)


def _meses_da_tabela(db) -> list[str]:
    """Lista os `ano_mes` distintos (poucas dezenas de linhas, cabe numa página)."""
    res = db.table("historico_vra").select("ano_mes").execute()
    return sorted({r["ano_mes"] for r in (res.data or []) if r.get("ano_mes")})


def main() -> int:
    setup_logging()
    db = get_db()
    aeroportos = load_airports(os.environ.get("AIRPORTS"))
    hoje = datetime.now(BRT)

    execucao = ExecucaoLog(db, aeroportos)
    execucao.start()
    ano_mes = "?"

    try:
        ano_mes = periodo(hoje)
        log.info("Período: %s · %d aeroportos", ano_mes, len(aeroportos))

        texto = baixar_vra(make_session(), ano_mes)
        if texto is None:
            log.warning("VRA %s ainda não publicado (404).", ano_mes)
            execucao.finish(0, 0, 0, "sem_dados", f"VRA {ano_mes}: arquivo não publicado (404).")
            return 0

        registros = deduplicar_vra(processar(texto, set(aeroportos), ano_mes))
        log.info("Registros após deduplicação: %d", len(registros))

        enviados, lotes, erros = enviar_em_lotes(db, "historico_vra", registros, ON_CONFLICT)
        status = status_final(enviados, erros)
        execucao.finish(
            enviados, lotes, erros, status,
            f"VRA {ano_mes} | Processados: {enviados} | Lotes: {lotes} | Erros: {erros}",
        )
        log.info("Concluído — %d registros em %d lote(s), %d erro(s). Status: %s",
                 enviados, lotes, erros, status)

        if erros == 0:
            limpar_meses_antigos(db, env_int("VRA_MESES_RETENCAO", 0), hoje)
        return 1 if erros else 0

    except ErroApi as e:
        log.error("%s", e)
        execucao.finish(0, 0, 1, "erro_api", f"VRA {ano_mes} | {e}")
        return 1
    except Exception as e:
        log.exception("Falha inesperada")
        execucao.finish(0, 0, 1, "erro_critico", f"VRA {ano_mes} | {type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
