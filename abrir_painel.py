"""Abre o painel no navegador. Uso:  python abrir_painel.py"""
from bot.armazenamento import Banco
from bot.config import RAIZ, URL_PRODUCAO, carregar_config
from bot.exchange import BinanceDemo
from bot.painel import servir

if __name__ == "__main__":
    cfg = carregar_config()
    (RAIZ / "dados").mkdir(exist_ok=True)
    banco = Banco(RAIZ / "dados" / f"robo_{cfg['modo']}.db")
    # O painel só consulta a lista de pares: conexão sempre somente leitura, sem chaves.
    usa_producao = cfg["modo"] == "producao" or (cfg["modo"] == "papel" and cfg["fonte_precos_no_modo_papel"] == "producao")
    exchange = BinanceDemo(URL_PRODUCAO if usa_producao else cfg["url_api"], somente_leitura=True)
    try:
        servir(banco, cfg["modo"], cfg["painel"]["porta"], cfg["pares"], cfg["intervalo_vela"], exchange, cfg)
    except KeyboardInterrupt:
        pass
