"""Testes que rodam sem internet, com uma Binance falsa e preços sintéticos.
Uso:  python -m testes.teste_offline   (a partir da pasta do projeto)"""
import json
import math
from collections import Counter
import tempfile
from pathlib import Path

from datetime import datetime, timezone

import bot.motor
from bot import mercado
from bot.armazenamento import Banco
from bot.config import ajustes_padrao, carregar_config, validar_ajustes
from bot.corretoras import CorretoraPapel
from bot.estrategia import sinal
from bot.exchange import arredondar_para_baixo
from bot.indicadores import media_movel_exponencial, rsi
from bot.motor import Robo

# Nos testes todos os bancos são temporários: não precisam esperar o disco confirmar cada gravação.
# Sem isso, nas máquinas Windows do GitHub os testes levavam mais de 15 minutos. O robô de verdade
# continua gravando com segurança (este ajuste só vale dentro dos testes).
_abrir_banco = Banco.__init__


def _abrir_banco_rapido(self, *args, **kwargs):
    _abrir_banco(self, *args, **kwargs)
    self.con.execute("PRAGMA synchronous=OFF")
    self.con.execute("PRAGMA journal_mode=MEMORY")


Banco.__init__ = _abrir_banco_rapido


class BinanceFalsa:
    """Gera uma série de preços com tendência de alta, queda forte e recuperação."""

    def __init__(self):
        self.precos = []
        p = 100.0
        for i in range(600):
            if i < 200:
                p *= 1 + 0.002 * math.sin(i / 7) + 0.0015
            elif i < 260:
                p *= 0.993
            else:
                p *= 1 + 0.003 * math.sin(i / 5) + 0.0008
            self.precos.append(p)
        self.i = 60

    def avancar(self):
        self.i += 1

    def preco_atual(self, par):
        return self.precos[self.i]

    def velas(self, par, intervalo, limite=200):
        ini = max(0, self.i - limite)
        # Todas "fechadas" no passado, exceto a última (em aberto, fechamento no futuro)
        return [{"abertura_ms": k * 900_000, "fecha": self.precos[k],
                 "fechamento_ms": 1 if k < self.i else 10**15} for k in range(ini, self.i + 1)]

    def regras(self, par):
        return {"ativo_base": "X", "passo_qtd": 0.0001, "qtd_min": 0.0001, "valor_min": 5}


def checar(cond, msg):
    print(("OK   " if cond else "FALHOU ") + msg)
    assert cond, msg


def main():
    raiz = Path(__file__).resolve().parent.parent
    cfg = carregar_config(raiz / "config.json")

    # 1) Utilitários
    checar(arredondar_para_baixo(0.123456789, 0.00001) == 0.12345, "arredondamento de quantidade")
    checar(abs(media_movel_exponencial([1, 2, 3, 4, 5], 3)[-1] - 4.0) < 1e-9, "média exponencial")
    checar(rsi([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], 14) == 100.0, "RSI em alta contínua = 100")
    subida = [100 - i for i in range(30)] + [70 + i * 3 for i in range(5)]
    checar(sinal(subida, cfg["estrategia"])[0] in ("COMPRAR", "AGUARDAR"), "sinal calcula sem erro")

    # 2) Trava de segurança contra a conta real
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ruim = dict(cfg, url_api="https://api.binance.com")
        p = Path(tmp) / "c.json"
        p.write_text(json.dumps(ruim))
        try:
            carregar_config(p)
            checar(False, "trava contra conta real")
        except ValueError:
            checar(True, "trava contra conta real recusa api.binance.com")

    # 3) Simulação completa do robô em modo papel
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = BinanceFalsa()
        banco = Banco(Path(tmp) / "t.db")
        corretora = CorretoraPapel(ex, banco, 1000, 0.1)
        cfg_teste = dict(cfg, pares=["TESTEUSDT"])
        robo = Robo(cfg_teste, ex, corretora, banco)
        while ex.i < len(ex.precos) - 1:
            robo.ciclo()
            ex.avancar()

        ops = banco.operacoes(1000)
        compras = [o for o in ops if o["lado"] == "COMPRA"]
        vendas = [o for o in ops if o["lado"] == "VENDA"]
        checar(len(compras) > 0, f"robô comprou ({len(compras)} compras)")
        checar(len(vendas) > 0, f"robô vendeu ({len(vendas)} vendas)")
        checar(len(compras) - len(vendas) in (0, 1), "nunca abre duas posições no mesmo par")
        maior_patrimonio = max(h["total_usdt"] for h in banco.historico_patrimonio())
        checar(all(o["valor_usdt"] <= maior_patrimonio * 0.10 + 1e-6 for o in compras),
               "cada compra usa no máximo 10% do saldo")
        pat = banco.historico_patrimonio()[-1]["total_usdt"]
        checar(pat > 0, f"patrimônio final calculado: {pat:.2f} USDT")
        print(f"\nResumo da simulação: {len(compras)} compras, {len(vendas)} vendas, "
              f"resultado {sum(o['lucro_usdt'] for o in vendas):+.2f} USDT\n")

    # 4) Stop-loss, take-profit e limite de perda diária, com preço controlado
    class PrecoFixo(BinanceFalsa):
        def __init__(self):
            super().__init__()
            self.preco = 100.0

        def preco_atual(self, par):
            return self.preco

    for preco_final, esperado in ((97.5, "stop-loss"), (104.5, "take-profit")):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ex = PrecoFixo()
            banco = Banco(Path(tmp) / "t.db")
            corretora = CorretoraPapel(ex, banco, 1000, 0.1)
            robo = Robo(dict(cfg, pares=["TESTEUSDT"]), ex, corretora, banco)
            robo._comprar("TESTEUSDT", "teste")
            ex.preco = preco_final
            robo.ciclo()
            ult = banco.operacoes(1)[0]
            checar(ult["lado"] == "VENDA" and esperado in ult["motivo"],
                   f"{esperado} vende quando o preço vai a {preco_final}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = PrecoFixo()
        banco = Banco(Path(tmp) / "t.db")
        corretora = CorretoraPapel(ex, banco, 1000, 0.1)
        robo = Robo(dict(cfg, pares=["TESTEUSDT"]), ex, corretora, banco)
        robo.ciclo()  # define o patrimônio de início do dia
        banco.registrar_operacao("papel", "TESTEUSDT", "VENDA", 1, 1, 1, "perda simulada", -60.0)
        checar(robo._limite_diario_atingido(1000), "limite diário de 5% pausa novas compras")

    # 5) Horário da bolsa americana (horário de Brasília = UTC-3)
    def utc(*a):
        return datetime(*a, tzinfo=timezone.utc)

    checar(mercado.bolsa_aberta(utc(2026, 11, 18, 15, 0)), "bolsa aberta: quarta 18/11 às 12h00 de Brasília")
    checar(not mercado.bolsa_aberta(utc(2026, 11, 18, 14, 29)), "bolsa fechada: 11h29 de Brasília (antes das 9h30 NY)")
    checar(mercado.bolsa_aberta(utc(2026, 11, 18, 14, 30)), "bolsa abre 11h30 de Brasília no inverno dos EUA")
    checar(not mercado.bolsa_aberta(utc(2026, 11, 18, 21, 0)), "bolsa fecha 18h00 de Brasília no inverno dos EUA")
    checar(mercado.bolsa_aberta(utc(2026, 7, 15, 13, 30)), "no verão dos EUA abre 10h30 de Brasília")
    checar(not mercado.bolsa_aberta(utc(2026, 11, 21, 16, 0)), "bolsa fechada no sábado")
    checar(not mercado.bolsa_aberta(utc(2026, 11, 26, 16, 0)), "bolsa fechada no Dia de Ação de Graças (26/11/2026)")
    checar(not mercado.bolsa_aberta(utc(2026, 4, 3, 16, 0)), "bolsa fechada na Sexta-feira Santa (03/04/2026)")
    checar(not mercado.bolsa_aberta(utc(2026, 7, 3, 16, 0)), "bolsa fechada em 03/07/2026 (4 de julho cai no sábado)")
    s = mercado.situacao_bolsa(utc(2026, 11, 20, 22, 0))
    checar(not s["aberta"] and s["muda_em"] == "2026-11-23T14:30:00+00:00",
           "depois do pregão de sexta, próxima abertura é segunda 11h30 de Brasília")
    checar(mercado.eh_acao_tokenizada({"baseAsset": "TSLAB", "permissionSets": [["SPOT", "TRD_GRP_261"]]})
           and not mercado.eh_acao_tokenizada({"baseAsset": "BNB", "permissionSets": [["SPOT", "TRD_GRP_015"]]})
           and not mercado.eh_acao_tokenizada({"baseAsset": "BNB"}),
           "identifica ações tokenizadas e não confunde com BNB")

    # 6) Filtro de tendência: queda longa seguida de um repique que cruza as médias para cima
    queda = [200 * 0.995 ** i for i in range(260)] + [200 * 0.995 ** 259 * 1.006 ** i for i in range(1, 31)]
    base = dict(cfg["estrategia"], rsi_maximo_para_comprar=101)
    cruzou = None
    for n in range(240, len(queda) + 1):
        if sinal(queda[:n], dict(base, filtro_tendencia=False))[0] == "COMPRAR":
            cruzou = n
            break
    checar(cruzou is not None, "sem o filtro, o repique gera sinal de compra")
    dec, info = sinal(queda[:cruzou], dict(base, filtro_tendencia=True, media_tendencia=200))
    checar(dec == "AGUARDAR" and "abaixo da média de 200" in info["motivo"],
           "com o filtro, o mesmo repique abaixo da média de 200 não compra")
    dec, info = sinal(queda[:150], dict(base, filtro_tendencia=True, media_tendencia=200))
    checar("media_longa" not in info, "com menos de 200 velas não há média longa")

    # 7) Validação das regras salvas pelo painel
    checar(validar_ajustes({"media_tendencia": 200}, cfg)["media_tendencia"] == 200, "aceita média de 200 velas")
    for ruim in ({"media_tendencia": 10}, {"media_tendencia": 21}, {"media_tendencia": "abc"},
                 {"filtro_tendencia": "sim"}):
        try:
            validar_ajustes(ruim, cfg)
            checar(False, f"recusa {ruim}")
        except ValueError:
            pass
    checar(True, "recusa médias curtas demais, texto no lugar de número e opção inválida")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        banco = Banco(Path(tmp) / "t.db")
        padrao = ajustes_padrao(cfg)
        checar(banco.ajustes(padrao) == padrao, "sem nada salvo, valem os valores do config.json")
        banco.definir_ajustes(dict(padrao, filtro_tendencia=False))
        checar(banco.ajustes(padrao)["filtro_tendencia"] is False, "o que o painel salva tem prioridade")

    # 8) Histórico de velas: baixa 1000 de uma vez e depois só as novas
    class BinanceContada(BinanceFalsa):
        def __init__(self, acao=False):
            super().__init__()
            self.pedidos, self.acao = [], acao

        def velas(self, par, intervalo, limite=200):
            self.pedidos.append(limite)
            return super().velas(par, intervalo, limite)

        def regras(self, par):
            return dict(super().regras(par), acao_tokenizada=self.acao)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = BinanceContada()
        ex.i = 400
        banco = Banco(Path(tmp) / "t.db")
        robo = Robo(dict(cfg, pares=["TESTEUSDT"]), ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
        for _ in range(30):
            robo.ciclo()
            ex.avancar()
        checar(ex.pedidos[0] == 1000 and all(p == 5 for p in ex.pedidos[1:]),
               "par novo baixa 1000 velas na primeira vez e depois só as novas")
        guardadas = [v["fecha"] for v in robo._velas["TESTEUSDT"]]
        checar(guardadas == ex.precos[:ex.i - 1], "velas juntadas na memória batem com o histórico completo")
        ex.i += 20  # simula o robô sem conexão por 20 velas
        robo.ciclo()
        checar(ex.pedidos[-1] == 1000, "se faltar vela no meio, baixa o histórico inteiro de novo")
        banco.fechar_posicao("TESTEUSDT")
        banco.definir_pares(["OUTROUSDT"])
        robo.ciclo()
        checar("TESTEUSDT" not in robo._velas, "par removido sai da memória (se voltar, baixa tudo de novo)")

    # 9) Ação tokenizada fora do pregão não compra; dentro do pregão compra
    original = bot.motor.bolsa_aberta_ms
    try:
        resultado = {}
        for aberta in (False, True):
            bot.motor.bolsa_aberta_ms = lambda ms, a=aberta: a
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                ex = BinanceContada(acao=True)
                banco = Banco(Path(tmp) / "t.db")
                robo = Robo(dict(cfg, pares=["TESTEUSDT"]), ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
                banco.definir_ajustes(dict(ajustes_padrao(cfg), filtro_tendencia=False))
                while ex.i < len(ex.precos) - 1:
                    robo.ciclo()
                    ex.avancar()
                resultado[aberta] = len([o for o in banco.operacoes(1000) if o["lado"] == "COMPRA"])
        checar(resultado[False] == 0, "ação tokenizada com a bolsa fechada: nenhuma compra")
        checar(resultado[True] > 0, f"ação tokenizada com a bolsa aberta: compra ({resultado[True]} compras)")
    finally:
        bot.motor.bolsa_aberta_ms = original

    # 10) Preços de vários pares numa consulta só, com volta para par a par se ela falhar
    class BinanceLote(BinanceFalsa):
        def __init__(self, falhar):
            super().__init__()
            self.falhar, self.lotes, self.avulsos = falhar, 0, 0

        def precos_atuais(self, pares):
            self.lotes += 1
            if self.falhar:
                raise RuntimeError("HTTP 400: Invalid symbol")
            return {p: self.precos[self.i] for p in pares}

        def preco_atual(self, par):
            self.avulsos += 1
            return super().preco_atual(par)

    for falhar in (False, True):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ex = BinanceLote(falhar)
            banco = Banco(Path(tmp) / "t.db")
            banco.definir_pares(["AUSDT", "BUSDT", "CUSDT"])
            robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
            robo.ciclo()
            lidos = all(banco.obter(f"preco_{p}") is not None for p in ("AUSDT", "BUSDT", "CUSDT"))
            if falhar:
                checar(ex.lotes == 1 and ex.avulsos == 3 and lidos, "se a consulta conjunta falhar, lê par a par")
            else:
                checar(ex.lotes == 1 and ex.avulsos == 0 and lidos, "3 pares: preços numa única consulta")

    from bot.painel import HTML, MAX_PARES
    checar(MAX_PARES == 20 and "__MAX_PARES__" in HTML, "painel aceita até 20 pares e mostra o limite certo")

    # 11) Máximo de posições abertas: vem do painel e o robô respeita
    checar(validar_ajustes({"maximo_posicoes_abertas": 5}, cfg)["maximo_posicoes_abertas"] == 5,
           "aceita até 5 posições abertas")
    for ruim in ({"maximo_posicoes_abertas": 0}, {"maximo_posicoes_abertas": 11},
                 {"maximo_posicoes_abertas": True}, {"maximo_posicoes_abertas": 2.5},
                 {"maximo_posicoes_abertas": "muitas"}):
        try:
            validar_ajustes(ruim, cfg)
            checar(False, f"recusa {ruim}")
        except ValueError as e:
            if "posições" not in str(e):
                checar(False, f"mensagem clara para {ruim}: {e}")
    checar(True, "recusa 0, 11, 2,5, verdadeiro/falso e texto como máximo de posições")
    pares3 = ["AUSDT", "BUSDT", "CUSDT"]
    maior = {}
    for limite in (1, 3):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ex = BinanceContada()
            banco = Banco(Path(tmp) / "t.db")
            banco.definir_pares(pares3)
            banco.definir_ajustes(dict(ajustes_padrao(cfg), filtro_tendencia=False, maximo_posicoes_abertas=limite))
            robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
            maior[limite] = 0
            while ex.i < len(ex.precos) - 1:
                robo.ciclo()
                maior[limite] = max(maior[limite], len(banco.posicoes()))
                ex.avancar()
    checar(maior[1] == 1, "com limite 1, nunca passa de 1 posição aberta")
    checar(maior[3] == 3, "com limite 3, chega a 3 posições abertas ao mesmo tempo")

    # 12) Variações da comparação ao vivo
    from bot.comparacao import VARIANTES, Comparacao, ExchangeCompartilhada, cfg_da_variante, resumo
    base = dict(cfg["estrategia"], filtro_tendencia=False)
    subida = [100 - i * 0.5 for i in range(40)] + [80 + i * 0.4 for i in range(30)]
    k = next(i for i in range(25, len(subida)) if sinal(subida[:i], base)[0] == "COMPRAR")
    checar(sinal(subida[:k], dict(base, velas_confirmacao=1))[0] != "COMPRAR",
           "com confirmação, não compra na mesma vela do cruzamento")
    checar(sinal(subida[:k + 1], dict(base, velas_confirmacao=1))[0] == "COMPRAR",
           "com confirmação, compra na vela seguinte se a alta continuar")
    volta = subida[:k] + [subida[k - 1] * 0.95]
    checar(sinal(volta, dict(base, velas_confirmacao=1))[0] != "COMPRAR",
           "com confirmação, cruzamento que se desfaz na vela seguinte não compra")

    protecao = next(v for v in VARIANTES if v["id"] == "protecao")
    vendeu = {}
    for nome, c in (("atual", cfg), ("protecao", cfg_da_variante(cfg, protecao))):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ex = BinanceFalsa()
            banco = Banco(Path(tmp) / "t.db")
            banco.definir_pares(["TESTEUSDT"])
            robo = Robo(c, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
            banco.abrir_posicao("TESTEUSDT", 1.0, 100.0, 100.0)
            robo._avaliar_par("TESTEUSDT", 102.0, banco.posicoes(), False)
            sobe = not banco.operacoes(10)
            robo._avaliar_par("TESTEUSDT", 100.1, banco.posicoes(), False)
            ops = [o for o in banco.operacoes(10) if o["lado"] == "VENDA"]
            vendeu[nome] = (sobe, ops[0]["motivo"] if ops else None, banco.obter("pico_TESTEUSDT"))
    checar(vendeu["protecao"][0] and (vendeu["protecao"][1] or "").startswith("proteção de ganho")
           and vendeu["protecao"][2] is None,
           "proteção de ganho: subiu 2% e voltou para +0,1%, então vende (e esquece o pico)")
    checar(vendeu["atual"][1] is None or not vendeu["atual"][1].startswith("proteção"),
           "sem a proteção, a regra atual não vende nesse caso")

    class BinanceConta(BinanceFalsa):
        def __init__(self):
            super().__init__()
            self.consultas = Counter()

        def precos_atuais(self, pares):
            self.consultas["precos"] += 1
            return {p: self.precos[self.i] for p in pares}

        def velas(self, par, intervalo, limite=200):
            self.consultas[f"velas_{intervalo}"] += 1
            return super().velas(par, intervalo, limite)

    cx = BinanceConta()
    comp_ex = ExchangeCompartilhada(cx)
    for _ in range(4):
        comp_ex.precos_atuais(["AUSDT", "BUSDT"])
        comp_ex.velas("AUSDT", "15m", 1000)
        comp_ex.velas("AUSDT", "15m", 5)
    checar(cx.consultas["precos"] == 1 and cx.consultas["velas_15m"] == 1,
           "carteiras da comparação dividem as mesmas consultas à Binance")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        principal = Banco(Path(tmp) / "robo_papel.db")
        principal.definir_pares(["AUSDT", "BUSDT"])
        principal.definir_ajustes(dict(ajustes_padrao(cfg), filtro_tendencia=False, maximo_posicoes_abertas=3))
        principal.con.close()
        ex = BinanceConta()
        comp = Comparacao(cfg, ex, Path(tmp) / "robo_papel.db", pasta=Path(tmp) / "comparacao")
        # Aqui cada ciclo é uma vela nova em milissegundos: sem guardar consultas entre ciclos
        comp.ex.validade_precos_s = comp.ex.validade_velas_s = -1
        while ex.i < 330:
            comp.ciclo()
            ex.avancar()
        r = resumo(Path(tmp) / "comparacao")
        checar(len(r) == len(VARIANTES) and all(x["serie"] for x in r),
               f"comparação: {len(r)} carteiras rodando com histórico de patrimônio")
        bancos = {v["id"]: b for v, b, _ in comp.carteiras}
        checar(all(b.pares([]) == ["AUSDT", "BUSDT"] and b.ajustes(ajustes_padrao(cfg))["maximo_posicoes_abertas"] == 3
                   for b in bancos.values()), "comparação usa os pares e as regras do robô principal")
        checar(any(x["compras"] for x in r), "comparação: as carteiras compram e vendem com os preços simulados")
        json.dumps(r)
        for b in bancos.values():
            b.con.close()
    from bot.painel import HTML as H2
    checar('id="compCard"' in H2 and "/api/comparacao" in H2, "painel tem o cartão da comparação")

    # 13) Estratégia ajustável no painel (velas, RSI, confirmação, stop, take, proteção) e estratégias prontas
    from bot.comparacao import estrategias_prontas
    from bot.config import AJUSTES_DE_ESTRATEGIA
    prontas = {e["id"]: e for e in estrategias_prontas(cfg)}
    combo = prontas.get("combo_1h", {}).get("valores", {})
    checar(combo.get("intervalo_vela") == "1h" and combo.get("rsi_maximo_para_comprar") == 60
           and combo.get("stop_loss_percentual") == 4.0 and combo.get("take_profit_percentual") == 8.0,
           "estratégia pronta 1h + RSI 60 + stop 4% / take 8% com os valores certos")
    checar(prontas["combo_1h"]["na_comparacao"] and not prontas["confirmacao"]["na_comparacao"]
           and [v["id"] for v in VARIANTES] == ["atual", "combo_1h", "protecao", "vela_1h", "rsi_60"],
           "a combinação entrou na comparação no lugar da confirmação (que segue como estratégia pronta)")
    for e in prontas.values():
        validar_ajustes(dict(ajustes_padrao(cfg), **e["valores"]), cfg)
    checar(True, "todas as estratégias prontas passam na validação do painel")
    ok = validar_ajustes(dict(ajustes_padrao(cfg), intervalo_vela="1h", stop_loss_percentual="3.5",
                              protecao_ganho_percentual=2, protecao_ganho_piso_percentual=0.3), cfg)
    checar(ok["intervalo_vela"] == "1h" and ok["stop_loss_percentual"] == 3.5 and ok["protecao_ganho_percentual"] == 2.0,
           "aceita velas de 1 hora, stop de 3,5% e proteção de ganho")
    for ruim in ({"intervalo_vela": "7m"}, {"rsi_maximo_para_comprar": 10}, {"stop_loss_percentual": 0},
                 {"take_profit_percentual": "muito"}, {"velas_confirmacao": 5}, {"stop_loss_percentual": True},
                 {"protecao_ganho_percentual": 2, "protecao_ganho_piso_percentual": 2},
                 {"protecao_ganho_percentual": 5, "take_profit_percentual": 4}):
        try:
            validar_ajustes(ruim, cfg)
            checar(False, f"recusa {ruim}")
        except ValueError:
            pass
    checar(True, "recusa vela inválida, RSI baixo demais, stop zero, texto, proteção sem sentido")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = BinanceConta()
        banco = Banco(Path(tmp) / "t.db")
        banco.definir_pares(["TESTEUSDT"])
        robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
        robo.ciclo()
        banco.definir_ajustes(dict(ajustes_padrao(cfg), intervalo_vela="1h", stop_loss_percentual=5.0))
        robo.ciclo()
        checar(robo.intervalo == "1h" and ex.consultas["velas_1h"] >= 1,
               "trocar o tamanho das velas no painel vale sem religar (baixa velas de 1 hora)")
        banco.abrir_posicao("TESTEUSDT", 1.0, 100.0, 100.0)
        robo._avaliar_par("TESTEUSDT", 97.0, banco.posicoes(), False)
        segue = bool(banco.posicoes())
        robo._avaliar_par("TESTEUSDT", 94.9, banco.posicoes(), False)
        checar(segue and not banco.posicoes(), "stop-loss vem do painel: com 5%, cair 3% não vende e cair 5,1% vende")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        principal = Banco(Path(tmp) / "robo_papel.db")
        principal.definir_pares(["AUSDT"])
        principal.definir_ajustes(dict(ajustes_padrao(cfg), rsi_maximo_para_comprar=40, intervalo_vela="4h",
                                       maximo_posicoes_abertas=7))
        principal.con.close()
        comp = Comparacao(cfg, BinanceConta(), Path(tmp) / "robo_papel.db", pasta=Path(tmp) / "comparacao")
        comp.sincronizar()
        aj = {v["id"]: robo.banco.ajustes(ajustes_padrao(robo.cfg)) for v, _, robo in comp.carteiras}
        checar(aj["combo_1h"]["intervalo_vela"] == "1h" and aj["combo_1h"]["rsi_maximo_para_comprar"] == 60
               and aj["atual"]["intervalo_vela"] == "15m" and aj["atual"]["rsi_maximo_para_comprar"] == 70
               and all(a["maximo_posicoes_abertas"] == 7 for a in aj.values()),
               "comparação: cada carteira mantém a própria estratégia, mas segue o máximo de posições do robô")
        for _, b, _ in comp.carteiras:
            b.con.close()
    checar(all(k in ajustes_padrao(cfg) for k in AJUSTES_DE_ESTRATEGIA) and 'id="ajPreset"' in H2
           and 'id="ajStop"' in H2 and "valoresEstrategia()" in H2,
           "painel tem a estratégia pronta e os campos de velas, RSI, stop, take e proteção")


    # 14) Filtro de mercado: não abre compras com o mercado de cripto em queda; vendas seguem normais
    from bot.config import FILTROS_MERCADO
    from bot.painel import dados_painel

    class BinanceMercado(BinanceConta):
        """Velas de 4 horas e de 1 dia em alta ou em queda, para o filtro de mercado."""
        def __init__(self, alta, falhar=False):
            super().__init__()
            self.alta, self.falhar = alta, falhar

        def velas(self, par, intervalo, limite=200):
            if intervalo in ("4h", "1d"):
                if self.falhar:
                    raise ConnectionError("sem internet")
                self.consultas[f"velas_{intervalo}"] += 1
                passo = 1.002 if self.alta else 0.998
                return [{"abertura_ms": k, "fecha": 100 * passo ** k, "fechamento_ms": 1} for k in range(limite)]
            return super().velas(par, intervalo, limite)

    def rodar_mercado(filtro, alta, falhar=False):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            ex = BinanceMercado(alta, falhar)
            banco = Banco(Path(tmp) / "t.db")
            banco.definir_pares(["TESTEUSDT"])
            banco.definir_ajustes(dict(ajustes_padrao(cfg), filtro_tendencia=False, filtro_mercado=filtro))
            robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
            while ex.i < 330:
                robo.ciclo()
                ex.avancar()
            compras = sum(1 for o in banco.operacoes(1000) if o["lado"] == "COMPRA")
            estado = banco.obter("mercado")
            painel = dados_painel(banco, "papel", ["TESTEUSDT"], "15m", cfg)
            banco.con.close()
            return compras, (json.loads(estado) if estado else None), ex.consultas, painel

    checar(ajustes_padrao(cfg)["filtro_mercado"] == "desligado", "filtro de mercado vem desligado por padrão")
    checar(validar_ajustes(dict(ajustes_padrao(cfg), filtro_mercado="btc_4h_200"), cfg)["filtro_mercado"] == "btc_4h_200",
           "painel aceita o filtro de mercado do BTC")
    try:
        validar_ajustes({"filtro_mercado": "qualquer"}, cfg)
        checar(False, "recusa filtro de mercado inválido")
    except ValueError:
        checar(True, "recusa filtro de mercado inválido")
    sem, _, _, p_sem = rodar_mercado("desligado", alta=False)
    queda, est_q, cons_q, p_q = rodar_mercado("btc_4h_200", alta=False)
    alta, est_a, _, _ = rodar_mercado("btc_4h_200", alta=True)
    checar(sem > 0 and queda == 0 and alta == sem,
           f"BTC abaixo da média 200 (4h) pausa as compras ({sem} compras sem filtro, {queda} com mercado em queda, "
           f"{alta} com mercado em alta)")
    checar(est_q and not est_q["liberado"] and "abaixo" in est_q["detalhe"] and est_a["liberado"]
           and p_q["mercado"] and not p_q["mercado"]["liberado"] and p_sem["mercado"] is None,
           "situação do mercado fica gravada para o painel")
    checar(cons_q["velas_4h"] <= 2, f"mercado consultado no máximo a cada 15 min ({cons_q['velas_4h']} consulta(s) em 270 ciclos)")
    m_q, est_m, _, _ = rodar_mercado("maioria_50d", alta=False)
    m_a, _, _, _ = rodar_mercado("maioria_50d", alta=True)
    checar(m_q == 0 and m_a > 0 and est_m["detalhe"].startswith("0 de 1"),
           "filtro pela maioria dos pares acima da média de 50 dias funciona")
    falha, est_f, _, _ = rodar_mercado("btc_4h_200", alta=True, falhar=True)
    checar(falha == 0 and not est_f["liberado"] and "segurança" in est_f["detalhe"],
           "sem conseguir consultar o mercado, não compra (por segurança)")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = BinanceMercado(alta=False)
        banco = Banco(Path(tmp) / "t.db")
        banco.definir_pares(["TESTEUSDT"])
        banco.definir_ajustes(dict(ajustes_padrao(cfg), filtro_mercado="btc_4h_200"))
        robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
        robo.ciclo()
        banco.abrir_posicao("TESTEUSDT", 1.0, 100.0, 100.0)
        robo._avaliar_par("TESTEUSDT", 97.0, banco.posicoes(), False)
        checar(not robo._mercado_ok and not banco.posicoes(), "com o mercado em queda o stop-loss continua vendendo")
        banco.con.close()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        principal = Banco(Path(tmp) / "robo_papel.db")
        principal.definir_pares(["AUSDT"])
        principal.definir_ajustes(dict(ajustes_padrao(cfg), filtro_mercado="btc_4h_200"))
        principal.con.close()
        comp = Comparacao(cfg, BinanceConta(), Path(tmp) / "robo_papel.db", pasta=Path(tmp) / "comparacao")
        comp.sincronizar()
        checar(all(robo.banco.ajustes(ajustes_padrao(robo.cfg))["filtro_mercado"] == "desligado"
                   for _, _, robo in comp.carteiras),
               "carteiras da comparação ficam sem o filtro de mercado (servem de comparação)")
        for _, b, _ in comp.carteiras:
            b.con.close()
    checar('id="ajMercado"' in H2 and all(f'value="{k}"' in H2 for k in FILTROS_MERCADO),
           "painel tem a escolha do filtro de mercado")

    # 15) Janela de configurações com seções e tema claro/escuro
    checar('<dialog id="cfg"' in H2 and all(f'data-sec="{s}"' in H2 for s in ("geral", "pares", "compra", "estrategias")),
           "configurações abrem numa janela com as seções Geral, Pares, Compra e venda e Estratégias")
    checar('name="tema"' in H2 and ":root[data-theme=dark]" in H2 and ":root:not([data-theme=light])" in H2,
           "painel tem tema claro, escuro ou igual ao sistema")
    checar('id="estrCampos"' in H2 and "Estratégia customizada" in H2,
           "estratégia pronta trava os campos; a customizada deixa todos livres")

    # 16) Ciclo e risco no painel, modo produção, chaves de API e a proteção do painel
    testar_modos_e_chaves(cfg, BinanceFalsa)


def testar_modos_e_chaves(cfg, BinanceFalsa):
    import logging
    import socket
    import threading
    import urllib.error
    import urllib.request

    import iniciar_robo
    from bot.config import (CONFIRMACAO_PRODUCAO, carregar_chaves, definir_modo, modo_no_arquivo,
                            problemas_da_chave_producao, salvar_chaves, situacao_chaves)
    from bot.corretoras import CorretoraBinance
    from bot.painel import servir

    raiz = Path(__file__).resolve().parent.parent
    # Ciclo, tamanho da compra e perda diária: editáveis no painel e usados pelo robô
    ok = validar_ajustes(dict(ajustes_padrao(cfg), verificar_a_cada_segundos=30, percentual_do_saldo_por_operacao=20,
                              perda_maxima_diaria_percentual=1), cfg)
    checar(ok["verificar_a_cada_segundos"] == 30 and ok["percentual_do_saldo_por_operacao"] == 20.0
           and ok["perda_maxima_diaria_percentual"] == 1.0, "painel aceita intervalo de 30 s, 20% por compra e 1% de perda diária")
    for ruim in ({"verificar_a_cada_segundos": 2}, {"percentual_do_saldo_por_operacao": 80},
                 {"perda_maxima_diaria_percentual": 0}):
        try:
            validar_ajustes(ruim, cfg)
            checar(False, f"recusa {ruim}")
        except ValueError:
            pass
    checar(True, "recusa ciclo de 2 s, 80% por compra e perda diária zero")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ex = BinanceFalsa()
        banco = Banco(Path(tmp) / "t.db")
        banco.definir_pares(["TESTEUSDT"])
        banco.definir_ajustes(ok)
        robo = Robo(cfg, ex, CorretoraPapel(ex, banco, 1000, 0.1), banco)
        robo._ler_ajustes()
        robo._comprar("TESTEUSDT", "teste")
        compra = banco.operacoes(10)[0]["valor_usdt"]
        banco.registrar_operacao("papel", "TESTEUSDT", "VENDA", 1, 1, 1, "teste", -15.0)
        checar(abs(compra - 200) < 1e-6 and robo._limite_diario_atingido(1000),
               f"robô usa 20% por compra ({compra:.0f} USDT) e para de comprar ao perder 1,5% com limite de 1%")
        banco.con.close()

    # Modo produção: aceito no config.json; chaves separadas por modo; chave que saca é recusada
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        arq_cfg, arq_ch = Path(tmp) / "config.json", Path(tmp) / "chaves.env"
        arq_cfg.write_text((raiz / "config.json").read_text(encoding="utf-8"), encoding="utf-8")
        original = arq_cfg.read_text(encoding="utf-8")
        definir_modo("producao", arq_cfg)
        checar(carregar_config(arq_cfg)["modo"] == "producao" and modo_no_arquivo(arq_cfg) == "producao"
               and arq_cfg.read_text(encoding="utf-8") == original.replace('"modo": "papel"', '"modo": "producao"'),
               "troca de modo mexe só na linha do modo no config.json")
        try:
            definir_modo("real", arq_cfg)
            checar(False, "recusa modo desconhecido")
        except ValueError:
            checar(True, "recusa modo desconhecido")
        arq_ch.write_text("# comentario\nOUTRA=1\nBINANCE_API_KEY=antiga\n", encoding="utf-8")
        salvar_chaves("demo", "A" * 64, "B" * 64, arq_ch)
        salvar_chaves("producao", "C" * 60 + "WXYZ", "D" * 64, arq_ch)
        texto = arq_ch.read_text(encoding="utf-8")
        checar(carregar_chaves(arq_ch, "demo") == ("A" * 64, "B" * 64)
               and carregar_chaves(arq_ch, "producao") == ("C" * 60 + "WXYZ", "D" * 64)
               and "# comentario" in texto and "OUTRA=1" in texto and "antiga" not in texto,
               "chaves da Demo e da conta real ficam separadas no chaves.env, sem apagar o resto")
        sit = situacao_chaves(arq_ch)
        checar(sit["producao"] == {"configurada": True, "final": "WXYZ"} and "D" * 10 not in json.dumps(sit),
               "situação das chaves nunca mostra a chave secreta")
        try:
            salvar_chaves("producao", "chave com espaço", "x", arq_ch)
            checar(False, "recusa chave em formato inválido")
        except ValueError:
            checar(True, "recusa chave em formato inválido")
    checar(problemas_da_chave_producao({"enableWithdrawals": True, "enableSpotAndMarginTrading": True})
           and not problemas_da_chave_producao({"enableSpotAndMarginTrading": True, "enableReading": True}),
           "chave da conta real que pode sacar é recusada; só leitura + Spot é aceita")

    class BinanceConta:
        """Conta falsa: permissões da chave configuráveis."""
        def __init__(self, url="", api_key="", api_secret="", saque=False):
            self.saque = saque

        def sincronizar_relogio(self):
            pass

        def restricoes_da_chave(self):
            return {"enableWithdrawals": self.saque, "enableSpotAndMarginTrading": True}

        def saldos(self):
            return {"USDT": 1234.5}

    log = logging.getLogger("teste")
    try:
        iniciar_robo.conferir_producao(BinanceConta(saque=True), log)
        checar(False, "robô não liga em produção com chave que pode sacar")
    except SystemExit:
        checar(True, "robô não liga em produção com chave que pode sacar")
    iniciar_robo.conferir_producao(BinanceConta(saque=False), log)
    checar(CorretoraBinance(BinanceConta(), "producao").modo == "producao", "corretora da conta real registra o modo produção")
    try:
        CorretoraBinance(BinanceConta(), "papel")
        checar(False, "corretora da Binance recusa o modo papel")
    except ValueError:
        checar(True, "corretora da Binance recusa o modo papel")

    # Painel: rotas de modo e chaves, com arquivos temporários (nunca mexe no config.json de verdade)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        arq_cfg, arq_ch = Path(tmp) / "config.json", Path(tmp) / "chaves.env"
        arq_cfg.write_text((raiz / "config.json").read_text(encoding="utf-8"), encoding="utf-8")
        banco = Banco(Path(tmp) / "p.db")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            porta = s.getsockname()[1]
        saque = {"valor": True}
        threading.Thread(target=servir, daemon=True, kwargs=dict(
            banco=banco, modo="papel", porta=porta, pares_padrao=["BTCUSDT"], intervalo_vela="15m",
            exchange=BinanceFalsa(), cfg=cfg, caminho_config=arq_cfg, caminho_chaves=arq_ch,
            criar_conexao=lambda *a: BinanceConta(saque=saque["valor"]))).start()
        base = f"http://127.0.0.1:{porta}"

        def pedir(caminho, corpo=None, cabecalhos=None):
            h = {"Content-Type": "application/json", "X-Painel": "1", **(cabecalhos or {})}
            req = urllib.request.Request(base + caminho, data=None if corpo is None else json.dumps(corpo).encode(),
                                         headers=h, method="GET" if corpo is None else "POST")
            for _ in range(50):
                try:
                    with urllib.request.urlopen(req, timeout=5) as r:
                        return r.status, json.loads(r.read() or b"{}") if "json" in r.headers.get("Content-Type", "") else {}
                except urllib.error.HTTPError as e:
                    return e.code, json.loads(e.read() or b"{}")
                except urllib.error.URLError:
                    import time
                    time.sleep(0.1)  # servidor ainda subindo
            raise RuntimeError("painel de teste não respondeu")

        st, _ = pedir("/api/modo", {"modo": "producao", "confirmacao": CONFIRMACAO_PRODUCAO})
        st2, _ = pedir("/api/chaves", {"modo": "producao", "api_key": "E" * 60 + "QRST", "secret": "F" * 64},
                       {"X-Painel": "0"})
        checar(st == 400 and st2 == 403, "painel não liga produção sem chaves e recusa pedido sem o cabeçalho do painel")
        st, d = pedir("/api/chaves", {"modo": "producao", "api_key": "E" * 60 + "QRST", "secret": "F" * 64})
        st_d, dados = pedir("/api/dados")
        checar(st == 200 and "F" * 10 not in json.dumps(d) and "F" * 10 not in json.dumps(dados)
               and "E" * 10 not in json.dumps(dados) and dados["chaves"]["producao"]["final"] == "QRST",
               "painel salva as chaves e nunca devolve a chave secreta nem a API Key inteira")
        st, d = pedir("/api/modo", {"modo": "producao", "confirmacao": "sim"})
        checar(st == 400 and modo_no_arquivo(arq_cfg) == "papel", "produção exige a frase de confirmação")
        st, d = pedir("/api/modo", {"modo": "producao", "confirmacao": CONFIRMACAO_PRODUCAO.lower()})
        checar(st == 200 and modo_no_arquivo(arq_cfg) == "producao" and "religar" not in d["aviso"].lower()
               and dados["modo_arquivo"] == "papel", "com chaves e a frase certa, o modo produção é salvo no config.json")
        st, d = pedir("/api/chaves/testar", {"modo": "producao"})
        saque["valor"] = False
        st2, d2 = pedir("/api/chaves/testar", {"modo": "producao"})
        checar(not d["ok"] and "SACAR" in d["mensagem"] and d2["ok"] and "1.234,50" in d2["mensagem"],
               "testar chave avisa quando ela pode sacar e mostra o saldo quando está segura")
        st, _ = pedir("/api/dados", cabecalhos={"Host": f"site-malicioso.com:{porta}"})
        st2, _ = pedir("/api/modo", {"modo": "papel"}, {"Host": f"site-malicioso.com:{porta}"})
        checar(st == 403 and st2 == 403, "painel recusa pedidos de outro endereço (proteção contra sites maliciosos)")
        banco.con.close()


if __name__ == "__main__":
    main()
