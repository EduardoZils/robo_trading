"""Liga o robô. Uso:  python iniciar_robo.py"""
import logging
import sys
import time
from logging.handlers import RotatingFileHandler

from bot.armazenamento import Banco
from bot.config import RAIZ, URL_PRODUCAO, carregar_chaves, carregar_config, problemas_da_chave_producao
from bot.corretoras import CorretoraBinance, CorretoraPapel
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


def aguardar_binance(exchange, banco, pares_padrao, com_conta):
    """Na largada, espera a Binance responder em vez de fechar o programa.
    Pares que não existem são retirados da lista com um aviso."""
    log = logging.getLogger("robo")
    tentativa = 0
    while True:
        try:
            if com_conta:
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


def conferir_producao(exchange, log):
    """Antes de operar dinheiro real: a chave não pode sacar nem transferir, e precisa negociar Spot."""
    log.warning("=" * 78)
    log.warning("MODO PRODUÇÃO: o robô vai comprar e vender com DINHEIRO DE VERDADE na sua conta da Binance.")
    log.warning("Para parar: Ctrl+C ou crie o arquivo PARAR. Ao parar, as posições abertas continuam abertas.")
    log.warning("=" * 78)
    exchange.sincronizar_relogio()
    problemas = problemas_da_chave_producao(exchange.restricoes_da_chave())
    if problemas:
        raise SystemExit("Por segurança, o robô NÃO vai ligar em produção: " + "; ".join(problemas) +
                         ". Ajuste a chave em binance.com → Gerenciamento de API e ligue de novo.")
    log.warning("Chave da conta real conferida: sem saque, sem transferências e com negociação Spot.")


def main():
    configurar_log()
    cfg = carregar_config()
    modo = cfg["modo"]
    log = logging.getLogger("robo")
    if modo == "producao":
        api_key, secret = carregar_chaves(modo="producao")
        if not api_key or not secret:
            raise SystemExit("O modo produção precisa das chaves da sua conta real. Cadastre-as no painel, "
                             "em Configurações → Geral → Chaves de API.")
        exchange = BinanceDemo(URL_PRODUCAO, api_key, secret)
        conferir_producao(exchange, log)
    elif modo == "demo":
        api_key, secret = carregar_chaves(modo="demo")
        if not api_key or not secret:
            raise SystemExit("O modo demo precisa das chaves da conta Demo. Cadastre-as no painel, em "
                             "Configurações → Geral → Chaves de API (ou copie chaves.env.exemplo para chaves.env).")
        exchange = BinanceDemo(cfg["url_api"], api_key, secret)
    elif cfg["fonte_precos_no_modo_papel"] == "producao":
        # Só preços públicos da produção: sem chaves, sem acesso à conta, sem ordens.
        exchange = BinanceDemo(URL_PRODUCAO, somente_leitura=True)
        log.info("Modo papel com preços da Binance PRODUÇÃO (somente leitura, sem chaves, sem ordens).")
    else:
        exchange = BinanceDemo(cfg["url_api"], somente_leitura=True)
        log.info("Modo papel com preços da Binance Demo.")
    banco = Banco(RAIZ / "dados" / f"robo_{modo}.db")
    com_conta = modo in ("demo", "producao")

    try:
        aguardar_binance(exchange, banco, cfg["pares"], com_conta)
        if com_conta:
            corretora = CorretoraBinance(exchange, modo)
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
