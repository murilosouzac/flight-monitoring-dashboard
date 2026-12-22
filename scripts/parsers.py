"""Funções puras de normalização (sem rede, sem banco) — facilmente testáveis."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime

# ── Mapeamentos ───────────────────────────────────────────────────────────────

AIRLINES = {
    "GLO": "GOL", "TAM": "LATAM", "AZU": "Azul",
    "ONE": "VOEPASS", "PTB": "Passaredo", "TAP": "TAP Portugal",
    "DAL": "Delta", "UAL": "United", "AFR": "Air France",
    "DLH": "Lufthansa", "IBE": "Iberia", "AAL": "American Airlines",
    "AVA": "Avianca", "BAW": "British Airways", "UAE": "Emirates",
    "THY": "Turkish Airlines", "SKU": "Sky Airline", "CMP": "Copa Airlines",
}

EQUIPAMENTOS = {
    "A20N": "Airbus A320neo", "A21N": "Airbus A321neo", "A319": "Airbus A319",
    "A320": "Airbus A320", "A321": "Airbus A321", "A332": "Airbus A330-200",
    "A333": "Airbus A330-300", "A339": "Airbus A330-900neo",
    "A359": "Airbus A350-900", "B737": "Boeing 737", "B738": "Boeing 737-800",
    "B38M": "Boeing 737 MAX 8", "B748": "Boeing 747-8", "B763": "Boeing 767-300",
    "B77W": "Boeing 777-300ER", "B788": "Boeing 787-8", "B789": "Boeing 787-9",
    "E190": "Embraer E190", "E195": "Embraer E195", "E295": "Embraer E195-E2",
    "AT76": "ATR 72",
}


def get_airline(icao: str | None) -> str:
    codigo = (icao or "").strip().upper()
    return AIRLINES.get(codigo, codigo or "?")


def get_equip(icao: str | None) -> str | None:
    codigo = (icao or "").strip().upper()
    return EQUIPAMENTOS.get(codigo, codigo or None)


def get_tipo_operacao(ds: str | None) -> str:
    return "Internacional" if "INTERNAC" in (ds or "").upper() else "Doméstico"


def normalizar_numero_voo(valor: str | None) -> str:
    """Remove zeros à esquerda ('0123' → '123'). Usado nas duas fontes (SIROS e VRA)
    para que `voos` e `historico_vra` possam ser cruzados."""
    return (valor or "").strip().lstrip("0") or "0"


# ── Datas ─────────────────────────────────────────────────────────────────────

_FORMATOS_DATAHORA = ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S")
_FORMATOS_DATA = ("%d/%m/%Y", "%Y-%m-%d")


def parse_datetime_naive(valor: str | None) -> datetime | None:
    texto = (valor or "").strip()
    if len(texto) < 16:
        return None
    for fmt in _FORMATOS_DATAHORA:
        try:
            return datetime.strptime(texto, fmt)
        except ValueError:
            continue
    return None


def parse_iso_utc(valor: str | None) -> str | None:
    """'DD/MM/YYYY HH:MM' (UTC) → ISO 8601 com timezone UTC."""
    dt = parse_datetime_naive(valor)
    return dt.replace(tzinfo=UTC).isoformat() if dt else None


def parse_hora(valor: str | None) -> str | None:
    """Extrai 'HH:MM:00' de 'DD/MM/YYYY HH:MM'."""
    dt = parse_datetime_naive(valor)
    return dt.strftime("%H:%M:00") if dt else None


def parse_data(valor: str | None) -> str | None:
    texto = (valor or "").strip()
    for fmt in _FORMATOS_DATA:
        try:
            return datetime.strptime(texto, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def diff_minutos(previsto: str | None, real: str | None) -> int | None:
    """Atraso em minutos (negativo = adiantado). None se faltar algum horário."""
    p, r = parse_datetime_naive(previsto), parse_datetime_naive(real)
    if p is None or r is None:
        return None
    return int((r - p).total_seconds() // 60)


# ── SIROS (voos programados) ──────────────────────────────────────────────────

def normalizar_voo(f: dict, data_iso: str) -> dict:
    empresa = (f.get("sg_empresa_icao") or "").strip()
    etapa = str(f.get("nr_etapa") or "1").strip()
    equip = (f.get("sg_equipamento_icao") or "").strip()
    assentos = f.get("qt_assentos_previstos")
    partida = (f.get("dt_partida_prevista_utc") or "").strip()
    chegada = (f.get("dt_chegada_prevista_utc") or "").strip()
    tipo = (f.get("ds_tipo_servico") or "").strip()
    origem = (f.get("sg_icao_origem") or "").strip().upper()
    destino = (f.get("sg_icao_destino") or "").strip().upper()

    return {
        "data_referencia": data_iso,
        "icao_empresa": empresa or None,
        "nome_empresa": get_airline(empresa),
        "numero_voo": normalizar_numero_voo(f.get("nr_voo")),
        "etapa": etapa,
        "icao_origem": origem or None,
        "icao_destino": destino or None,
        "hr_partida_utc": parse_hora(partida),
        "hr_chegada_utc": parse_hora(chegada),
        "partida_iso": parse_iso_utc(partida),
        "chegada_iso": parse_iso_utc(chegada),
        "equipamento": get_equip(equip),
        "assentos": int(assentos) if assentos and str(assentos).isdigit() else None,
        "tipo_operacao": get_tipo_operacao(tipo),
        "tipo_servico": tipo or None,
    }


def selecionar_e_normalizar(voos: Iterable[dict], aeroportos: set[str], data_iso: str) -> list[dict]:
    """Filtra pelos aeroportos configurados, descarta registros incompletos e normaliza."""
    resultado = []
    for f in voos:
        origem = (f.get("sg_icao_origem") or "").strip().upper()
        destino = (f.get("sg_icao_destino") or "").strip().upper()
        if origem not in aeroportos and destino not in aeroportos:
            continue
        empresa = (f.get("sg_empresa_icao") or "").strip()
        nr_voo = (f.get("nr_voo") or "").strip()
        if not (empresa and nr_voo and origem and destino):
            continue
        resultado.append(normalizar_voo(f, data_iso))
    return resultado


CHAVE_VOOS = ("data_referencia", "icao_empresa", "numero_voo", "icao_origem", "icao_destino", "etapa")


def deduplicar(registros: list[dict], chave: tuple[str, ...]) -> list[dict]:
    """Mantém a primeira ocorrência de cada chave composta."""
    vistos: set = set()
    resultado = []
    for r in registros:
        k = tuple(r.get(c) for c in chave)
        if k not in vistos:
            vistos.add(k)
            resultado.append(r)
    return resultado


# ── VRA (histórico) ───────────────────────────────────────────────────────────

# Nomes de coluna já sem acento e em minúsculas (ver normalizar_coluna).
COLUNAS_VRA = {
    "empresa": ("sigla icao empresa aerea",),
    "voo": ("numero voo",),
    "origem": ("sigla icao aeroporto origem",),
    "destino": ("sigla icao aeroporto destino",),
    "dt_ref": ("referencia",),
    "partida_prev": ("partida prevista",),
    "partida_real": ("partida real",),
    "chegada_prev": ("chegada prevista",),
    "chegada_real": ("chegada real",),
    "situacao": ("situacao voo",),
    "motivo": ("justificativa",),
}


def decodificar_vra(conteudo: bytes) -> str:
    """UTF-8 (com ou sem BOM) primeiro; latin-1 como fallback."""
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("latin-1", errors="replace")


def normalizar_coluna(nome: str) -> str:
    """Torna nomes de coluna comparáveis: corrige mojibake ('situaÃ§Ã£o'), remove
    BOM e acentos, minúsculas e espaços colapsados."""
    texto = (nome or "").lstrip("\ufeff").strip()
    if "Ã" in texto or "Â" in texto:
        try:
            texto = texto.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto.lower()).strip()


def mapear_colunas(fieldnames: Iterable[str] | None) -> dict[str, str]:
    """Mapeia nome lógico → nome real do cabeçalho. Calculado uma vez por arquivo."""
    por_norma = {normalizar_coluna(fn): fn for fn in (fieldnames or []) if fn}
    mapa = {}
    for logico, aliases in COLUNAS_VRA.items():
        for alias in aliases:
            if alias in por_norma:
                mapa[logico] = por_norma[alias]
                break
    return mapa


def obter(row: dict, mapa: dict[str, str], logico: str) -> str:
    real = mapa.get(logico)
    valor = row.get(real) if real else None
    return valor.strip() if isinstance(valor, str) else ""


CHAVE_VRA = (
    "ano_mes", "icao_empresa", "nr_voo", "icao_origem",
    "icao_destino", "dt_referencia", "partida_prevista",
)


def processar_linha_vra(row: dict, mapa: dict[str, str], ano_mes: str) -> dict:
    partida_prev = obter(row, mapa, "partida_prev")
    partida_real = obter(row, mapa, "partida_real")
    chegada_prev = obter(row, mapa, "chegada_prev")
    chegada_real = obter(row, mapa, "chegada_real")
    situacao = obter(row, mapa, "situacao")

    return {
        "ano_mes": ano_mes,
        "icao_empresa": obter(row, mapa, "empresa") or None,
        "nr_voo": normalizar_numero_voo(obter(row, mapa, "voo")) if obter(row, mapa, "voo") else None,
        "icao_origem": obter(row, mapa, "origem").upper() or None,
        "icao_destino": obter(row, mapa, "destino").upper() or None,
        "dt_referencia": parse_data(obter(row, mapa, "dt_ref")),
        "partida_prevista": parse_iso_utc(partida_prev),
        "chegada_prevista": parse_iso_utc(chegada_prev),
        "partida_real": parse_iso_utc(partida_real),
        "chegada_real": parse_iso_utc(chegada_real),
        "atraso_partida": diff_minutos(partida_prev, partida_real),
        "atraso_chegada": diff_minutos(chegada_prev, chegada_real),
        "situacao": situacao.lower() or None,
        "motivo_alteracao": obter(row, mapa, "motivo") or None,
    }


def deduplicar_vra(registros: list[dict]) -> list[dict]:
    """Em duplicatas da mesma chave, a última ocorrência prevalece."""
    unicos: dict = {}
    for r in registros:
        unicos[tuple(r.get(c) for c in CHAVE_VRA)] = r
    return list(unicos.values())
