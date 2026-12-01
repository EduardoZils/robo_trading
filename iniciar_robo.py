"""Liga o robô. Uso:  python iniciar_robo.py"""
import logging
import sys
import time
from logging.handlers import RotatingFileHandler

from bot.armazenamento import Banco
from bot.config import RAIZ, URL_PRODUCAO, carregar_chaves, carregar_config
from bot.corretoras import CorretoraDemo, CorretoraPapel
from bot.exchange import BinanceDemo, ErroBinance, ErroServidorIndisponivel
from bot.motor import Robo


def configurar_log():
    (RAIZ / "dados").mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%d/%m %H:%M:%S")
    raiz = logging.getLogger()
    raiz.setLevel(logging.INFO)
    tela = logging.StreamHandler(sys.stdout)
    tela.setFormatter(fmt)
    arquivo = RotatingFileHandler(RAIZ / "dados" / "robo.log", maxBytes=2_000_000,
                                  backupCount=3, encoding="utf-8")
    arquivo.setFormatter(fmt)
    raiz.addHandler(tela)
    raiz.addHandler(arquivo)


def aguardar_binance(exchange, banco, pares_padrao, modo_demo):
    """Na largada, espera a Binance responder em vez de fechar o programa.
    Pares que não existem são retirados da lista com um aviso."""
    log = logging.getLogger("robo")
    tentativa = 0
    while True:
        try:
            if modo_demo:
                exchange.sincronizar_relogio()
            validos = []
            for par in banco.pares(pares_padrao):
                try:
                    exchange.regras(par)
                    validos.append(par)
                except ErroServidorIndisponivel:
                    raise
                except ErroBinance as e:
                    if "Falha de conexão" in str(e):
                        raise
                    log.warning("%s não está disponível nesta fonte de preços e foi retirado da lista (%s).",
                                par, str(e)[:120])
            banco.definir_pares(validos)
            if tentativa:
                log.info("Binance respondeu. Iniciando o robô.")
            return
        except ErroServidorIndisponivel as e:
            motivo = str(e)
        except ErroBinance as e:
            if "Falha de conexão" not in str(e):
                raise
            motivo = str(e)
        tentativa += 1
        log.warning("Binance não respondeu (%s). Tentando de novo em 60 s... (tentativa %d)",
                    motivo, tentativa)
        time.sleep(60)


def main():
    configurar_log()
    cfg = carregar_config()
    api_key, secret = carregar_chaves()
    modo_demo = cfg["modo"] == "demo"
    log = logging.getLogger("robo")
    if not modo_demo and cfg["fonte_precos_no_modo_papel"] == "producao":
        # Só preços públicos da produção: sem chaves, sem acesso à conta, sem ordens.
        exchange = BinanceDemo(URL_PRODUCAO, somente_leitura=True)
        log.info("Modo papel com preços da Binance PRODUÇÃO (somente leitura, sem chaves, sem ordens).")
    else:
        exchange = BinanceDemo(cfg["url_api"], api_key, secret)
        if not modo_demo:
            log.info("Modo papel com preços da Binance Demo.")
    banco = Banco(RAIZ / "dados" / f"robo_{cfg['modo']}.db")

    if modo_demo and (not api_key or not secret):
        raise SystemExit("Modo demo precisa das chaves. Copie chaves.env.exemplo para chaves.env e preencha.")

    try:
        aguardar_binance(exchange, banco, cfg["pares"], modo_demo)
        if modo_demo:
            corretora = CorretoraDemo(exchange)
        else:
            corretora = CorretoraPapel(exchange, banco, cfg["papel"]["saldo_inicial_usdt"],
                                       cfg["papel"]["taxa_percentual"])
        Robo(cfg, exchange, corretora, banco, RAIZ / "PARAR").rodar()
    except KeyboardInterrupt:
        logging.getLogger("robo").info("Robô encerrado pelo usuário.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        print(f"\n{e}")
        input("\nPressione Enter para fechar...")
    except Exception:
        # Mostra o erro e mantém a janela aberta, para dar tempo de ler e copiar
        logging.getLogger("robo").exception("O robô parou por um erro inesperado:")
        input("\nO robô parou. O erro acima também foi salvo em dados/robo.log. Pressione Enter para fechar...")
