"""Leitura e validação da configuração."""
import json
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

# Única URL aceita para envio de ordens nesta versão: a conta Demo.
URL_DEMO = "https://demo-api.binance.com"
# Produção: usada SOMENTE para ler preços públicos no modo papel. Nunca recebe chaves nem ordens.
URL_PRODUCAO = "https://api.binance.com"


def carregar_config(caminho=None):
    caminho = Path(caminho) if caminho else RAIZ / "config.json"
    with open(caminho, encoding="utf-8") as f:
        cfg = json.load(f)

    if cfg["modo"] not in ("papel", "demo"):
        raise ValueError('O campo "modo" deve ser "papel" ou "demo".')

    # Trava de segurança: esta versão nunca fala com a conta real.
    if cfg["url_api"].rstrip("/") != URL_DEMO:
        raise ValueError(
            f"Por segurança, este robô só opera na conta Demo ({URL_DEMO}). "
            "Altere url_api de volta para esse endereço."
        )

    fonte = cfg.setdefault("fonte_precos_no_modo_papel", "demo")
    if fonte not in ("demo", "producao"):
        raise ValueError('fonte_precos_no_modo_papel deve ser "demo" ou "producao".')

    r = cfg["risco"]
    if not 0 < r["percentual_do_saldo_por_operacao"] <= 50:
        raise ValueError("percentual_do_saldo_por_operacao deve ficar entre 0 e 50.")
    if r["stop_loss_percentual"] <= 0:
        raise ValueError("stop_loss_percentual precisa ser maior que zero.")
    validar_ajustes({}, cfg)  # confere os valores iniciais do filtro de tendência
    return cfg


# Regras que podem ser trocadas pelo painel, sem religar o robô. O valor do config.json é só o
# ponto de partida: depois de salvar no painel, vale o que está no banco de dados.
MEDIA_TENDENCIA_MIN, MEDIA_TENDENCIA_MAX = 50, 500
POSICOES_MIN, POSICOES_MAX = 1, 10
INTERVALOS = ("15m", "30m", "1h", "4h")

# Ajustes que definem a estratégia. Cada carteira da comparação tem os seus; os demais
# (filtro de tendência, horário da bolsa, máximo de posições) são copiados do robô principal.
AJUSTES_DE_ESTRATEGIA = ("intervalo_vela", "rsi_maximo_para_comprar", "velas_confirmacao",
                         "stop_loss_percentual", "take_profit_percentual",
                         "protecao_ganho_percentual", "protecao_ganho_piso_percentual")

# Ajustes que cada carteira da comparação guarda para si (não são copiados do robô principal).
# O filtro de mercado fica aqui, mas fora das estratégias prontas: escolher uma estratégia no painel não mexe nele.
AJUSTES_DA_CARTEIRA = AJUSTES_DE_ESTRATEGIA + ("filtro_mercado",)

# Filtro de mercado: só deixa comprar quando o mercado de cripto como um todo está em alta.
FILTROS_MERCADO = {
    "desligado": "Desligado",
    "btc_4h_200": "BTC acima da média de 200 velas de 4 horas (uns 33 dias)",
    "maioria_50d": "Mais da metade dos pares acima da média de 50 dias",
}

# chave -> (mínimo, máximo, nome para as mensagens)
_FAIXAS = {
    "media_tendencia": (MEDIA_TENDENCIA_MIN, MEDIA_TENDENCIA_MAX, "O número de velas da média de tendência"),
    "maximo_posicoes_abertas": (POSICOES_MIN, POSICOES_MAX, "O máximo de posições abertas"),
    "rsi_maximo_para_comprar": (30, 100, "O RSI máximo para comprar"),
    "velas_confirmacao": (0, 3, "O número de velas de confirmação"),
    "stop_loss_percentual": (0.5, 20, "O stop-loss"),
    "take_profit_percentual": (0.5, 50, "O take-profit"),
    "protecao_ganho_percentual": (0, 20, "O gatilho da proteção de ganho"),
    "protecao_ganho_piso_percentual": (0, 10, "O piso da proteção de ganho"),
}


def ajustes_padrao(cfg):
    e, r = cfg["estrategia"], cfg["risco"]
    return {
        "filtro_tendencia": bool(e.get("filtro_tendencia", True)),
        "media_tendencia": int(e.get("media_tendencia", 200)),
        "acoes_somente_no_horario_da_bolsa": bool(e.get("acoes_somente_no_horario_da_bolsa", True)),
        "maximo_posicoes_abertas": int(r.get("maximo_posicoes_abertas", 2)),
        "intervalo_vela": str(cfg["intervalo_vela"]),
        "rsi_maximo_para_comprar": int(e.get("rsi_maximo_para_comprar", 70)),
        "velas_confirmacao": int(e.get("velas_confirmacao", 0)),
        "stop_loss_percentual": float(r["stop_loss_percentual"]),
        "take_profit_percentual": float(r["take_profit_percentual"]),
        "protecao_ganho_percentual": float(r.get("protecao_ganho_percentual") or 0),
        "protecao_ganho_piso_percentual": float(r.get("protecao_ganho_piso_percentual", 0.2)),
        "filtro_mercado": str(e.get("filtro_mercado", "desligado")),
    }


def validar_ajustes(novos, cfg):
    """Confere os ajustes vindos do painel. Devolve o dicionário limpo ou levanta ValueError."""
    if not isinstance(novos, dict):
        raise ValueError("pedido inválido")
    base = ajustes_padrao(cfg)
    limpo = {}
    for chave, padrao in base.items():
        v = novos.get(chave, padrao)
        nome = _FAIXAS.get(chave, (0, 0, chave))[2]
        if isinstance(padrao, bool):
            if not isinstance(v, bool):
                raise ValueError(f"{chave} deve ser verdadeiro ou falso.")
        elif chave == "filtro_mercado":
            if v not in FILTROS_MERCADO:
                raise ValueError(f"Filtro de mercado inválido. Use um destes: {', '.join(FILTROS_MERCADO)}.")
        elif isinstance(padrao, str):
            permitidos = INTERVALOS + ((cfg["intervalo_vela"],) if cfg["intervalo_vela"] not in INTERVALOS else ())
            if v not in permitidos:
                raise ValueError(f"Tamanho de vela inválido. Use um destes: {', '.join(permitidos)}.")
        elif isinstance(padrao, int):
            if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
                v = None  # True/False ou 2.5 não valem como número inteiro
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError(f"{nome} precisa ser um número inteiro.") from None
        else:
            try:
                if isinstance(v, bool):
                    raise TypeError
                v = round(float(v), 2)
            except (TypeError, ValueError):
                raise ValueError(f"{nome} precisa ser um número.") from None
            if v != v or v in (float("inf"), float("-inf")):
                raise ValueError(f"{nome} precisa ser um número.")
        limpo[chave] = v
    p = limpo["maximo_posicoes_abertas"]
    if not POSICOES_MIN <= p <= POSICOES_MAX:
        raise ValueError(f"O máximo de posições abertas deve ficar entre {POSICOES_MIN} e {POSICOES_MAX}.")
    m = limpo["media_tendencia"]
    if not MEDIA_TENDENCIA_MIN <= m <= MEDIA_TENDENCIA_MAX:
        raise ValueError(f"A média de tendência deve ter entre {MEDIA_TENDENCIA_MIN} e "
                         f"{MEDIA_TENDENCIA_MAX} velas.")
    if m <= cfg["estrategia"]["media_lenta"]:
        raise ValueError("A média de tendência precisa ser mais longa que a média lenta "
                         f"({cfg['estrategia']['media_lenta']} velas).")
    for chave, (minimo, maximo, nome) in _FAIXAS.items():
        if chave in ("media_tendencia", "maximo_posicoes_abertas"):
            continue
        if not minimo <= limpo[chave] <= maximo:
            unidade = "%" if chave.endswith("percentual") else ""
            fmt = lambda x: f"{x:g}".replace(".", ",") + unidade
            raise ValueError(f"{nome} deve ficar entre {fmt(minimo)} e {fmt(maximo)}.")
    gatilho, piso = limpo["protecao_ganho_percentual"], limpo["protecao_ganho_piso_percentual"]
    if gatilho and piso >= gatilho:
        raise ValueError("Na proteção de ganho, o ponto de venda precisa ser menor que a alta que liga a proteção.")
    if gatilho and gatilho >= limpo["take_profit_percentual"]:
        raise ValueError("A proteção de ganho precisa ligar antes do take-profit (um número menor que ele).")
    return limpo


def carregar_chaves(caminho=None):
    caminho = Path(caminho) if caminho else RAIZ / "chaves.env"
    chaves = {}
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                chaves[k.strip()] = v.strip()
    api_key = os.environ.get("BINANCE_API_KEY") or chaves.get("BINANCE_API_KEY", "")
    secret = os.environ.get("BINANCE_API_SECRET") or chaves.get("BINANCE_API_SECRET", "")
    return api_key, secret
