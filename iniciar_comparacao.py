"""Liga a comparação ao vivo de estratégias (só no papel). Uso:  python iniciar_comparacao.py

Roda separada do robô principal: não mexe no saldo, nas posições nem nas operações dele.
Usa a mesma lista de pares e as mesmas regras salvas no painel. Para parar: crie o arquivo PARAR_COMPARACAO.
"""
import logging
import sys
from logging.handlers import RotatingFileHandler

from bot.comparacao import PASTA, Comparacao, FiltroVariante
from bot.config import RAIZ, URL_PRODUCAO, carregar_config
from bot.exchange import BinanceDemo


def configurar_log():
    PASTA.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s [%(variante)s] %(message)s", "%d/%m %H:%M:%S")
    filtro = FiltroVariante()
    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    tela = logging.StreamHandler(sys.stdout)
    arquivo = RotatingFileHandler(PASTA / "comparacao.log", maxBytes=3_000_000, backupCount=3, encoding="utf-8")
    for h in (tela, arquivo):
        h.setFormatter(fmt)
        h.addFilter(filtro)
        raiz.addHandler(h)


def main():
    configurar_log()
    cfg = carregar_config()
    # Sempre preços públicos da Binance produção, sem chaves: esta conexão não consegue enviar ordens.
    exchange = BinanceDemo(URL_PRODUCAO, somente_leitura=True)
    banco_principal = RAIZ / "dados" / f"robo_{cfg['modo']}.db"
    try:
        Comparacao(cfg, exchange, banco_principal).rodar(RAIZ / "PARAR_COMPARACAO")
    except KeyboardInterrupt:
        logging.getLogger("robo").info("Comparação encerrada pelo usuário.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.getLogger("robo").exception("A comparação parou por um erro inesperado:")
        input("\nA comparação parou. O erro acima também foi salvo em dados/comparacao/comparacao.log. "
              "Pressione Enter para fechar...")
