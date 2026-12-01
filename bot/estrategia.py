"""Estratégia de tendência: cruzamento de médias móveis com filtros de RSI e de tendência.

- COMPRA quando a média rápida cruza para cima da lenta, o RSI não está sobrecomprado e
  (com o filtro de tendência ligado) o preço está acima da média longa, de 200 velas.
- VENDA quando a média rápida cruza para baixo da lenta. Os filtros nunca bloqueiam a venda.
Usa só velas FECHADAS, para não reagir a movimentos que ainda podem se desfazer.
"""
from .indicadores import media_movel_exponencial, rsi


def sinal(fechamentos, cfg_estrategia):
    rapida_p = cfg_estrategia["media_rapida"]
    lenta_p = cfg_estrategia["media_lenta"]
    if len(fechamentos) < lenta_p + 2:
        return "AGUARDAR", {"motivo": "histórico insuficiente"}

    rapida = media_movel_exponencial(fechamentos, rapida_p)
    lenta = media_movel_exponencial(fechamentos, lenta_p)
    # Alinha as duas séries pelo final
    n = min(len(rapida), len(lenta))
    rapida, lenta = rapida[-n:], lenta[-n:]
    valor_rsi = rsi(fechamentos, cfg_estrategia["rsi_periodo"])

    antes = rapida[-2] - lenta[-2]
    agora = rapida[-1] - lenta[-1]
    # Confirmação (opcional): o cruzamento de alta precisa ter acontecido N velas atrás e a média
    # rápida ter continuado acima da lenta desde então. Filtra cruzamentos que se desfazem logo.
    confirmacao = int(cfg_estrategia.get("velas_confirmacao", 0))
    if confirmacao > 0:
        dif = [r - l for r, l in zip(rapida, lenta)]
        if len(dif) < confirmacao + 2:
            return "AGUARDAR", {"motivo": "histórico insuficiente"}
        cruzou_alta = dif[-2 - confirmacao] <= 0 < dif[-1 - confirmacao] and all(d > 0 for d in dif[-confirmacao:])
    else:
        cruzou_alta = antes <= 0 < agora
    info = {"media_rapida": round(rapida[-1], 6), "media_lenta": round(lenta[-1], 6),
            "rsi": round(valor_rsi, 2) if valor_rsi is not None else None}

    # Filtro de tendência: média longa (ex.: 200 velas de 15 min, cerca de 2 dias)
    filtro = cfg_estrategia.get("filtro_tendencia", False)
    longa_p = cfg_estrategia.get("media_tendencia", 200)
    if filtro:
        info["periodo_media_longa"] = longa_p
        longa = media_movel_exponencial(fechamentos, longa_p)
        if longa:
            info["media_longa"] = round(longa[-1], 6)

    if cruzou_alta:
        if filtro and "media_longa" not in info:
            info["motivo"] = f"cruzamento de alta, mas histórico insuficiente para a média de {longa_p}"
            return "AGUARDAR", info
        if filtro and fechamentos[-1] <= info["media_longa"]:
            info["motivo"] = f"cruzamento de alta, mas preço abaixo da média de {longa_p}"
            return "AGUARDAR", info
        if valor_rsi is not None and valor_rsi >= cfg_estrategia["rsi_maximo_para_comprar"]:
            info["motivo"] = "cruzamento de alta, mas RSI sobrecomprado"
            return "AGUARDAR", info
        info["motivo"] = "cruzamento de alta" + (f" confirmado por {confirmacao} vela(s)" if confirmacao else "")
        return "COMPRAR", info
    if antes >= 0 > agora:
        info["motivo"] = "cruzamento de baixa"
        return "VENDER", info
    info["motivo"] = "sem cruzamento"
    return "AGUARDAR", info
