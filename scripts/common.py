"""Utilitários compartilhados pelos scripts de ETL (configuração, HTTP, log de execução)."""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

BRT = timezone(timedelta(hours=-3))
ROOT = Path(__file__).resolve().parent.parent
AIRPORTS_FILE = ROOT / "data" / "airports.json"
LOTE = 500  # registros por requisição ao Supabase (leitura em páginas)

log = logging.getLogger("etl")


def setup_logging() -> None:
    nivel = os.environ.get("LOG_LEVEL", "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, nivel, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )


def make_session() -> requests.Session:
    """Sessão HTTP com retry e backoff para falhas transitórias (5xx, 429, rede)."""
    retry = Retry(
        total=4,
        backoff_factor=2,  # 0s, 2s, 4s, 8s
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def get_db():
    """Cria o cliente Supabase. Encerra com erro claro se as credenciais faltarem."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if not url or not key:
        log.critical("SUPABASE_URL e SUPABASE_SERVICE_KEY são obrigatórios (GitHub Secrets).")
        sys.exit(1)
    from supabase import create_client  # import tardio: os testes não precisam da lib

    return create_client(url, key)


def load_airports(env_value: str | None = None) -> list[str]:
    """ICAOs a processar.

    Usa a variável AIRPORTS (separada por vírgula) quando definida; caso contrário,
    usa todos os aeroportos de data/airports.json — os mesmos que o dashboard oferece.
    """
    if env_value and env_value.strip():
        return [a.strip().upper() for a in env_value.split(",") if a.strip()]
    with AIRPORTS_FILE.open(encoding="utf-8") as f:
        return [a["icao"].strip().upper() for a in json.load(f)]


def chunks(seq: Sequence, size: int) -> Iterator[Sequence]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def env_int(nome: str, padrao: int) -> int:
    try:
        return int(os.environ.get(nome, "").strip() or padrao)
    except ValueError:
        log.warning("Valor inválido em %s; usando %s", nome, padrao)
        return padrao


class ExecucaoLog:
    """Registra a execução na tabela `execucoes`: abre no início e fecha no fim.

    Assim a linha existe mesmo que o script quebre no meio (fica 'em_andamento')
    e `iniciado_em` reflete o começo real da execução.
    """

    def __init__(self, db, aeroportos: list[str]):
        self.db = db
        self.aeroportos = aeroportos
        self.row_id: int | None = None

    def start(self) -> None:
        try:
            res = (
                self.db.table("execucoes")
                .insert({"aeroportos_buscados": self.aeroportos, "status": "em_andamento"})
                .execute()
            )
            self.row_id = res.data[0]["id"] if res.data else None
        except Exception as e:  # o log nunca deve derrubar o pipeline
            log.warning("Não foi possível abrir o log de execução: %s", e)

    def finish(self, processados: int, lotes: int, erros: int, status: str, obs: str = "") -> None:
        payload = {
            "concluido_em": datetime.now(UTC).isoformat(),
            "aeroportos_buscados": self.aeroportos,
            "voos_processados": processados,
            "lotes_enviados": lotes,
            "erros": erros,
            "status": status,
            "observacao": obs or None,
        }
        try:
            query = self.db.table("execucoes")
            if self.row_id is not None:
                # count="exact": um update que casa 0 linhas volta vazio, sem erro. Se a
                # linha não existe (ex.: exclusão de execuções antigas), grava-se uma nova.
                gravadas = executar_escrita(query.update(payload).eq("id", self.row_id), 1)
                if not gravadas:
                    log.warning(
                        "Execução %s não está mais na tabela; log gravado como nova linha", self.row_id
                    )
                    self.db.table("execucoes").insert(payload).execute()
            else:
                self.db.table("execucoes").insert(payload).execute()
            log.info("Log de execução salvo — status: %s", status)
        except Exception as e:
            log.warning("Não foi possível salvar o log de execução: %s", e)
            try:
                self.db.table("execucoes").insert(payload).execute()
                log.info("Log de execução gravado como linha nova — status: %s", status)
            except Exception as e2:
                log.warning("Não foi possível gravar o log de execução como linha nova: %s", e2)


# O PostgREST devolve no máximo `max_rows` (1000 no Supabase) e, ao atingir o teto,
# responde 200 sem erro. Sem `count=exact` não dá para saber se a escrita foi truncada.
LOTE_ESCRITA = 100  # linhas por requisição; fica longe do teto mesmo se o lote for multiplicado


def executar_escrita(query, esperado: int) -> int:
    """Executa um insert/update/delete/upsert e confere quantas linhas o banco gravou.

    Levanta RuntimeError quando o banco grava menos do que o enviado — o caso do teto
    de linhas do PostgREST, que antes passava silenciosamente como sucesso. Requer
    `count="exact"` na query (é isso que traz o total gravado em `res.count`).
    """
    res = query.execute()
    total = getattr(res, "count", None)
    if total is not None and total < esperado:
        raise RuntimeError(
            f"o banco gravou {total} de {esperado} linha(s) — resposta truncada pelo "
            f"teto de linhas do PostgREST (max_rows)"
        )
    return len(res.data or [])


def enviar_em_lotes(db, tabela: str, registros: list[dict], on_conflict: str) -> tuple[int, int, int]:
    """Upsert em lotes. Retorna (registros_enviados, lotes_ok, lotes_com_erro)."""
    enviados = lotes_ok = erros = 0
    for n, lote in enumerate(chunks(registros, LOTE_ESCRITA), start=1):
        try:
            executar_escrita(
                db.table(tabela).upsert(list(lote), on_conflict=on_conflict, count="exact"), len(lote)
            )
            enviados += len(lote)
            lotes_ok += 1
            log.info("Lote %d enviado (%d registros)", n, len(lote))
        except Exception as e:
            erros += 1
            log.error("Erro no lote %d: %s", n, e)
    return enviados, lotes_ok, erros


def status_final(enviados: int, erros: int) -> str:
    if erros == 0:
        return "concluido"
    return "erro_parcial" if enviados > 0 else "erro_critico"
