"""Registro de operações, posições e evolução do saldo em um banco SQLite local."""
import json
import sqlite3
import time
from datetime import datetime, timezone


class Banco:
    def __init__(self, caminho):
        self.con = sqlite3.connect(caminho, check_same_thread=False, timeout=15)
        self.con.row_factory = sqlite3.Row
        self.con.executescript("""
        CREATE TABLE IF NOT EXISTS operacoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quando TEXT, modo TEXT, par TEXT, lado TEXT,
            quantidade REAL, preco REAL, valor_usdt REAL,
            motivo TEXT, lucro_usdt REAL, id_ordem TEXT
        );
        CREATE TABLE IF NOT EXISTS posicoes (
            par TEXT PRIMARY KEY, quantidade REAL, preco_entrada REAL,
            valor_entrada_usdt REAL, aberta_em TEXT
        );
        CREATE TABLE IF NOT EXISTS patrimonio (
            quando TEXT, total_usdt REAL
        );
        CREATE TABLE IF NOT EXISTS estado (
            chave TEXT PRIMARY KEY, valor TEXT
        );
        """)
        self.con.commit()

    @staticmethod
    def agora():
        return datetime.now(timezone.utc).isoformat(timespec="seconds")

    # ---- operações ----
    def registrar_operacao(self, modo, par, lado, qtd, preco, valor, motivo, lucro=None, id_ordem=""):
        self.con.execute(
            "INSERT INTO operacoes (quando, modo, par, lado, quantidade, preco, valor_usdt, motivo, lucro_usdt, id_ordem)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (self.agora(), modo, par, lado, qtd, preco, valor, motivo, lucro, str(id_ordem)))
        self.con.commit()

    def operacoes(self, limite=200):
        return [dict(r) for r in self.con.execute(
            "SELECT * FROM operacoes ORDER BY id DESC LIMIT ?", (limite,))]

    def operacoes_do_par(self, par, limite=500):
        """Operações de um par, da mais antiga para a mais nova."""
        linhas = self.con.execute(
            "SELECT * FROM operacoes WHERE par=? ORDER BY id DESC LIMIT ?", (par, limite)).fetchall()
        return [dict(r) for r in reversed(linhas)]

    def lucro_do_dia(self):
        hoje = datetime.now(timezone.utc).date().isoformat()
        r = self.con.execute(
            "SELECT COALESCE(SUM(lucro_usdt),0) FROM operacoes WHERE quando LIKE ? AND lucro_usdt IS NOT NULL",
            (hoje + "%",)).fetchone()
        return r[0]

    # ---- posições ----
    def abrir_posicao(self, par, qtd, preco, valor):
        self.con.execute("INSERT OR REPLACE INTO posicoes VALUES (?,?,?,?,?)",
                         (par, qtd, preco, valor, self.agora()))
        self.con.commit()

    def fechar_posicao(self, par):
        self.con.execute("DELETE FROM posicoes WHERE par=?", (par,))
        self.con.commit()

    def posicoes(self):
        return {r["par"]: dict(r) for r in self.con.execute("SELECT * FROM posicoes")}

    # ---- patrimônio e estado ----
    def registrar_patrimonio(self, total):
        self.con.execute("INSERT INTO patrimonio VALUES (?,?)", (self.agora(), total))
        self.con.commit()

    def historico_patrimonio(self, limite=2000):
        linhas = self.con.execute(
            "SELECT * FROM patrimonio ORDER BY rowid DESC LIMIT ?", (limite,)).fetchall()
        return [dict(r) for r in reversed(linhas)]

    def patrimonio_entre(self, de, ate):
        """Registros de patrimônio entre duas datas ISO (UTC), em ordem cronológica."""
        linhas = self.con.execute(
            "SELECT * FROM patrimonio WHERE quando >= ? AND quando <= ? ORDER BY rowid",
            (de, ate)).fetchall()
        return [dict(r) for r in linhas]

    def definir(self, chave, valor):
        self.con.execute("INSERT OR REPLACE INTO estado VALUES (?,?)", (chave, str(valor)))
        self.con.commit()

    def apagar(self, chave):
        self.con.execute("DELETE FROM estado WHERE chave=?", (chave,))
        self.con.commit()

    def apagar_prefixo(self, prefixo):
        """Apaga todas as chaves que começam com o prefixo (ex.: 'ultima_vela_')."""
        padrao = prefixo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        self.con.execute("DELETE FROM estado WHERE chave LIKE ? ESCAPE '\\'", (padrao,))
        self.con.commit()

    def obter(self, chave, padrao=None):
        r = self.con.execute("SELECT valor FROM estado WHERE chave=?", (chave,)).fetchone()
        return r[0] if r else padrao

    # ---- pares analisados (editáveis pelo painel) ----
    def pares(self, padrao):
        bruto = self.obter("pares")
        if bruto is None:
            self.definir_pares(padrao)
            return list(padrao)
        return json.loads(bruto)

    def definir_pares(self, lista):
        self.definir("pares", json.dumps(list(lista)))

    # ---- regras da estratégia editáveis pelo painel ----
    def ajustes(self, padrao):
        """Valores salvos no painel por cima dos padrões do config.json."""
        d = dict(padrao)
        bruto = self.obter("ajustes")
        if bruto:
            d.update({k: v for k, v in json.loads(bruto).items() if k in padrao})
        return d

    def definir_ajustes(self, ajustes):
        self.definir("ajustes", json.dumps(ajustes))
