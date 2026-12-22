"""
fetch_flights.py — SIROS/ANAC → Supabase (tabela `voos`)

Busca os voos programados do dia na API SIROS, filtra pelos aeroportos configurados,
normaliza, deduplica e envia ao Supabase em lotes (upsert idempotente).

Status gravados em `execucoes`:
  concluido     tudo certo
  erro_parcial  alguns lotes falharam (workflow falha)
  erro_critico  nenhum lote foi enviado (workflow falha)
  erro_api      a API SIROS falhou/respondeu algo inválido (workflow falha)
  sem_dados     a API respondeu normalmente, mas sem voos (workflow passa)

Variáveis de ambiente:
  SUPABASE_URL, SUPABASE_SERVICE_KEY  → GitHub Secrets (obrigatórias)
  AIRPORTS      → ICAOs separados por vírgula; vazio = todos de data/airports.json
  RETENCAO_DIAS → apaga voos mais antigos que N dias (padrão 60; 0 desativa)
  LOG_LEVEL     → INFO (padrão) ou DEBUG
"""

from __future__ import annotations

import json
import logging
import os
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
from parsers import CHAVE_VOOS, deduplicar, selecionar_e_normalizar

log = logging.getLogger("etl.siros")

API_BASE = "https://sas.anac.gov.br/sas/siros_api"
ON_CONFLICT = ",".join(CHAVE_VOOS)


class ErroApi(Exception):
    """Falha ao obter ou interpretar a resposta do SIROS."""


def buscar_voos_siros(session: requests.Session, data_ref: str) -> list[dict]:
    url = f"{API_BASE}/voos"
    log.info("GET %s?dataReferencia=%s", url, data_ref)
    try:
        r = session.get(url, params={"dataReferencia": data_ref}, timeout=60)
        r.raise_for_status()
        decoded = r.json()
        if isinstance(decoded, str):  # a API às vezes devolve JSON dentro de string
            decoded = json.loads(decoded)
    except (requests.RequestException, ValueError) as e:
        raise ErroApi(f"falha ao consultar o SIROS: {e}") from e

    if not isinstance(decoded, list):
        raise ErroApi(f"formato inesperado na resposta: {type(decoded).__name__}")
    log.info("SIROS retornou %d voos (Brasil inteiro)", len(decoded))
    return decoded


def limpar_antigos(db, dias: int, hoje: datetime) -> None:
    """Retenção: `voos` do mês fechado já está consolidado na VRA, então não cresce sem limite."""
    if dias <= 0:
        return
    corte = (hoje - timedelta(days=dias)).strftime("%Y-%m-%d")
    try:
        # A tabela `voos` tem só as colunas usadas aqui (id + data_referencia), então a
        # deleção não é truncada pelo teto de linhas do PostgREST e o filtro vale.
        db.table("voos").delete().lt("data_referencia", corte).execute()
        log.info("Retenção: voos anteriores a %s removidos", corte)
    except Exception as e:
        log.warning("Não foi possível aplicar a retenção: %s", e)


def main() -> int:
    setup_logging()
    log.info("Iniciando coleta SIROS")

    db = get_db()
    aeroportos = load_airports(os.environ.get("AIRPORTS"))
    hoje = datetime.now(BRT)
    data_ref, data_iso = hoje.strftime("%d%m%Y"), hoje.strftime("%Y-%m-%d")
    log.info("Data de referência: %s (BRT) · %d aeroportos", hoje.strftime("%d/%m/%Y"), len(aeroportos))

    execucao = ExecucaoLog(db, aeroportos)
    execucao.start()

    try:
        try:
            todos = buscar_voos_siros(make_session(), data_ref)
        except ErroApi as e:
            log.error("%s", e)
            execucao.finish(0, 0, 1, "erro_api", f"Data: {data_iso} | {e}")
            return 1

        if not todos:
            log.warning("API respondeu sem voos para a data.")
            execucao.finish(0, 0, 0, "sem_dados", f"Data: {data_iso} | API sem voos.")
            return 0

        registros = selecionar_e_normalizar(todos, set(aeroportos), data_iso)
        antes = len(registros)
        # A API pode repetir voos; o upsert não aceita a mesma linha duas vezes no mesmo lote.
        registros = deduplicar(registros, CHAVE_VOOS)
        if antes != len(registros):
            log.info("Deduplicação: %d duplicado(s) removido(s)", antes - len(registros))
        agora = datetime.now(BRT).isoformat()
        for r in registros:
            r["atualizado_em"] = agora

        enviados, lotes, erros = enviar_em_lotes(db, "voos", registros, ON_CONFLICT)
        status = status_final(enviados, erros)
        obs = (
            f"Data: {data_iso} | Aeroportos: {len(aeroportos)} | "
            f"Processados: {enviados} | Lotes: {lotes} | Erros: {erros}"
        )
        execucao.finish(enviados, lotes, erros, status, obs)
        log.info("Concluído — %d registros em %d lote(s), %d erro(s). Status: %s",
                 enviados, lotes, erros, status)

        if erros == 0:
            limpar_antigos(db, env_int("RETENCAO_DIAS", 60), hoje)
        return 1 if erros else 0

    except Exception as e:  # qualquer falha inesperada vira log + workflow vermelho
        log.exception("Falha inesperada")
        execucao.finish(0, 0, 1, "erro_critico", f"{type(e).__name__}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
