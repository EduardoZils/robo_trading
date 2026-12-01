"""Duas formas de executar ordens com a mesma interface:

- CorretoraPapel:   simula as ordens no seu computador, com preços reais.
- CorretoraBinance: envia as ordens de verdade para a Binance: a conta Demo (modo "demo") ou a
                    conta real (modo "producao", dinheiro de verdade).
"""
from .exchange import ErroBinance, arredondar_para_baixo


class CorretoraPapel:
    modo = "papel"

    def __init__(self, exchange, banco, saldo_inicial, taxa_percentual):
        self.ex = exchange
        self.banco = banco
        self.taxa = taxa_percentual / 100
        if self.banco.obter("saldo_papel_usdt") is None:
            self.banco.definir("saldo_papel_usdt", saldo_inicial)

    def saldo_usdt(self):
        return float(self.banco.obter("saldo_papel_usdt"))

    def comprar(self, par, valor_usdt):
        saldo = self.saldo_usdt()
        if valor_usdt > saldo:
            raise ErroBinance("Saldo simulado insuficiente.")
        preco = self.ex.preco_atual(par)
        regras = self.ex.regras(par)
        qtd = arredondar_para_baixo((valor_usdt / preco) * (1 - self.taxa), regras["passo_qtd"])
        self.banco.definir("saldo_papel_usdt", saldo - valor_usdt)
        return {"id_ordem": "papel", "quantidade": qtd, "valor_usdt": valor_usdt,
                "preco_medio": preco, "status": "FILLED"}

    def vender(self, par, quantidade):
        preco = self.ex.preco_atual(par)
        bruto = quantidade * preco
        liquido = bruto * (1 - self.taxa)
        self.banco.definir("saldo_papel_usdt", self.saldo_usdt() + liquido)
        return {"id_ordem": "papel", "quantidade": quantidade, "valor_usdt": liquido,
                "preco_medio": preco, "status": "FILLED"}


class CorretoraBinance:
    def __init__(self, exchange, modo="demo"):
        if modo not in ("demo", "producao"):
            raise ValueError("CorretoraBinance só opera nos modos demo e producao.")
        self.modo = modo
        self.ex = exchange
        self.ex.sincronizar_relogio()

    def saldo_usdt(self):
        return self.ex.saldos().get("USDT", 0.0)

    def comprar(self, par, valor_usdt):
        r = self.ex.comprar_a_mercado(par, valor_usdt)
        # A taxa costuma ser cobrada no próprio ativo comprado: guardamos a quantidade líquida.
        r["quantidade"] = max(r["quantidade"] - r.get("taxa_no_ativo", 0.0), 0.0)
        return r

    def vender(self, par, quantidade):
        base = self.ex.regras(par)["ativo_base"]
        livre = self.ex.saldos().get(base, 0.0)
        return self.ex.vender_a_mercado(par, min(quantidade, livre))


# Nome antigo, mantido para quem já usava
CorretoraDemo = CorretoraBinance
