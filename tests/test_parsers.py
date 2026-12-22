from parsers import (
    decodificar_vra,
    deduplicar,
    deduplicar_vra,
    diff_minutos,
    mapear_colunas,
    normalizar_coluna,
    normalizar_numero_voo,
    normalizar_voo,
    parse_data,
    parse_hora,
    parse_iso_utc,
    processar_linha_vra,
    selecionar_e_normalizar,
)


def test_numero_voo_remove_zeros_a_esquerda():
    assert normalizar_numero_voo("0123") == "123"
    assert normalizar_numero_voo(" 0005 ") == "5"
    assert normalizar_numero_voo("0000") == "0"
    assert normalizar_numero_voo(None) == "0"


def test_datas():
    assert parse_iso_utc("05/03/2026 14:30") == "2026-03-05T14:30:00+00:00"
    assert parse_iso_utc("") is None
    assert parse_iso_utc("lixo") is None
    assert parse_hora("05/03/2026 14:30") == "14:30:00"
    assert parse_data("05/03/2026") == "2026-03-05"
    assert parse_data("2026-03-05") == "2026-03-05"
    assert parse_data("x") is None


def test_diff_minutos_atraso_e_adiantamento():
    assert diff_minutos("05/03/2026 10:00", "05/03/2026 10:25") == 25
    assert diff_minutos("05/03/2026 10:00", "05/03/2026 09:50") == -10
    assert diff_minutos("05/03/2026 23:50", "06/03/2026 00:10") == 20  # vira o dia
    assert diff_minutos("05/03/2026 10:00", "") is None
    assert diff_minutos(None, "05/03/2026 10:00") is None


def test_normalizar_coluna_lida_com_bom_acento_e_mojibake():
    assert normalizar_coluna("\ufeffSigla ICAO Empresa Aérea") == "sigla icao empresa aerea"
    assert normalizar_coluna("situaÃ§Ã£o voo") == "situacao voo"
    assert normalizar_coluna("  Número   Voo ") == "numero voo"
    assert normalizar_coluna("Referência") == "referencia"


def test_mapear_colunas():
    header = ["\ufeffSigla ICAO Empresa Aérea", "Número Voo", "Situação Voo", "Coluna Extra"]
    mapa = mapear_colunas(header)
    assert mapa["empresa"] == header[0]
    assert mapa["voo"] == "Número Voo"
    assert mapa["situacao"] == "Situação Voo"
    assert "origem" not in mapa


def test_decodificar_vra_utf8_com_bom_e_latin1():
    assert decodificar_vra("\ufeffsituação".encode("utf-8")) == "situação"
    assert decodificar_vra("situação".encode("latin-1")) == "situação"


def _linha_vra(**extra):
    base = {
        "empresa": "AZU", "voo": "0123", "origem": "sbgr", "destino": "SBCT",
        "dt_ref": "05/03/2026", "partida_prev": "05/03/2026 10:00",
        "partida_real": "05/03/2026 10:20", "chegada_prev": "05/03/2026 11:00",
        "chegada_real": "05/03/2026 11:05", "situacao": "REALIZADO", "motivo": "",
    }
    base.update(extra)
    return base


MAPA_IDENTIDADE = {k: k for k in _linha_vra()}


def test_processar_linha_vra():
    r = processar_linha_vra(_linha_vra(), MAPA_IDENTIDADE, "2026-03")
    assert r["nr_voo"] == "123"
    assert r["icao_origem"] == "SBGR"
    assert r["atraso_partida"] == 20
    assert r["atraso_chegada"] == 5
    assert r["situacao"] == "realizado"
    assert r["partida_prevista"] == "2026-03-05T10:00:00+00:00"
    assert r["motivo_alteracao"] is None


def test_voo_cancelado_nao_tem_atraso():
    r = processar_linha_vra(
        _linha_vra(partida_real="", chegada_real="", situacao="CANCELADO"),
        MAPA_IDENTIDADE, "2026-03",
    )
    assert r["atraso_partida"] is None and r["partida_real"] is None
    assert r["situacao"] == "cancelado"


def test_deduplicar_vra_preserva_voos_com_horarios_previstos_diferentes():
    a = processar_linha_vra(_linha_vra(), MAPA_IDENTIDADE, "2026-03")
    b = processar_linha_vra(
        _linha_vra(partida_prev="05/03/2026 18:00", partida_real="05/03/2026 18:05"),
        MAPA_IDENTIDADE, "2026-03",
    )
    repetido = dict(a, situacao="alterado")
    resultado = deduplicar_vra([a, b, repetido])
    assert len(resultado) == 2  # a e repetido colapsam; b é outro voo no mesmo dia
    assert any(r["situacao"] == "alterado" for r in resultado)  # a última ocorrência prevalece


def _voo_siros(**extra):
    base = {
        "sg_empresa_icao": "GLO", "nr_voo": "0045", "nr_etapa": 1,
        "sg_equipamento_icao": "B38M", "qt_assentos_previstos": "186",
        "dt_partida_prevista_utc": "05/03/2026 12:00",
        "dt_chegada_prevista_utc": "05/03/2026 13:30",
        "ds_tipo_servico": "PASSAGEIRO REGULAR", "sg_icao_origem": "SBCT",
        "sg_icao_destino": "SBGR",
    }
    base.update(extra)
    return base


def test_normalizar_voo():
    r = normalizar_voo(_voo_siros(), "2026-03-05")
    assert r["numero_voo"] == "45"
    assert r["nome_empresa"] == "GOL"
    assert r["equipamento"] == "Boeing 737 MAX 8"
    assert r["assentos"] == 186
    assert r["tipo_operacao"] == "Doméstico"
    assert r["partida_iso"] == "2026-03-05T12:00:00+00:00"


def test_selecionar_filtra_por_aeroporto_e_descarta_incompletos():
    voos = [
        _voo_siros(),                                           # SBCT→SBGR: entra
        _voo_siros(sg_icao_origem="SBXX", sg_icao_destino="SBYY"),  # fora dos aeroportos
        _voo_siros(sg_empresa_icao=""),                          # sem empresa
        _voo_siros(nr_voo=""),                                   # sem número
    ]
    r = selecionar_e_normalizar(voos, {"SBGR"}, "2026-03-05")
    assert len(r) == 1


def test_deduplicar_voos_mantem_primeiro():
    a = normalizar_voo(_voo_siros(), "2026-03-05")
    b = dict(a, assentos=1)
    chave = ("data_referencia", "icao_empresa", "numero_voo", "icao_origem", "icao_destino", "etapa")
    r = deduplicar([a, b], chave)
    assert len(r) == 1 and r[0]["assentos"] == 186
