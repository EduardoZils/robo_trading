"""Horário da bolsa americana (NYSE/Nasdaq) e identificação de ações tokenizadas.

Feito só com a biblioteca padrão: no Windows o Python não traz o banco de fusos horários,
então o horário de verão dos EUA é calculado aqui mesmo.

Pregão normal: segunda a sexta, 9h30 às 16h00 de Nova York, fora os feriados da bolsa.
Não considera os dias de pregão reduzido (fechamento às 13h00 na véspera de Natal e no
dia seguinte ao Dia de Ação de Graças): nesses dias o robô acha que a bolsa vai até 16h00.
"""
from datetime import date, datetime, time, timedelta, timezone

ABERTURA = time(9, 30)
FECHAMENTO = time(16, 0)

# Grupo de permissão que a Binance usa só nas ações tokenizadas (bStocks). Conferido em
# novembro/2026 nas 112 ações listadas, tanto na Binance real quanto na Demo.
GRUPO_ACOES = "TRD_GRP_261"
# Criptomoedas cujo nome termina em B (usadas só se a Binance não mandar os grupos de permissão)
CRIPTOS_TERMINADAS_EM_B = {"BNB", "DGB", "TRB", "CKB", "SHIB", "ARB"}


def eh_acao_tokenizada(simbolo_info):
    """Recebe o item do par vindo de /api/v3/exchangeInfo."""
    grupos = simbolo_info.get("permissionSets")
    if grupos:
        return any(GRUPO_ACOES in g for g in grupos)
    base = simbolo_info.get("baseAsset", "")
    return len(base) >= 3 and base.endswith("B") and base not in CRIPTOS_TERMINADAS_EM_B


# ---------- calendário ----------
def _enesimo(ano, mes, dia_semana, n):
    """n-ésimo dia da semana do mês (segunda=0). n=-1 é o último."""
    if n > 0:
        d = date(ano, mes, 1)
        d += timedelta(days=(dia_semana - d.weekday()) % 7)
        return d + timedelta(weeks=n - 1)
    d = date(ano + (mes == 12), mes % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - dia_semana) % 7)


def _pascoa(ano):
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def _observado(d):
    """Feriado no sábado vale na sexta; no domingo, na segunda."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def feriados(ano):
    f = {
        _enesimo(ano, 1, 0, 3),               # Martin Luther King Jr.
        _enesimo(ano, 2, 0, 3),               # Presidents' Day
        _pascoa(ano) - timedelta(days=2),     # Sexta-feira Santa
        _enesimo(ano, 5, 0, -1),              # Memorial Day
        _observado(date(ano, 6, 19)),         # Juneteenth
        _observado(date(ano, 7, 4)),          # Independência
        _enesimo(ano, 9, 0, 1),               # Labor Day
        _enesimo(ano, 11, 3, 4),              # Ação de Graças
        _observado(date(ano, 12, 25)),        # Natal
    }
    ano_novo = date(ano, 1, 1)
    if ano_novo.weekday() != 5:               # no sábado a bolsa não fecha na sexta anterior
        f.add(_observado(ano_novo))
    return f


# ---------- fuso de Nova York ----------
def _horario_de_verao(utc):
    """Horário de verão dos EUA: do 2º domingo de março (2h local) ao 1º domingo de novembro (2h local)."""
    inicio = datetime.combine(_enesimo(utc.year, 3, 6, 2), time(7), timezone.utc)
    fim = datetime.combine(_enesimo(utc.year, 11, 6, 1), time(6), timezone.utc)
    return inicio <= utc < fim


def hora_nova_york(utc):
    """Converte um datetime UTC para o horário local de Nova York (sem fuso no objeto)."""
    deslocamento = 4 if _horario_de_verao(utc) else 5
    return (utc - timedelta(hours=deslocamento)).replace(tzinfo=None)


def _para_utc(local_ny):
    for deslocamento in (4, 5):
        utc = (local_ny + timedelta(hours=deslocamento)).replace(tzinfo=timezone.utc)
        if hora_nova_york(utc) == local_ny:
            return utc
    return (local_ny + timedelta(hours=5)).replace(tzinfo=timezone.utc)


def _dia_de_pregao(d):
    return d.weekday() < 5 and d not in feriados(d.year)


def bolsa_aberta(utc=None):
    utc = utc or datetime.now(timezone.utc)
    local = hora_nova_york(utc)
    return _dia_de_pregao(local.date()) and ABERTURA <= local.time() < FECHAMENTO


def bolsa_aberta_ms(ms):
    return bolsa_aberta(datetime.fromtimestamp(ms / 1000, timezone.utc))


def situacao_bolsa(utc=None):
    """{'aberta': bool, 'muda_em': ISO UTC do próximo fechamento (se aberta) ou da próxima abertura}."""
    utc = utc or datetime.now(timezone.utc)
    local = hora_nova_york(utc)
    if bolsa_aberta(utc):
        muda = _para_utc(datetime.combine(local.date(), FECHAMENTO))
        return {"aberta": True, "muda_em": muda.isoformat(timespec="seconds")}
    d = local.date()
    if local.time() >= ABERTURA:
        d += timedelta(days=1)
    while not _dia_de_pregao(d):
        d += timedelta(days=1)
    muda = _para_utc(datetime.combine(d, ABERTURA))
    return {"aberta": False, "muda_em": muda.isoformat(timespec="seconds")}
