"""Conexão com a API Spot da Binance (conta Demo ou real) usando só a biblioteca padrão do Python."""
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from decimal import ROUND_DOWN, Decimal

from .mercado import eh_acao_tokenizada


class ErroBinance(Exception):
    pass


class ErroServidorIndisponivel(ErroBinance):
    """Servidor da Binance fora do ar ou instável (HTTP 5xx). Costuma ser temporário."""


def arredondar_para_baixo(valor, passo):
    """Arredonda 'valor' para baixo no múltiplo de 'passo' (ex.: passo 0.00001)."""
    valor, passo = Decimal(str(valor)), Decimal(str(passo))
    if passo == 0:
        return float(valor)
    return float((valor / passo).to_integral_value(rounding=ROUND_DOWN) * passo)


class BinanceDemo:
    def __init__(self, url_base, api_key="", api_secret="", timeout=15, somente_leitura=False):
        self.url = url_base.rstrip("/")
        self.somente_leitura = somente_leitura
        # Conexão somente leitura nunca guarda chaves
        self.api_key = "" if somente_leitura else api_key
        self.secret = b"" if somente_leitura else api_secret.encode()
        self.timeout = timeout
        self._regras = {}
        self._dif_tempo_ms = 0

    # ---------- infraestrutura ----------
    def _requisitar(self, metodo, caminho, params=None, assinado=False, tentativas=3):
        if self.somente_leitura and (assinado or metodo != "GET"):
            raise ErroBinance("Bloqueado: esta conexão é somente leitura de preços e não pode "
                              "acessar conta nem enviar ordens.")
        params = dict(params or {})
        headers = {"User-Agent": "robo-trading/1.0"}
        if assinado:
            if not self.api_key or not self.secret:
                raise ErroBinance("Chaves de API ausentes. Preencha o arquivo chaves.env.")
            params["timestamp"] = int(time.time() * 1000) + self._dif_tempo_ms
            params["recvWindow"] = 5000
            query = urllib.parse.urlencode(params)
            assinatura = hmac.new(self.secret, query.encode(), hashlib.sha256).hexdigest()
            query += f"&signature={assinatura}"
            headers["X-MBX-APIKEY"] = self.api_key
        else:
            query = urllib.parse.urlencode(params)

        url = f"{self.url}{caminho}"
        dados = None
        if metodo == "GET":
            url += f"?{query}" if query else ""
        else:
            dados = query.encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"

        ultimo_erro = None
        for tentativa in range(tentativas):
            try:
                req = urllib.request.Request(url, data=dados, headers=headers, method=metodo)
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    return json.loads(resp.read().decode())
            except urllib.error.HTTPError as e:
                corpo = e.read().decode(errors="replace")
                # 429/418 = limite de requisições: espera e tenta de novo
                if e.code in (429, 418):
                    espera = int(e.headers.get("Retry-After", "30"))
                    time.sleep(espera)
                    ultimo_erro = ErroBinance(f"Limite de requisições atingido ({e.code}).")
                    continue
                # 5xx = problema no servidor da Binance (manutenção, instabilidade)
                if e.code >= 500:
                    if metodo != "GET":
                        # A ordem pode ou não ter sido executada: não reenviar às cegas.
                        raise ErroServidorIndisponivel(
                            f"Binance respondeu HTTP {e.code} ao enviar ordem; situação da ordem incerta.") from None
                    ultimo_erro = ErroServidorIndisponivel(f"Binance indisponível (HTTP {e.code}).")
                    time.sleep(3 * (tentativa + 1))
                    continue
                # Erros 4xx não devem ser repetidos (evita ordem duplicada)
                raise ErroBinance(f"HTTP {e.code}: {corpo[:300]}") from None
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                ultimo_erro = ErroBinance(f"Falha de conexão: {e}")
                if metodo != "GET":
                    # Não reenviar ordens às cegas: quem chamou decide o que fazer.
                    raise ultimo_erro
                time.sleep(2 * (tentativa + 1))
        raise ultimo_erro

    def sincronizar_relogio(self):
        servidor = self._requisitar("GET", "/api/v3/time")["serverTime"]
        self._dif_tempo_ms = servidor - int(time.time() * 1000)

    # ---------- dados públicos ----------
    def velas(self, par, intervalo, limite=200):
        """Retorna lista de dicts com abertura, fechamento etc. A última vela pode estar em aberto.
        A Binance entrega no máximo 1000 velas por consulta."""
        brutas = self._requisitar("GET", "/api/v3/klines",
                                  {"symbol": par, "interval": intervalo, "limit": limite})
        return [{
            "abertura_ms": v[0], "abre": float(v[1]), "max": float(v[2]),
            "min": float(v[3]), "fecha": float(v[4]), "volume": float(v[5]),
            "fechamento_ms": v[6],
        } for v in brutas]

    def precos_atuais(self, pares):
        """Preço de vários pares numa única consulta (bem mais rápido que perguntar um por um)."""
        if not pares:
            return {}
        dados = self._requisitar("GET", "/api/v3/ticker/price",
                                 {"symbols": json.dumps(list(pares), separators=(",", ":"))})
        return {d["symbol"]: float(d["price"]) for d in dados}

    def preco_atual(self, par):
        return float(self._requisitar("GET", "/api/v3/ticker/price", {"symbol": par})["price"])

    def regras(self, par):
        """Filtros do par: tamanho mínimo de lote, passo de quantidade, valor mínimo."""
        if par not in self._regras:
            info = self._requisitar("GET", "/api/v3/exchangeInfo", {"symbol": par})
            s = info["symbols"][0]
            if s.get("status") != "TRADING":
                raise ErroBinance(f"O par {par} não está disponível para negociação agora.")
            regras = {"ativo_base": s["baseAsset"], "ativo_cotacao": s["quoteAsset"],
                      "passo_qtd": 0.0, "qtd_min": 0.0, "valor_min": 0.0,
                      "precisao_cotacao": int(s.get("quoteAssetPrecision", 8)),
                      "acao_tokenizada": eh_acao_tokenizada(s)}
            for f in s["filters"]:
                if f["filterType"] == "LOT_SIZE":
                    regras["passo_qtd"] = float(f["stepSize"])
                    regras["qtd_min"] = float(f["minQty"])
                elif f["filterType"] in ("NOTIONAL", "MIN_NOTIONAL"):
                    regras["valor_min"] = float(f.get("minNotional", 0))
            self._regras[par] = regras
        return self._regras[par]

    def pares_disponiveis(self, cotacao="USDT"):
        """Todos os pares negociáveis cotados em USDT. Consulta pesada: use com cache."""
        info = self._requisitar("GET", "/api/v3/exchangeInfo")
        pares = []
        for s in info["symbols"]:
            if s.get("status") == "TRADING" and s.get("quoteAsset") == cotacao \
                    and s.get("isSpotTradingAllowed", True):
                pares.append({"par": s["symbol"], "ativo": s["baseAsset"],
                              "acao": eh_acao_tokenizada(s)})
        return sorted(pares, key=lambda x: x["par"])

    # ---------- conta ----------
    def restricoes_da_chave(self):
        """Permissões da chave (só existe na Binance real): saque, transferências, negociação Spot..."""
        return self._requisitar("GET", "/sapi/v1/account/apiRestrictions", assinado=True)

    def saldos(self):
        conta = self._requisitar("GET", "/api/v3/account", {"omitZeroBalances": "true"}, assinado=True)
        return {b["asset"]: float(b["free"]) for b in conta["balances"]}

    def comprar_a_mercado(self, par, valor_usdt):
        r = self.regras(par)
        valor = arredondar_para_baixo(valor_usdt, 10 ** -min(r["precisao_cotacao"], 2))
        resp = self._requisitar("POST", "/api/v3/order", {
            "symbol": par, "side": "BUY", "type": "MARKET",
            "quoteOrderQty": f"{valor:.2f}", "newOrderRespType": "FULL",
        }, assinado=True)
        return self._resumo_execucao(resp)

    def vender_a_mercado(self, par, quantidade):
        r = self.regras(par)
        qtd = arredondar_para_baixo(quantidade, r["passo_qtd"])
        if qtd < r["qtd_min"]:
            raise ErroBinance(f"Quantidade {qtd} abaixo do mínimo do par {par}.")
        resp = self._requisitar("POST", "/api/v3/order", {
            "symbol": par, "side": "SELL", "type": "MARKET",
            "quantity": f"{Decimal(str(qtd)):f}", "newOrderRespType": "FULL",
        }, assinado=True)
        return self._resumo_execucao(resp)

    @staticmethod
    def _resumo_execucao(resp):
        qtd = float(resp["executedQty"])
        valor = float(resp["cummulativeQuoteQty"])
        taxa_base = sum(float(f["commission"]) for f in resp.get("fills", [])
                        if f.get("commissionAsset") and resp["symbol"].startswith(f["commissionAsset"]))
        return {
            "id_ordem": resp["orderId"], "quantidade": qtd, "valor_usdt": valor,
            "preco_medio": valor / qtd if qtd else 0.0, "taxa_no_ativo": taxa_base,
            "status": resp["status"],
        }
