"""O ciclo principal do robô: lê preços, decide, controla o risco e executa."""
import json
import logging
import time
from datetime import datetime, timezone

from .config import FILTROS_MERCADO, ajustes_padrao
from .estrategia import sinal
from .filtro_mercado import NOVA_TENTATIVA_S, VALIDADE_S
from .filtro_mercado import avaliar as avaliar_mercado
from .mercado import bolsa_aberta_ms

log = logging.getLogger("robo")

# Histórico de velas guardado na memória para cada par. 1000 velas de 15 min são cerca de 10 dias:
# a média de 200 velas precisa de bem mais que 200 velas para ficar estável.
VELAS_HISTORICO = 1000
# De quanto em quanto tempo o histórico inteiro é baixado de novo, por garantia
RECARREGAR_HISTORICO_S = 6 * 3600
UNIDADES_MS = {"m": 60_000, "h": 3_600_000, "d": 86_400_000}


def intervalo_em_ms(intervalo):
    """'15m' -> 900000. Devolve None para intervalos que a Binance não alinha ao relógio (semana, mês)."""
    unidade = intervalo[-1:]
    if unidade not in UNIDADES_MS or not intervalo[:-1].isdigit():
        return None
    return int(intervalo[:-1]) * UNIDADES_MS[unidade]


class Robo:
    def __init__(self, cfg, exchange, corretora, banco, arquivo_parar=None):
        self.cfg = cfg
        self.ex = exchange
        self.corretora = corretora
        self.banco = banco
        self.risco = cfg["risco"]
        self.arquivo_parar = arquivo_parar
        self.intervalo = cfg["intervalo_vela"]  # pode ser trocado no painel (ajuste intervalo_vela)
        self.intervalo_ms = intervalo_em_ms(self.intervalo)
        self.ajustes = ajustes_padrao(cfg)
        self._velas = {}        # par -> velas fechadas, da mais antiga para a mais nova
        self._carregado_em = {}  # par -> momento da última carga completa do histórico
        self._mercado = None     # última resposta do filtro de mercado
        self._mercado_ok = True  # o filtro de mercado deixa comprar neste ciclo?

    # ---------- regras de risco ----------
    def _limite_diario_atingido(self, patrimonio):
        hoje = datetime.now(timezone.utc).date().isoformat()
        if self.banco.obter("dia_referencia") != hoje:
            self.banco.definir("dia_referencia", hoje)
            self.banco.definir("patrimonio_inicio_dia", patrimonio)
        inicio = float(self.banco.obter("patrimonio_inicio_dia", patrimonio))
        perda_max = inicio * self.ajustes["perda_maxima_diaria_percentual"] / 100
        return self.banco.lucro_do_dia() <= -perda_max

    def _patrimonio(self, precos):
        total = self.corretora.saldo_usdt()
        for par, p in self.banco.posicoes().items():
            total += p["quantidade"] * precos.get(par, p["preco_entrada"])
        return total

    # ---------- ações ----------
    def _comprar(self, par, motivo):
        saldo = self.corretora.saldo_usdt()
        valor = saldo * self.ajustes["percentual_do_saldo_por_operacao"] / 100
        minimo = max(self.risco["valor_minimo_ordem_usdt"], self.ex.regras(par)["valor_min"])
        if valor < minimo:
            log.warning("%s: valor da ordem (%.2f USDT) abaixo do mínimo (%.2f). Compra ignorada.",
                        par, valor, minimo)
            return
        r = self.corretora.comprar(par, valor)
        if r["quantidade"] <= 0:
            log.warning("%s: ordem de compra não executou.", par)
            return
        self.banco.abrir_posicao(par, r["quantidade"], r["preco_medio"], r["valor_usdt"])
        self.banco.apagar(f"pico_{par}")
        self.banco.registrar_operacao(self.corretora.modo, par, "COMPRA", r["quantidade"],
                                      r["preco_medio"], r["valor_usdt"], motivo, None, r["id_ordem"])
        log.info("COMPRA %s: %.8f a %.4f (%.2f USDT) — %s",
                 par, r["quantidade"], r["preco_medio"], r["valor_usdt"], motivo)

    def _vender(self, par, posicao, motivo):
        r = self.corretora.vender(par, posicao["quantidade"])
        lucro = r["valor_usdt"] - posicao["valor_entrada_usdt"] * (r["quantidade"] / posicao["quantidade"])
        self.banco.fechar_posicao(par)
        self.banco.apagar(f"pico_{par}")
        self.banco.registrar_operacao(self.corretora.modo, par, "VENDA", r["quantidade"],
                                      r["preco_medio"], r["valor_usdt"], motivo, lucro, r["id_ordem"])
        log.info("VENDA %s: %.8f a %.4f — resultado %+.2f USDT — %s",
                 par, r["quantidade"], r["preco_medio"], lucro, motivo)

    # ---------- ciclo ----------
    def _pares_do_ciclo(self, posicoes):
        """Pares escolhidos no painel + pares removidos que ainda têm posição aberta."""
        ativos = self.banco.pares(self.cfg["pares"])
        if ativos != getattr(self, "_pares_anteriores", None):
            log.info("Pares analisados: %s", ", ".join(ativos) or "nenhum")
            self._pares_anteriores = ativos
        restantes = [p for p in posicoes if p not in ativos]
        return ativos, ativos + restantes

    def _ler_ajustes(self):
        ajustes = self.banco.ajustes(ajustes_padrao(self.cfg))
        if ajustes != getattr(self, "_ajustes_anteriores", None):
            log.info("Ciclo a cada %d s | cada compra usa %g%% do saldo livre | limite de perda diária de %g%%.",
                     ajustes["verificar_a_cada_segundos"], ajustes["percentual_do_saldo_por_operacao"],
                     ajustes["perda_maxima_diaria_percentual"])
            log.info("Regras: filtro de tendência %s (média de %d velas) | filtro de mercado: %s | "
                     "ações tokenizadas %s | até %d posições abertas.",
                     "LIGADO" if ajustes["filtro_tendencia"] else "desligado", ajustes["media_tendencia"],
                     FILTROS_MERCADO.get(ajustes["filtro_mercado"], ajustes["filtro_mercado"]),
                     "só no horário da bolsa americana" if ajustes["acoes_somente_no_horario_da_bolsa"]
                     else "a qualquer hora", ajustes["maximo_posicoes_abertas"])
            protecao = (f"depois de +{ajustes['protecao_ganho_percentual']:g}% vende se voltar a "
                        f"+{ajustes['protecao_ganho_piso_percentual']:g}%"
                        if ajustes["protecao_ganho_percentual"] else "desligada")
            log.info("Estratégia: velas de %s | RSI máximo %d | confirmação de %d vela(s) | stop-loss %g%% | "
                     "take-profit %g%% | proteção de ganho %s.",
                     ajustes["intervalo_vela"], ajustes["rsi_maximo_para_comprar"], ajustes["velas_confirmacao"],
                     ajustes["stop_loss_percentual"], ajustes["take_profit_percentual"], protecao)
            self._ajustes_anteriores = ajustes
        if ajustes["intervalo_vela"] != self.intervalo:
            log.info("Tamanho das velas trocado de %s para %s: o histórico será baixado de novo.",
                     self.intervalo, ajustes["intervalo_vela"])
            self.intervalo = ajustes["intervalo_vela"]
            self.intervalo_ms = intervalo_em_ms(self.intervalo)
            self._velas.clear()
            self._carregado_em.clear()
            # As velas analisadas eram do tamanho antigo: a próxima vela fechada é analisada do zero
            self.banco.apagar_prefixo("ultima_vela_")
        self.ajustes = ajustes

    # ---------- filtro de mercado ----------
    def _checar_mercado(self, ativos):
        """True se o filtro de mercado deixa abrir compras. Consulta a Binance no máximo a cada 15 minutos."""
        filtro = self.ajustes["filtro_mercado"]
        if filtro == "desligado":
            if self._mercado is not None or self.banco.obter("mercado") is not None:
                if self._mercado is not None:
                    log.info("Filtro de mercado desligado: compras liberadas pelas regras normais.")
                self._mercado = None
                self.banco.apagar("mercado")
            return True
        anterior, agora = self._mercado, time.time()
        if anterior is not None and anterior["filtro"] == filtro and agora < anterior["proxima"]:
            return anterior["liberado"]
        try:
            cripto = [p for p in ativos if not self.ex.regras(p).get("acao_tokenizada")]
            r = avaliar_mercado(self.ex, filtro, cripto)
            novo = {"filtro": filtro, "liberado": r["liberado"], "detalhe": r["detalhe"], "proxima": agora + VALIDADE_S}
        except Exception as e:
            erro = f"não consegui consultar o mercado ({str(e)[:100]})"
            if anterior is not None and anterior["filtro"] == filtro:
                log.warning("Filtro de mercado: %s. Sigo com a última resposta e tento de novo em 1 minuto.", erro)
                novo = dict(anterior, proxima=agora + NOVA_TENTATIVA_S)
            else:
                log.warning("Filtro de mercado: %s. Compras novas pausadas por segurança até conseguir.", erro)
                novo = {"filtro": filtro, "liberado": False, "proxima": agora + NOVA_TENTATIVA_S,
                        "detalhe": erro + ": compras pausadas por segurança"}
        if anterior is None or anterior["filtro"] != filtro or anterior["liberado"] != novo["liberado"]:
            log.info("Filtro de mercado (%s): %s — %s.", FILTROS_MERCADO[filtro],
                     "mercado em ALTA, compras liberadas" if novo["liberado"] else "mercado em QUEDA, compras novas pausadas",
                     novo["detalhe"])
        self._mercado = novo
        self.banco.definir("mercado", json.dumps({
            "quando": self.banco.agora(), "filtro": filtro, "nome": FILTROS_MERCADO[filtro],
            "liberado": novo["liberado"], "detalhe": novo["detalhe"]}, ensure_ascii=False))
        return novo["liberado"]

    # ---------- histórico de velas ----------
    def _velas_fechadas(self, par):
        """Velas fechadas do par. Na primeira vez (par novo ou robô recém-ligado) baixa as últimas
        1000; depois só busca as poucas velas novas e junta ao que já tem."""
        intervalo = self.intervalo
        guardadas = self._velas.get(par)
        recarregar = (not guardadas or
                      time.time() - self._carregado_em.get(par, 0) > RECARREGAR_HISTORICO_S)
        if not recarregar:
            novas = self.ex.velas(par, intervalo, limite=5)
            # Se faltar alguma vela entre o que já tinha e as novas, baixa tudo de novo
            passo = self.intervalo_ms or (guardadas[-1]["abertura_ms"] - guardadas[-2]["abertura_ms"]
                                          if len(guardadas) > 1 else 0)
            if not novas or novas[0]["abertura_ms"] > guardadas[-1]["abertura_ms"] + passo:
                recarregar = True
        if recarregar:
            novas = self.ex.velas(par, intervalo, limite=VELAS_HISTORICO)
            guardadas = []
            self._carregado_em[par] = time.time()
        agora_ms = int(time.time() * 1000)
        fechadas = [v for v in novas if v["fechamento_ms"] < agora_ms]
        if fechadas:
            inicio = fechadas[0]["abertura_ms"]
            guardadas = [v for v in guardadas if v["abertura_ms"] < inicio] + fechadas
        self._velas[par] = guardadas[-VELAS_HISTORICO:]
        if recarregar:
            log.info("%s: histórico carregado (%d velas fechadas de %s).",
                     par, len(self._velas[par]), intervalo)
        return self._velas[par]

    def _vela_ja_analisada(self, par):
        """Evita consultar a Binance quando a última vela fechada já foi analisada."""
        if not self.intervalo_ms or par not in self._velas:
            return False
        esperada = (int(time.time() * 1000) // self.intervalo_ms - 1) * self.intervalo_ms
        return self.banco.obter(f"ultima_vela_{par}") == str(esperada)

    def ciclo(self):
        self._ler_ajustes()
        posicoes = self.banco.posicoes()
        ativos, avaliar = self._pares_do_ciclo(posicoes)
        # Par que saiu da lista perde o histórico: se voltar, é baixado de novo, completo
        for par in list(self._velas):
            if par not in avaliar:
                self._velas.pop(par, None)
                self._carregado_em.pop(par, None)
        # Todos os preços numa consulta só. Se ela falhar (ex.: um par saiu da Binance),
        # pergunta um por um, para que um par com problema não derrube os outros.
        precos = {}
        if len(avaliar) > 1 and hasattr(self.ex, "precos_atuais"):
            try:
                precos = {p: v for p, v in self.ex.precos_atuais(avaliar).items() if p in avaliar}
            except Exception as e:
                log.info("Consulta conjunta de preços falhou (%s). Lendo par a par.", str(e)[:120])
        for par in avaliar:
            if par in precos:
                continue
            try:
                precos[par] = self.ex.preco_atual(par)
            except Exception as e:
                log.error("%s: não consegui ler o preço (%s).", par, e)

        if len(precos) < len(avaliar):
            falhas = int(self.banco.obter("ciclos_com_falha", 0)) + 1
            self.banco.definir("ciclos_com_falha", falhas)
            if falhas % 10 == 0:
                log.warning("Binance sem responder há %d ciclos seguidos. Posições abertas ficam "
                            "sem vigilância até ela voltar.", falhas)
            if not precos:
                return  # sem nenhum preço não dá para decidir nada; tenta no próximo ciclo
        elif self.banco.obter("ciclos_com_falha", "0") != "0":
            log.info("Conexão com a Binance normalizada.")
            self.banco.definir("ciclos_com_falha", 0)

        patrimonio = self._patrimonio(precos)
        pausado = self._limite_diario_atingido(patrimonio)
        if pausado:
            log.warning("Limite de perda diária atingido: novas compras pausadas até amanhã (UTC).")
        self._mercado_ok = self._checar_mercado(ativos)

        for par in avaliar:
            if par not in precos:
                continue
            try:
                self._avaliar_par(par, precos[par], posicoes, pausado, somente_saida=par not in ativos)
                posicoes = self.banco.posicoes()
            except Exception as e:
                log.exception("%s: erro ao avaliar (%s). Sigo com os outros pares.", par, e)

        patrimonio = self._patrimonio(precos)
        self.banco.registrar_patrimonio(patrimonio)
        # Dados para a carteira do painel
        for par, preco in precos.items():
            self.banco.definir(f"preco_{par}", preco)
        self.banco.definir("saldo_usdt", self.corretora.saldo_usdt())
        self.banco.definir("ultimo_ciclo", self.banco.agora())
        self.banco.definir("pausado_por_perda", int(pausado))
        # Com verificações frequentes, só escreve no log quando o valor muda ou a cada 5 minutos
        agora = time.time()
        ultimo = getattr(self, "_ultimo_log", (None, 0))
        if ultimo[0] is None or abs(patrimonio - ultimo[0]) >= 0.01 or agora - ultimo[1] >= 300:
            log.info("Patrimônio estimado: %.2f USDT | posições abertas: %d",
                     patrimonio, len(self.banco.posicoes()))
            self._ultimo_log = (patrimonio, agora)

    def _avaliar_par(self, par, preco, posicoes, pausado, somente_saida=False):
        posicao = posicoes.get(par)

        # 1) Saídas de proteção: valem a qualquer momento, sem esperar a vela fechar
        if posicao:
            variacao = (preco / posicao["preco_entrada"] - 1) * 100
            if variacao <= -self.ajustes["stop_loss_percentual"]:
                motivo = f"stop-loss: preço caiu {variacao:.2f}% desde a compra"
                self._vender(par, posicao, motivo)
                return self._registrar_decisao(par, "VENDER", motivo, preco)
            # Proteção de ganho (opcional): depois de subir X%, não deixa a posição voltar para o prejuízo
            gatilho = self.ajustes["protecao_ganho_percentual"]
            if gatilho:
                chave_pico = f"pico_{par}"
                pico = float(self.banco.obter(chave_pico, posicao["preco_entrada"]))
                if preco > pico:
                    pico = preco
                    self.banco.definir(chave_pico, pico)
                pico_var = (pico / posicao["preco_entrada"] - 1) * 100
                piso = self.ajustes["protecao_ganho_piso_percentual"]
                if pico_var >= gatilho and variacao <= piso:
                    motivo = (f"proteção de ganho: chegou a {pico_var:+.2f}% e voltou para "
                              f"{variacao:+.2f}%").replace(".", ",")
                    self._vender(par, posicao, motivo)
                    return self._registrar_decisao(par, "VENDER", motivo, preco)
            if variacao >= self.ajustes["take_profit_percentual"]:
                motivo = f"take-profit: preço subiu {variacao:+.2f}% desde a compra"
                self._vender(par, posicao, motivo)
                return self._registrar_decisao(par, "VENDER", motivo, preco)

        # 2) Sinal da estratégia: só uma decisão por vela fechada
        if self._vela_ja_analisada(par):
            return
        fechadas = self._velas_fechadas(par)
        if not fechadas:
            return
        ultima = str(fechadas[-1]["abertura_ms"])
        chave = f"ultima_vela_{par}"
        if self.banco.obter(chave) == ultima:
            return
        self.banco.definir(chave, ultima)

        cfg_estrategia = {**self.cfg["estrategia"], **self.ajustes}
        decisao, info = sinal([v["fecha"] for v in fechadas], cfg_estrategia)
        if "media_rapida" in info:
            tendencia = "ACIMA" if info["media_rapida"] > info["media_lenta"] else "ABAIXO"
            longa = ""
            if "media_longa" in info:
                lado = "acima" if fechadas[-1]["fecha"] > info["media_longa"] else "abaixo"
                longa = f" | preço {lado} da média de {info['periodo_media_longa']}"
            log.info("%s: vela fechada | preço %.4f | média rápida %s da lenta%s | RSI %s | decisão: %s (%s)",
                     par, fechadas[-1]["fecha"], tendencia, longa, info["rsi"], decisao, info["motivo"])
        else:
            log.info("%s: %s (%s)", par, decisao, info["motivo"])

        # Ações tokenizadas: compra só com a bolsa americana aberta e com uma vela formada no pregão
        eh_acao = bool(self.ex.regras(par).get("acao_tokenizada"))
        so_no_pregao = eh_acao and self.ajustes["acoes_somente_no_horario_da_bolsa"]
        vela = fechadas[-1]
        no_pregao = (bolsa_aberta_ms(time.time() * 1000) and bolsa_aberta_ms(vela["abertura_ms"])
                     and bolsa_aberta_ms(vela["fechamento_ms"]))

        acao_final, motivo = "AGUARDAR", self._explicar(info, posicao)
        if decisao == "VENDER":
            if posicao:
                acao_final, motivo = "VENDER", "média rápida cruzou para baixo da lenta: a alta perdeu força"
                self._vender(par, posicao, f"estratégia: {info['motivo']}")
            else:
                motivo = "sinal de venda, mas não há posição aberta para vender"
        elif decisao == "COMPRAR":
            if somente_saida:
                motivo = "par removido da lista: o robô só cuida da posição que restou, sem novas compras"
            elif posicao:
                motivo = "sinal de compra, mas já está comprado neste par"
            elif so_no_pregao and not no_pregao:
                motivo = ("sinal de compra ignorado: ação tokenizada e a bolsa americana está fechada "
                          "(só compra durante o pregão)")
                log.info("%s: %s.", par, motivo)
            elif pausado:
                motivo = "sinal de compra ignorado: limite de perda do dia atingido"
                log.info("%s: %s.", par, motivo)
            elif not eh_acao and not self._mercado_ok:
                motivo = f"sinal de compra ignorado: mercado em queda ({self._mercado['detalhe']})"
                log.info("%s: %s.", par, motivo)
            elif len(posicoes) >= self.ajustes["maximo_posicoes_abertas"]:
                motivo = "sinal de compra ignorado: máximo de posições abertas"
                log.info("%s: %s.", par, motivo)
            else:
                acao_final = "COMPRAR"
                motivo = f"média rápida cruzou para cima da lenta e RSI {info['rsi']:.1f} abaixo do limite".replace(".", ",")
                if "media_longa" in info:
                    motivo += f", com o preço acima da média de {info['periodo_media_longa']} velas"
                self._comprar(par, f"estratégia: {info['motivo']}, RSI {info['rsi']}")
        self._registrar_decisao(par, acao_final, motivo, vela["fecha"], info, acao_tokenizada=eh_acao)

    @staticmethod
    def _explicar(info, posicao):
        """Explicação em linguagem simples para a decisão de aguardar."""
        if "media_rapida" not in info:
            return info["motivo"]
        if info["motivo"].startswith("cruzamento de alta, mas RSI"):
            return f"médias cruzaram para cima, mas RSI {info['rsi']:.1f} indica preço esticado demais".replace(".", ",")
        if info["motivo"].startswith("cruzamento de alta, mas preço abaixo"):
            return (f"médias cruzaram para cima, mas o preço está abaixo da média de "
                    f"{info['periodo_media_longa']} velas: a tendência de fundo ainda é de baixa (filtro de tendência)")
        if info["motivo"].startswith("cruzamento de alta, mas histórico"):
            return (f"médias cruzaram para cima, mas ainda não há velas suficientes para a média de "
                    f"{info['periodo_media_longa']} (filtro de tendência)")
        if info["media_rapida"] > info["media_lenta"]:
            base = "em alta (média rápida acima da lenta), mas sem cruzamento novo"
            return base + (": mantendo a posição" if posicao else ": não compra no meio da alta")
        base = "em baixa (média rápida abaixo da lenta)"
        return base + (": aguardando sinal de saída" if posicao else ": esperando a média rápida cruzar para cima")

    def _registrar_decisao(self, par, acao, motivo, preco, info=None, acao_tokenizada=None):
        info = info or {}
        tendencia = None
        if "media_rapida" in info:
            tendencia = "alta" if info["media_rapida"] > info["media_lenta"] else "baixa"
        self.banco.definir(f"decisao_{par}", json.dumps({
            "quando": self.banco.agora(), "acao": acao, "motivo": motivo,
            "preco": preco, "rsi": info.get("rsi"), "tendencia": tendencia,
            "media_longa": info.get("media_longa"), "periodo_media_longa": info.get("periodo_media_longa"),
            "acao_tokenizada": acao_tokenizada,
        }, ensure_ascii=False))

    def rodar(self):
        log.info("Robô iniciado no modo %s. Os pares podem ser trocados no painel, em Configurações. "
                 "Para parar: Ctrl+C ou crie o arquivo PARAR.", self.corretora.modo.upper())
        while True:
            if self.arquivo_parar and self.arquivo_parar.exists():
                log.warning("Arquivo PARAR encontrado. Encerrando sem abrir novas operações.")
                break
            inicio = time.time()
            try:
                self.ciclo()
            except Exception as e:
                log.exception("Erro no ciclo: %s. Tento de novo no próximo.", e)
            # O intervalo pode ser trocado no painel (Configurações → Geral), sem religar
            intervalo = self.ajustes["verificar_a_cada_segundos"]
            time.sleep(max(5, intervalo - (time.time() - inicio)))
