"""Filtro de mercado: olha o mercado de cripto como um todo e diz se o robô pode abrir compras novas.

Em queda geral, quase todas as moedas caem juntas e os sinais de compra viram prejuízo. Com o filtro
ligado, o robô não compra enquanto o mercado estiver em queda. Vendas (stop, take, cruzamento) continuam
normais. Ações tokenizadas não são afetadas: elas seguem a bolsa americana, não o mercado de cripto.
"""
import time

from .indicadores import media_movel_exponencial

# A resposta é guardada por 15 minutos: as velas de 4 horas e de 1 dia mudam devagar.
VALIDADE_S = 15 * 60
# Depois de uma falha na consulta, tenta de novo em 1 minuto
NOVA_TENTATIVA_S = 60


def _fechamentos(ex, par, intervalo, limite):
    agora_ms = int(time.time() * 1000)
    return [v["fecha"] for v in ex.velas(par, intervalo, limite=limite) if v["fechamento_ms"] < agora_ms]


def _fmt(x, casas=2):
    return f"{x:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def avaliar(ex, filtro, pares_cripto):
    """Devolve {"liberado": bool, "detalhe": texto}. Levanta exceção se não conseguir consultar."""
    if filtro == "btc_4h_200":
        c = _fechamentos(ex, "BTCUSDT", "4h", 1000)
        media = media_movel_exponencial(c, 200)
        if not media:
            raise RuntimeError("histórico de BTC em velas de 4 horas curto demais")
        dif = (c[-1] / media[-1] - 1) * 100
        liberado = c[-1] > media[-1]
        return {"liberado": liberado,
                "detalhe": f"BTC a {_fmt(c[-1], 0)} está {_fmt(abs(dif), 1)}% "
                           f"{'acima' if liberado else 'abaixo'} da média de 200 velas de 4 horas ({_fmt(media[-1], 0)})"}
    if filtro == "maioria_50d":
        if not pares_cripto:
            return {"liberado": True, "detalhe": "nenhum par de cripto na lista para medir o mercado"}
        acima, medidos = [], 0
        for par in pares_cripto:
            c = _fechamentos(ex, par, "1d", 300)
            media = media_movel_exponencial(c, 50)
            if not media:
                continue  # moeda nova demais para ter 50 dias de histórico
            medidos += 1
            if c[-1] > media[-1]:
                acima.append(par[:-4] if par.endswith("USDT") else par)
        if not medidos:
            return {"liberado": True, "detalhe": "nenhum par com 50 dias de histórico para medir o mercado"}
        liberado = len(acima) * 2 > medidos
        return {"liberado": liberado,
                "detalhe": f"{len(acima)} de {medidos} pares acima da média de 50 dias"
                           + (f" ({', '.join(acima)})" if acima else "")}
    raise ValueError(f"filtro de mercado desconhecido: {filtro}")
