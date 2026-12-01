"""Comparação ao vivo de estratégias, só no papel.

Várias carteiras simuladas rodam lado a lado, com os mesmos preços reais, a mesma lista de pares e
as mesmas regras do painel. Cada uma muda um único ponto da estratégia. Nenhuma envia ordens:
todas usam a CorretoraPapel, com saldo e operações guardados em dados/comparacao/<variante>.db.
"""
import copy
import json
import logging
import sqlite3
import time

from .armazenamento import Banco
from .config import AJUSTES_DA_CARTEIRA, AJUSTES_DE_ESTRATEGIA, RAIZ, ajustes_padrao
from .corretoras import CorretoraPapel
from .motor import Robo, intervalo_em_ms

PASTA = RAIZ / "dados" / "comparacao"
SALDO_INICIAL = 1000.0

# Todas as estratégias prontas. Aparecem no painel (Configurações) para usar no robô principal.
ESTRATEGIAS = [
    {"id": "atual", "nome": "Regra original",
     "descricao": "As regras do início: velas de 15 minutos, RSI máximo 70, stop-loss de 2% e take-profit de 4%. "
                  "Serve de referência para as outras."},
    {"id": "combo_1h", "nome": "1h + RSI 60 + stop 4% / take 8%",
     "descricao": "Velas de 1 hora, não compra com RSI 60 ou mais, stop-loss de 4% e take-profit de 8%. "
                  "Opera bem menos (menos taxas). Foi a melhor combinação na conta com os 90 dias até 21/11/2026.",
     "intervalo_vela": "1h", "estrategia": {"rsi_maximo_para_comprar": 60},
     "risco": {"stop_loss_percentual": 4.0, "take_profit_percentual": 8.0}},
    {"id": "protecao", "nome": "Proteção de ganho",
     "descricao": "Depois de subir 1,5%, vende se o preço voltar para +0,2% (não deixa virar prejuízo).",
     "risco": {"protecao_ganho_percentual": 1.5, "protecao_ganho_piso_percentual": 0.2}},
    {"id": "vela_1h", "nome": "Velas de 1 hora",
     "descricao": "As regras originais, mas com velas de 1 hora no lugar de 15 minutos.",
     "intervalo_vela": "1h"},
    {"id": "rsi_60", "nome": "RSI máximo 60",
     "descricao": "Não compra quando o RSI está em 60 ou mais (na regra original o limite é 70).",
     "estrategia": {"rsi_maximo_para_comprar": 60}},
    {"id": "confirmacao", "nome": "Confirmação de 2 velas",
     "descricao": "Só compra se a média rápida continuar acima da lenta na vela seguinte ao cruzamento. "
                  "Saiu da comparação ao vivo em 21/11/2026: foi a pior na conta com os últimos 90 dias.",
     "estrategia": {"velas_confirmacao": 1}},
]

# Carteiras da comparação ao vivo, nesta ordem (a ordem define a cor de cada uma no painel)
VARIANTES = [e for e in ESTRATEGIAS if e["id"] in ("atual", "combo_1h", "protecao", "vela_1h", "rsi_60")]


def cfg_da_variante(cfg, variante):
    c = copy.deepcopy(cfg)
    c["modo"] = "papel"
    c["estrategia"].update(variante.get("estrategia", {}))
    c["risco"].update(variante.get("risco", {}))
    if "intervalo_vela" in variante:
        c["intervalo_vela"] = variante["intervalo_vela"]
    return c


def estrategias_prontas(cfg):
    """Estratégias prontas com os valores que cada uma usa, para o painel preencher as configurações."""
    ids_comparacao = {v["id"] for v in VARIANTES}
    saida = []
    for e in ESTRATEGIAS:
        valores = ajustes_padrao(cfg_da_variante(cfg, e))
        saida.append({"id": e["id"], "nome": e["nome"], "descricao": e["descricao"],
                      "na_comparacao": e["id"] in ids_comparacao,
                      "valores": {k: valores[k] for k in AJUSTES_DE_ESTRATEGIA}})
    return saida


def caminho_banco(variante_id, pasta=None):
    return (pasta or PASTA) / f"{variante_id}.db"


class ExchangeCompartilhada:
    """Embrulha a conexão com a Binance para as carteiras dividirem as mesmas consultas:
    num mesmo ciclo, os preços e as velas são buscados uma vez só para todas."""

    def __init__(self, ex, validade_precos_s=5, validade_velas_s=30):
        self.ex = ex
        self.validade_precos_s = validade_precos_s
        self.validade_velas_s = validade_velas_s
        self._precos, self._precos_em = {}, {}
        self._velas = {}

    def precos_atuais(self, pares):
        agora = time.time()
        faltam = [p for p in pares if agora - self._precos_em.get(p, 0) > self.validade_precos_s]
        if faltam:
            novos = self.ex.precos_atuais(faltam)
            for p, v in novos.items():
                self._precos[p], self._precos_em[p] = v, agora
        return {p: self._precos[p] for p in pares if p in self._precos}

    def preco_atual(self, par):
        if time.time() - self._precos_em.get(par, 0) <= self.validade_precos_s:
            return self._precos[par]
        v = self.ex.preco_atual(par)
        self._precos[par], self._precos_em[par] = v, time.time()
        return v

    def velas(self, par, intervalo, limite=200):
        chave = (par, intervalo)
        guardado = self._velas.get(chave)
        agora = time.time()
        iv = intervalo_em_ms(intervalo)
        # Uma vela fechou depois da consulta guardada? Então ela está velha e é preciso buscar de novo.
        virou_vela = iv and guardado and guardado[0] * 1000 < (agora * 1000 // iv) * iv
        if guardado and not virou_vela and agora - guardado[0] <= self.validade_velas_s and guardado[1] >= limite:
            return guardado[2][-limite:]
        dados = self.ex.velas(par, intervalo, limite=limite)
        self._velas[chave] = (time.time(), limite, dados)
        return dados

    def __getattr__(self, nome):
        return getattr(self.ex, nome)


class FiltroVariante(logging.Filter):
    """Coloca o nome da carteira em cada linha do log da comparação."""
    atual = "-"

    def filter(self, registro):
        registro.variante = FiltroVariante.atual
        return True


def ler_robo_principal(caminho_db):
    """Pares e regras do painel, lidos do banco do robô principal sem alterar nada nele."""
    try:
        con = sqlite3.connect(f"file:{caminho_db}?mode=ro", uri=True, timeout=5)
        try:
            linhas = dict(con.execute("SELECT chave, valor FROM estado WHERE chave IN ('pares','ajustes')"))
        finally:
            con.close()
    except sqlite3.Error:
        return None, None
    pares = json.loads(linhas["pares"]) if linhas.get("pares") else None
    ajustes = json.loads(linhas["ajustes"]) if linhas.get("ajustes") else None
    return pares, ajustes


class Comparacao:
    def __init__(self, cfg, exchange, banco_principal, pasta=None, variantes=None):
        self.cfg = cfg
        self.ex = ExchangeCompartilhada(exchange)
        self.banco_principal = banco_principal
        self.pasta = pasta or PASTA
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.carteiras = []
        for v in variantes or VARIANTES:
            c = cfg_da_variante(cfg, v)
            banco = Banco(caminho_banco(v["id"], self.pasta))
            if banco.obter("inicio_comparacao") is None:
                banco.definir("inicio_comparacao", banco.agora())
            banco.definir("variante", json.dumps({k: v[k] for k in ("id", "nome", "descricao")},
                                                  ensure_ascii=False))
            corretora = CorretoraPapel(self.ex, banco, SALDO_INICIAL, c["papel"]["taxa_percentual"])
            self.carteiras.append((v, banco, Robo(c, self.ex, corretora, banco)))

    def sincronizar(self):
        """Copia do robô principal a lista de pares e as regras gerais salvas no painel (filtro de
        tendência, horário da bolsa, máximo de posições). A estratégia e o filtro de mercado de cada carteira
        são sempre os dela: mudar isso no robô principal pelo painel não mexe nas carteiras."""
        pares, ajustes = ler_robo_principal(self.banco_principal)
        for v, banco, robo in self.carteiras:
            if pares is not None and banco.pares(pares) != pares:
                banco.definir_pares(pares)
            padrao = ajustes_padrao(robo.cfg)
            atuais = banco.ajustes(padrao)
            novos = dict(atuais)
            if ajustes is not None:
                novos.update({k: x for k, x in ajustes.items() if k in padrao and k not in AJUSTES_DA_CARTEIRA})
            novos.update({k: padrao[k] for k in AJUSTES_DA_CARTEIRA})
            if novos != atuais or banco.obter("ajustes") is None:
                banco.definir_ajustes(novos)

    def ciclo(self):
        self.sincronizar()
        for v, banco, robo in self.carteiras:
            FiltroVariante.atual = v["id"]
            try:
                robo.ciclo()
            except Exception as e:
                logging.getLogger("robo").exception("Erro no ciclo: %s. Sigo com as outras carteiras.", e)
        FiltroVariante.atual = "-"

    def rodar(self, arquivo_parar):
        log = logging.getLogger("robo")
        log.info("Comparação iniciada com %d carteiras: %s. Para parar: crie o arquivo %s.",
                 len(self.carteiras), ", ".join(v["nome"] for v, _, _ in self.carteiras), arquivo_parar.name)
        while True:
            if arquivo_parar.exists():
                log.warning("Arquivo %s encontrado. Encerrando a comparação.", arquivo_parar.name)
                break
            inicio = time.time()
            self.ciclo()
            # Mesmo intervalo do robô principal (copiado do painel junto com as regras gerais)
            intervalo = self.carteiras[0][2].ajustes["verificar_a_cada_segundos"] if self.carteiras \
                else self.cfg["verificar_a_cada_segundos"]
            time.sleep(max(5, intervalo - (time.time() - inicio)))


def resumo(pasta=None, variantes=None, pontos_grafico=300, taxa_percentual=0.1):
    """Situação de cada carteira da comparação, para o painel. Lista vazia se ela nunca rodou."""
    pasta = pasta or PASTA
    saida = []
    for ordem, v in enumerate(variantes or VARIANTES):
        caminho = caminho_banco(v["id"], pasta)
        if not caminho.exists():
            continue
        banco = Banco(caminho)
        try:
            saldo = float(banco.obter("saldo_papel_usdt", SALDO_INICIAL))
            posicoes = []
            total = saldo
            for par, p in banco.posicoes().items():
                preco = float(banco.obter(f"preco_{par}", p["preco_entrada"]))
                total += p["quantidade"] * preco
                posicoes.append({"par": par, "preco_entrada": p["preco_entrada"], "preco_atual": preco,
                                 "variacao": (preco / p["preco_entrada"] - 1) * 100})
            ops = banco.operacoes(5000)
            vendas = [o for o in ops if o["lado"] == "VENDA"]
            taxa = taxa_percentual / 100
            taxas = sum(o["valor_usdt"] * taxa for o in ops if o["lado"] == "COMPRA") + \
                sum(o["valor_usdt"] / (1 - taxa) * taxa for o in vendas)
            hist = banco.historico_patrimonio(100_000)
            passo = max(1, len(hist) // pontos_grafico)
            serie = [[h["quando"], round(h["total_usdt"], 4)] for h in hist[::passo]]
            if hist and (not serie or serie[-1][0] != hist[-1]["quando"]):
                serie.append([hist[-1]["quando"], round(hist[-1]["total_usdt"], 4)])
            saida.append({
                "id": v["id"], "ordem": ordem, "nome": v["nome"], "descricao": v["descricao"],
                "inicio": banco.obter("inicio_comparacao"), "ultimo_ciclo": banco.obter("ultimo_ciclo"),
                "patrimonio": total, "resultado": total - SALDO_INICIAL,
                "resultado_percentual": (total / SALDO_INICIAL - 1) * 100,
                "realizado": sum(o["lucro_usdt"] or 0 for o in vendas),
                "compras": sum(1 for o in ops if o["lado"] == "COMPRA"),
                "vendas": len(vendas), "acertos": sum(1 for o in vendas if (o["lucro_usdt"] or 0) > 0),
                "taxas": taxas, "posicoes": posicoes,
                "operacoes": [{"quando": o["quando"], "par": o["par"], "lado": o["lado"], "preco": o["preco"],
                               "lucro": o["lucro_usdt"], "motivo": o["motivo"]} for o in ops[:30]],
                "serie": serie,
            })
        finally:
            banco.con.close()
    return saida
