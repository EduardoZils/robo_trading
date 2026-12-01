"""Indicadores técnicos simples, sem bibliotecas externas."""


def media_movel_exponencial(valores, periodo):
    if len(valores) < periodo:
        return []
    k = 2 / (periodo + 1)
    ema = [sum(valores[:periodo]) / periodo]
    for v in valores[periodo:]:
        ema.append(v * k + ema[-1] * (1 - k))
    # Alinha com o fim da série: ema[i] corresponde a valores[periodo-1+i]
    return ema


def rsi(valores, periodo=14):
    """RSI de Wilder. Retorna o valor mais recente ou None se faltar histórico."""
    if len(valores) <= periodo:
        return None
    ganhos, perdas = 0.0, 0.0
    for i in range(1, periodo + 1):
        d = valores[i] - valores[i - 1]
        ganhos += max(d, 0)
        perdas += max(-d, 0)
    media_g, media_p = ganhos / periodo, perdas / periodo
    for i in range(periodo + 1, len(valores)):
        d = valores[i] - valores[i - 1]
        media_g = (media_g * (periodo - 1) + max(d, 0)) / periodo
        media_p = (media_p * (periodo - 1) + max(-d, 0)) / periodo
    if media_p == 0:
        return 100.0
    rs = media_g / media_p
    return 100 - 100 / (1 + rs)
