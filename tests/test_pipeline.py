"""Testes do fluxo principal com Supabase e SIROS falsos (sem rede)."""

import fetch_flights
import fetch_historico_anac
import pytest


class _Res:
    def __init__(self, data=None, count=None):
        self.data = data or []
        self.count = count if count is not None else len(self.data)


class FakeQuery:
    def __init__(self, db, tabela):
        self.db, self.tabela, self.op, self.payload = db, tabela, None, None
        self.limite = None  # simula o max_rows do PostgREST

    def insert(self, payload):
        self.op, self.payload = "insert", payload
        return self

    def upsert(self, payload, on_conflict=None, count=None):
        self.op, self.payload = "upsert", payload
        return self

    def update(self, payload):
        self.op, self.payload = "update", payload
        return self

    def delete(self):
        self.op = "delete"
        return self

    def select(self, *_):
        self.op = "select"
        return self

    def eq(self, *_):
        return self

    def lt(self, *_):
        return self

    def execute(self):
        self.db.chamadas.append((self.tabela, self.op, self.payload))
        if self.op == "insert" and self.tabela == "execucoes":
            return _Res([{"id": 1}])
        if self.op == "upsert":
            n = len(self.payload)
            if self.limite is not None:  # teto de linhas: grava parte e responde 200
                return _Res(self.payload[: self.limite], count=min(n, self.limite))
            return _Res(self.payload, count=n)
        if self.op == "update" and self.tabela == "execucoes":
            achou = self.db.execucao_existe
            return _Res([{"id": 1}] if achou else [], count=1 if achou else 0)
        return _Res()


class FakeDB:
    def __init__(self):
        self.chamadas = []
        self.execucao_existe = True
        self.teto = None

    def table(self, nome):
        q = FakeQuery(self, nome)
        q.limite = self.teto
        return q

    def status_gravado(self):
        updates = [c for c in self.chamadas if c[0] == "execucoes" and c[1] == "update"]
        return updates[-1][2]["status"]


@pytest.fixture
def db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(fetch_flights, "get_db", lambda: fake)
    monkeypatch.setattr(fetch_historico_anac, "get_db", lambda: fake)
    monkeypatch.setenv("AIRPORTS", "SBGR,SBCT")
    return fake


def _voo(**extra):
    base = {
        "sg_empresa_icao": "AZU", "nr_voo": "100", "nr_etapa": 1,
        "dt_partida_prevista_utc": "05/03/2026 12:00",
        "dt_chegada_prevista_utc": "05/03/2026 13:00",
        "sg_icao_origem": "SBCT", "sg_icao_destino": "SBGR", "ds_tipo_servico": "X",
    }
    base.update(extra)
    return base


def test_erro_da_api_falha_o_workflow(db, monkeypatch):
    def boom(*_):
        raise fetch_flights.ErroApi("timeout")

    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", boom)
    assert fetch_flights.main() == 1
    assert db.status_gravado() == "erro_api"


def test_api_sem_voos_nao_e_erro(db, monkeypatch):
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [])
    assert fetch_flights.main() == 0
    assert db.status_gravado() == "sem_dados"


def test_fluxo_feliz_deduplica_envia_e_aplica_retencao(db, monkeypatch):
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [_voo(), _voo(), _voo(nr_voo="200")])
    assert fetch_flights.main() == 0
    upserts = [c for c in db.chamadas if c[1] == "upsert"]
    assert len(upserts) == 1 and len(upserts[0][2]) == 2  # duplicado removido
    assert all("atualizado_em" in r for r in upserts[0][2])
    assert db.status_gravado() == "concluido"
    assert ("voos", "delete", None) in db.chamadas  # retenção


def test_excecao_inesperada_vira_erro_critico(db, monkeypatch):
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [_voo()])
    monkeypatch.setattr(fetch_flights, "enviar_em_lotes", lambda *a, **k: 1 / 0)
    assert fetch_flights.main() == 1
    assert db.status_gravado() == "erro_critico"


CSV_VRA = (
    "\ufeffSigla ICAO Empresa Aérea;Número Voo;Sigla ICAO Aeroporto Origem;"
    "Sigla ICAO Aeroporto Destino;Referência;Partida Prevista;Partida Real;"
    "Chegada Prevista;Chegada Real;Situação Voo;Justificativa\n"
    "AZU;0100;SBCT;SBGR;05/03/2026;05/03/2026 12:00;05/03/2026 12:30;"
    "05/03/2026 13:00;05/03/2026 13:20;REALIZADO;\n"
    "AZU;0101;SBXX;SBYY;05/03/2026;05/03/2026 12:00;05/03/2026 12:00;"
    "05/03/2026 13:00;05/03/2026 13:00;REALIZADO;\n"
)


def test_vra_fluxo_feliz(db, monkeypatch):
    monkeypatch.setenv("ANO_MES", "2026-03")
    monkeypatch.setattr(fetch_historico_anac, "baixar_vra", lambda *_: CSV_VRA)
    assert fetch_historico_anac.main() == 0
    upserts = [c for c in db.chamadas if c[1] == "upsert"]
    assert len(upserts) == 1 and len(upserts[0][2]) == 1
    assert upserts[0][2][0]["atraso_partida"] == 30
    assert db.status_gravado() == "concluido"


def test_vra_nao_publicado_nao_e_erro(db, monkeypatch):
    monkeypatch.setenv("ANO_MES", "2026-03")
    monkeypatch.setattr(fetch_historico_anac, "baixar_vra", lambda *_: None)
    assert fetch_historico_anac.main() == 0
    assert db.status_gravado() == "sem_dados"


def test_vra_cabecalho_irreconhecivel_e_erro(db, monkeypatch):
    monkeypatch.setenv("ANO_MES", "2026-03")
    monkeypatch.setattr(fetch_historico_anac, "baixar_vra", lambda *_: "a;b;c\n1;2;3\n")
    assert fetch_historico_anac.main() == 1
    assert db.status_gravado() == "erro_api"


def test_vra_ano_mes_invalido(db, monkeypatch):
    monkeypatch.setenv("ANO_MES", "2026-13")
    assert fetch_historico_anac.main() == 1
    assert db.status_gravado() == "erro_api"


# ── Regressões do teto de linhas do PostgREST (max_rows = 1000) ───────────────────

def test_upsert_truncado_pelo_teto_vira_erro(db, monkeypatch):
    """Antes, um lote cortado em 1000 linhas passava como sucesso (sem count)."""
    db.teto = 1
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [_voo(), _voo(nr_voo="200")])
    assert fetch_flights.main() == 1
    assert db.status_gravado() == "erro_critico"  # lote truncado conta como erro, não como enviado


def test_log_de_execucao_nao_e_truncado_na_escrita(db, monkeypatch):
    """`execucoes` tem ~10 colunas: 100 linhas caberiam em 1000 valores e o update sumia."""
    enviados = []

    def upsert_falso(_db, _tabela, registros, _on_conflict):
        enviados.append(len(registros))
        return len(registros), 1, 0

    monkeypatch.setattr(fetch_flights, "enviar_em_lotes", upsert_falso)
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [_voo()])
    assert fetch_flights.main() == 0
    assert enviados and max(enviados) <= 100
    assert db.status_gravado() == "concluido"


def test_update_de_execucao_que_nao_casa_regrava_o_log(db, monkeypatch):
    db.execucao_existe = False
    monkeypatch.setattr(fetch_flights, "buscar_voos_siros", lambda *_: [])
    assert fetch_flights.main() == 0
    inserts = [c for c in db.chamadas if c[0] == "execucoes" and c[1] == "insert"]
    assert len(inserts) == 2  # abertura + log final gravado como linha nova
    assert inserts[-1][2]["status"] == "sem_dados"


def test_retencao_do_historico_apaga_mes_a_mes(db, monkeypatch):
    """Um DELETE único era cortado em 1000 linhas; agora é uma requisição por mês."""
    from datetime import datetime

    monkeypatch.setattr(
        fetch_historico_anac, "_meses_da_tabela", lambda _db: ["2025-01", "2025-02", "2026-03"]
    )
    fetch_historico_anac.limpar_meses_antigos(db, meses=2, hoje=datetime(2026, 5, 10))
    deletes = [c for c in db.chamadas if c[0] == "historico_vra" and c[1] == "delete"]
    assert len(deletes) == 2  # corte = 2026-03: apaga 2025-01 e 2025-02, mantém 2026-03
