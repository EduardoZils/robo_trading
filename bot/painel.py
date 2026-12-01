"""Painel local no navegador (http://localhost:8050).
Mostra os resultados e permite escolher os pares analisados. Nunca envia ordens."""
import json
import re
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .comparacao import estrategias_prontas, resumo as resumo_comparacao
from .config import (CONFIRMACAO_PRODUCAO, MODOS, NOMES_CHAVES, URL_PRODUCAO, ajustes_padrao, carregar_chaves,
                     definir_modo, modo_no_arquivo, problemas_da_chave_producao, salvar_chaves, situacao_chaves,
                     validar_ajustes)
from .exchange import BinanceDemo, ErroBinance
from .indicadores import media_movel_exponencial
from .mercado import bolsa_aberta_ms, situacao_bolsa
from .motor import VELAS_HISTORICO, intervalo_em_ms

MAX_PARES = 20

HTML = r"""<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Robô de trading — painel</title>
<script>try{const t=localStorage.getItem('tema');if(t==='claro'||t==='escuro')document.documentElement.dataset.theme=t==='claro'?'light':'dark';}catch(e){}</script>
<style>
:root{color-scheme:light dark}:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
:root{--bg:#f7f7f5;--card:#fff;--txt:#1f1f1d;--mut:#6b6a65;--bd:#e3e1da;--pos:#2f7d32;--neg:#b3261e;--line:#2563eb;--acc:#2563eb;
--b-buy:#e5f3e6;--t-buy:#1e5e22;--b-sell:#fbe7e5;--t-sell:#8c1d17;--b-wait:#efeee9;--t-wait:#55544f;--b-acc:#e6eefc;--t-acc:#1d4ed8}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#1b1b1a;--card:#242422;--txt:#ecebe6;--mut:#a3a29c;--bd:#3a3936;--pos:#7cc47f;--neg:#f2827a;--line:#7aa7ff;--acc:#7aa7ff;
--b-buy:#1f3a21;--t-buy:#a6dca9;--b-sell:#43201d;--t-sell:#f5aaa4;--b-wait:#33322f;--t-wait:#c9c8c2;--b-acc:#1e2a45;--t-acc:#a9c4ff}}:root[data-theme=dark]{--bg:#1b1b1a;--card:#242422;--txt:#ecebe6;--mut:#a3a29c;--bd:#3a3936;--pos:#7cc47f;--neg:#f2827a;--line:#7aa7ff;--acc:#7aa7ff;
--b-buy:#1f3a21;--t-buy:#a6dca9;--b-sell:#43201d;--t-sell:#f5aaa4;--b-wait:#33322f;--t-wait:#c9c8c2;--b-acc:#1e2a45;--t-acc:#a9c4ff}
body{margin:0;font-family:system-ui,sans-serif;background:var(--bg);color:var(--txt)}
main{max-width:1100px;margin:auto;padding:24px}h1{font-size:20px;font-weight:600;margin:0 0 4px}
.topo{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}
.sub{color:var(--mut);font-size:13px;margin-bottom:20px}
.kpis,.carteira,.decisoes{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}
.kpis{margin-bottom:16px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px}
.k{font-size:12px;color:var(--mut)}.v{font-size:22px;font-weight:600;margin-top:4px}
.s{font-size:13px;color:var(--mut);margin-top:6px;line-height:1.5}
.pos{color:var(--pos)}.neg{color:var(--neg)}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--bd)}
th{color:var(--mut);font-weight:500}h2{font-size:15px;font-weight:600;margin:0 0 12px}
.grid{display:grid;grid-template-columns:1fr;gap:16px}
.graf-box{position:relative}#graf{width:100%;height:280px;display:block;touch-action:pan-y}
#graf .eixo{fill:var(--mut);font-size:11px}#graf .grade{stroke:var(--bd);stroke-width:1}
#graf .titulo-eixo{fill:var(--mut);font-size:12px;font-weight:500}
.tip{position:absolute;pointer-events:none;background:var(--card);border:1px solid var(--bd);border-radius:8px;
padding:7px 10px;font-size:12px;line-height:1.5;white-space:nowrap;box-shadow:0 2px 8px rgba(0,0,0,.12);display:none;z-index:2}
.tip b{font-size:14px}
.graf-ctrl{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-bottom:8px}
.graf-ctrl button{padding:4px 10px;font-size:12px}.graf-ctrl .sep{width:1px;height:18px;background:var(--bd);margin:0 4px}
.graf-ctrl button.ativo{background:var(--b-acc);color:var(--t-acc);border-color:var(--acc)}
#graf{user-select:none;-webkit-user-select:none}#graf.arrastavel{cursor:grab}#graf.arrastando{cursor:grabbing}
.tag{font-size:11px;padding:2px 8px;border-radius:99px;border:1px solid var(--bd);color:var(--mut)}
.acao{display:inline-block;font-size:13px;font-weight:600;padding:4px 12px;border-radius:99px;margin:8px 0}
.COMPRAR{background:var(--b-buy);color:var(--t-buy)}.VENDER{background:var(--b-sell);color:var(--t-sell)}.AGUARDAR{background:var(--b-wait);color:var(--t-wait)}
.dec .par{font-size:15px;font-weight:600}.motivo{font-size:14px;line-height:1.5;margin:4px 0 10px}
button{font:inherit;font-size:13px;border:1px solid var(--bd);background:var(--card);color:var(--txt);border-radius:8px;padding:7px 14px;cursor:pointer}
button:hover{border-color:var(--mut)}button.prim{background:var(--acc);border-color:var(--acc);color:#fff}
button:disabled{opacity:.5;cursor:default}
input{font:inherit;font-size:14px;border:1px solid var(--bd);background:var(--bg);color:var(--txt);border-radius:8px;padding:7px 10px;flex:1;min-width:200px}
dialog#cfg{padding:0;border:1px solid var(--bd);border-radius:14px;background:var(--card);color:var(--txt);
width:min(980px,calc(100vw - 32px));max-width:none;max-height:calc(100dvh - 48px);box-shadow:0 12px 48px rgba(0,0,0,.35)}
dialog#cfg::backdrop{background:rgba(0,0,0,.5)}
.dlg{display:flex;flex-direction:column;height:min(720px,calc(100dvh - 48px))}
.dlg-topo{display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--bd)}
.dlg-topo h2{margin:0;font-size:17px;flex:1}
.dlg-topo .fechar{border:0;background:transparent;font-size:24px;line-height:1;padding:2px 10px;color:var(--mut)}
.dlg-topo .fechar:hover{color:var(--txt)}
.pend{font-size:12px;font-weight:600;padding:3px 10px;border-radius:99px;background:var(--b-wait);color:var(--t-wait)}
.dlg-corpo{display:flex;flex:1;min-height:0}
.dlg-conteudo{flex:1;min-width:0;overflow-y:auto;padding:20px 24px 28px}
.dlg-conteudo>section>h2{font-size:17px;margin-bottom:4px}
.dlg-conteudo>section>.intro{font-size:13px;color:var(--mut);margin:0 0 6px;line-height:1.5}
.dlg-conteudo h3{font-size:14px;font-weight:600;margin:22px 0 0;padding-top:16px;border-top:1px solid var(--bd)}
.dlg-conteudo h3.primeiro{border:0;padding-top:0;margin-top:14px}
.dlg-menu{order:-1;width:210px;flex:none;border-right:1px solid var(--bd);padding:14px 10px;display:flex;flex-direction:column;gap:4px;background:var(--bg)}
.dlg-menu button{text-align:left;border:0;background:transparent;padding:10px 12px;border-radius:8px;display:flex;align-items:center;gap:10px;font-size:14px}
.dlg-menu button:hover{background:var(--card)}
.dlg-menu button.ativo{background:var(--b-acc);color:var(--t-acc);font-weight:600}
.dlg-menu button .ic{width:18px;text-align:center;opacity:.85}
.dlg-menu button .ponto{margin-left:auto;width:8px;height:8px;border-radius:50%;background:var(--acc);display:none}
.dlg-menu button.sujo .ponto{display:block}
.dlg-rodape{display:flex;align-items:center;gap:12px;padding:12px 18px;border-top:1px solid var(--bd);flex-wrap:wrap}
.dlg-rodape .msg,.dlg-rodape .s{margin:0;flex:1;min-width:200px}
.dlg-rodape .msg:empty{display:none}
.dlg a{color:var(--acc)}
.temas{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.tema{position:relative;display:flex;flex-direction:column;gap:8px;align-items:center;border:1px solid var(--bd);border-radius:10px;padding:10px;cursor:pointer;font-size:13px;width:128px;background:var(--card)}
.tema:has(input:checked){border-color:var(--acc);box-shadow:inset 0 0 0 1px var(--acc);font-weight:600}
.tema input{position:absolute;opacity:0;pointer-events:none}
.tema:has(input:focus-visible){outline:2px solid var(--acc);outline-offset:2px}
.tema .amostra{width:100%;height:54px;border-radius:6px;border:1px solid var(--bd);display:flex;overflow:hidden}
.tema .amostra i{flex:1}
.info-lista{display:grid;grid-template-columns:auto 1fr;gap:6px 16px;font-size:13px;margin:12px 0 0}
.info-lista dt{color:var(--mut)}.info-lista dd{margin:0}
fieldset#estrCampos{border:0;padding:0;margin:0;min-width:0}
fieldset#estrCampos:disabled{opacity:.6}
.venda-lista{margin:10px 0 0;padding-left:20px;font-size:14px;line-height:1.7}
.modos{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin-top:12px}
.modo-op{position:relative;display:flex;flex-direction:column;gap:4px;border:1px solid var(--bd);border-radius:10px;padding:12px;cursor:pointer;font-size:13px;line-height:1.45;background:var(--card)}
.modo-op b{font-size:14px}.modo-op span{color:var(--mut)}
.modo-op input{position:absolute;opacity:0;pointer-events:none}
.modo-op:has(input:checked){border-color:var(--acc);box-shadow:inset 0 0 0 1px var(--acc)}
.modo-op.perigo:has(input:checked){border-color:var(--neg);box-shadow:inset 0 0 0 1px var(--neg)}
.modo-op.perigo>b{color:var(--neg)}
.modo-op:has(input:focus-visible){outline:2px solid var(--acc);outline-offset:2px}
.alerta{margin-top:12px;padding:12px 14px;border-radius:10px;border:1px solid var(--neg);background:var(--b-sell);color:var(--t-sell);font-size:13px;line-height:1.5}
.alerta input{min-width:0}
button.perigo{background:var(--neg);border-color:var(--neg);color:#fff}
.chaves{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:12px}
.chave-card{border:1px solid var(--bd);border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:8px}
.chave-card input{min-width:0;flex:none;width:100%;box-sizing:border-box}
.chave-card .msg{margin-top:0}
.chave-topo{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:14px}
.chave-st{font-size:12px;color:var(--mut)}.chave-st.pos{color:var(--pos)}
.tag.real{background:var(--neg);border-color:var(--neg);color:#fff;font-weight:600}
@media(max-width:720px){
 dialog#cfg{width:100vw;height:100dvh;max-height:100dvh;margin:0;border-radius:0;border:0}
 .dlg{height:100dvh}
 .dlg-corpo{flex-direction:column}
 .dlg-menu{width:auto;flex-direction:row;overflow-x:auto;border-right:0;border-bottom:1px solid var(--bd);padding:8px}
 .dlg-menu button{white-space:nowrap;padding:8px 12px}
 .dlg-conteudo{padding:16px}
}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.chip{display:inline-flex;align-items:center;gap:6px;background:var(--b-acc);color:var(--t-acc);border-radius:99px;padding:5px 6px 5px 12px;font-size:13px;font-weight:600}
.chip button{border:0;background:transparent;color:inherit;padding:0 6px;font-size:16px;line-height:1}
.chip.saida{background:var(--b-wait);color:var(--t-wait)}
.sug{border-radius:99px;padding:4px 10px;font-size:12px;margin:4px 6px 0 0}
.linha{display:flex;gap:8px;flex-wrap:wrap}
.msg{font-size:13px;margin-top:10px;min-height:18px}.msg.erro{color:var(--neg)}.msg.ok{color:var(--pos)}
.mini{font-size:10px;font-weight:600;text-transform:uppercase;letter-spacing:.03em;padding:1px 6px;border-radius:99px;background:var(--card);color:var(--mut)}
.opc{display:flex;gap:10px;align-items:flex-start;font-size:14px;line-height:1.7;margin-top:14px;cursor:pointer}
.opc input[type=checkbox]{flex:none;min-width:0;width:17px;height:17px;margin:4px 0 0;padding:0;accent-color:var(--acc)}
.opc input[type=number]{flex:none;min-width:0;width:72px;padding:2px 6px;font-size:14px}
.opc select{font:inherit;font-size:14px;border:1px solid var(--bd);background:var(--bg);color:var(--txt);border-radius:8px;padding:2px 6px;max-width:100%}
#ajPreset{min-width:0;width:100%;max-width:420px;margin-top:4px;padding:6px 8px}
.opc+.s{margin:2px 0 0 27px}
.cfg-sec{border-top:1px solid var(--bd);margin-top:18px;padding-top:16px}
:root{--v1:#2a78d6;--v2:#eb6834;--v3:#1baf7a;--v4:#eda100;--v5:#e87ba4}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--v1:#3987e5;--v2:#d95926;--v3:#199e70;--v4:#c98500;--v5:#d55181}}:root[data-theme=dark]{--v1:#3987e5;--v2:#d95926;--v3:#199e70;--v4:#c98500;--v5:#d55181}
#gcomp{width:100%;height:300px;display:block;touch-action:pan-y}
#gcomp .eixo{fill:var(--mut);font-size:11px}#gcomp .grade{stroke:var(--bd);stroke-width:1}
#gcomp .titulo-eixo{fill:var(--mut);font-size:12px;font-weight:500}
#compTab tr.lin{cursor:pointer}#compTab tr.lin:hover td{background:var(--bg)}#compTab tr.sel td{background:var(--b-acc)}
#compTab td:nth-child(n+2),#compTab th:nth-child(n+2){text-align:right;white-space:nowrap}
.cor{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:8px;vertical-align:-1px}
.ctip-l{display:flex;justify-content:space-between;gap:14px}
:root{--c-rap:#c2410c;--c-len:#7c3aed;--c-lon:#8a8983;--pregao:rgba(37,99,235,.07)}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--c-rap:#fbbf24;--c-len:#c4b5fd;--c-lon:#9a9993;--pregao:rgba(122,167,255,.10)}}:root[data-theme=dark]{--c-rap:#fbbf24;--c-len:#c4b5fd;--c-lon:#9a9993;--pregao:rgba(122,167,255,.10)}
.carteira .clic{cursor:pointer;transition:border-color .15s}.carteira .clic:hover{border-color:var(--mut)}
.carteira .clic:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.carteira .clic.sel{border-color:var(--acc);box-shadow:inset 0 0 0 1px var(--acc)}
.ver{font-size:12px;font-weight:600;color:var(--acc);margin-top:8px}
#gvel{width:100%;height:340px;display:block;touch-action:pan-y;user-select:none;-webkit-user-select:none}
#gvel .eixo{fill:var(--mut);font-size:11px}#gvel .grade{stroke:var(--bd);stroke-width:1}
#gvel .titulo-eixo{fill:var(--mut);font-size:12px;font-weight:500}
#gvel.arrastavel{cursor:grab}#gvel.arrastando{cursor:grabbing}
.legenda{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12px;color:var(--mut);margin:2px 0 8px}
.legenda i{display:inline-block;width:20px;height:0;vertical-align:middle;margin-right:6px}
.legenda i.faixa{height:10px;background:var(--pregao);border:1px solid var(--bd)}
</style></head><body><main>
<div class="topo"><div><h1>Robô de trading <span class="tag" id="modo">—</span></h1>
<div class="sub" id="sub">Carregando…</div></div>
<button id="btnCfg" onclick="abrirCfg()" aria-haspopup="dialog">⚙ Configurações</button></div>

<dialog id="cfg" aria-labelledby="cfgTit">
<div class="dlg">
 <div class="dlg-topo"><h2 id="cfgTit">Configurações</h2>
  <span class="pend" id="cfgPend" hidden>Alterações não salvas</span>
  <button class="fechar" onclick="fecharCfg()" aria-label="Fechar configurações" title="Fechar (Esc)">×</button></div>
 <div class="dlg-corpo">
  <div class="dlg-conteudo">

  <section data-sec="geral">
   <h2>Geral</h2>
   <p class="intro">Aparência do painel, modo de operação, chaves de API e os limites de cada ciclo do robô.</p>

   <h3 class="primeiro">Tema</h3>
   <div class="temas" role="radiogroup" aria-label="Tema do painel">
    <label class="tema"><input type="radio" name="tema" value="sistema">
     <span class="amostra"><i style="background:#f7f7f5"></i><i style="background:#1b1b1a"></i></span>Igual ao sistema</label>
    <label class="tema"><input type="radio" name="tema" value="claro">
     <span class="amostra"><i style="background:#f7f7f5"></i></span>Claro</label>
    <label class="tema"><input type="radio" name="tema" value="escuro">
     <span class="amostra"><i style="background:#1b1b1a"></i></span>Escuro</label>
   </div>
   <div class="s">Vale na hora e fica guardado só neste navegador. "Igual ao sistema" acompanha o modo claro ou escuro do Windows (ou do celular).</div>

   <h3>Modo de operação</h3>
   <div class="modos" role="radiogroup" aria-label="Modo de operação">
    <label class="modo-op"><input type="radio" name="modoOp" value="papel">
     <b>Papel</b><span>Simula as ordens neste computador, com 1.000 USDT fictícios. Não precisa de chaves.</span></label>
    <label class="modo-op"><input type="radio" name="modoOp" value="demo">
     <b>Demo</b><span>Envia ordens para a conta Demo da Binance (dinheiro fictício). Precisa das chaves da Demo.</span></label>
    <label class="modo-op perigo"><input type="radio" name="modoOp" value="producao">
     <b>Produção</b><span>Envia ordens para a sua conta real da Binance: <b>dinheiro de verdade</b>. Precisa das chaves da conta real.</span></label>
   </div>
   <div class="s" id="modoInfo"></div>
   <div class="alerta" id="confProd" hidden>
    <b>Atenção: no modo Produção o robô compra e vende com o seu dinheiro.</b> Ele pode perder dinheiro, e os testes
    no papel não garantem resultado. Ao ligar, o robô confere a chave e se recusa a operar se ela puder sacar ou transferir.
    <label style="display:block;margin-top:10px">Para confirmar, digite <b>__CONFIRMACAO_PRODUCAO__</b>:
     <input id="confProdTxt" autocomplete="off" spellcheck="false" style="display:block;width:100%;margin-top:6px"></label>
   </div>
   <div class="linha" style="margin-top:12px"><button class="prim" id="btnModo" onclick="trocarModo()" disabled>Trocar de modo</button></div>
   <div class="msg" id="msgModo"></div>

   <h3>Chaves de API</h3>
   <div class="s">Ficam só no arquivo <code>chaves.env</code> deste computador (ele nunca vai para o GitHub). O painel nunca mostra
   a chave secreta de volta. Crie as chaves só com <b>leitura</b> e <b>negociação Spot</b>: <b>nunca</b> ative saque nem transferências.</div>
   <div class="chaves">
    <div class="chave-card">
     <div class="chave-topo"><b>Conta Demo</b><span class="chave-st" id="chStDemo">—</span></div>
     <div class="s" style="margin-top:2px">Crie em demo.binance.com → perfil → Demo Trading API.</div>
     <input id="chKeyDemo" placeholder="API Key" autocomplete="off" spellcheck="false" aria-label="API Key da conta Demo">
     <input id="chSecDemo" type="password" placeholder="Secret Key" autocomplete="new-password" spellcheck="false" aria-label="Secret Key da conta Demo">
     <div class="linha"><button class="prim" onclick="salvarChaves('demo')">Salvar chaves</button>
      <button onclick="testarChaves('demo')">Testar</button></div>
     <div class="msg" id="chMsgDemo"></div>
    </div>
    <div class="chave-card perigo">
     <div class="chave-topo"><b>Conta real (Produção)</b><span class="chave-st" id="chStProducao">—</span></div>
     <div class="s" style="margin-top:2px">Crie em binance.com → Gerenciamento de API. Recomendado: restringir ao IP deste computador.</div>
     <input id="chKeyProducao" placeholder="API Key" autocomplete="off" spellcheck="false" aria-label="API Key da conta real">
     <input id="chSecProducao" type="password" placeholder="Secret Key" autocomplete="new-password" spellcheck="false" aria-label="Secret Key da conta real">
     <div class="linha"><button class="prim" onclick="salvarChaves('producao')">Salvar chaves</button>
      <button onclick="testarChaves('producao')">Testar</button></div>
     <div class="msg" id="chMsgProducao"></div>
    </div>
   </div>

   <h3>Ciclo e risco</h3>
   <label class="opc sem-caixa"><span><b>Intervalo entre os ciclos:</b> o robô confere os preços a cada
    <input type="number" id="ajCiclo" min="5" max="300" step="1" aria-label="Intervalo entre os ciclos em segundos"> segundos.</span></label>
   <div class="s">É também de quanto em quanto tempo o stop-loss e o take-profit são conferidos. Intervalos curtos reagem
   mais rápido; muito curtos fazem mais consultas à Binance.</div>
   <label class="opc sem-caixa"><span><b>Tamanho de cada compra:</b>
    <input type="number" id="ajPct" min="0.5" max="50" step="0.5" aria-label="Porcentagem do saldo livre em cada compra"> % do dinheiro livre.</span></label>
   <div class="s">Ex.: com 1.000 USDT livres e 10%, a compra é de 100 USDT. A próxima usa 10% do que sobrou.</div>
   <label class="opc sem-caixa"><span><b>Limite de perda diária:</b> se perder
    <input type="number" id="ajPerda" min="0.5" max="50" step="0.5" aria-label="Limite de perda diária em porcentagem"> % no dia, para de comprar até o dia seguinte.</span></label>
   <div class="s">Conta só as vendas já feitas no dia (o dia vira às 21h de Brasília). Vendas continuam funcionando.
   Estes três valores são salvos com o botão <b>Salvar regras</b>, aqui embaixo, e valem sem religar o robô.</div>

   <h3>Sobre o robô</h3>
   <dl class="info-lista">
    <dt>Modo em uso</dt><dd id="infoModo">—</dd>
    <dt>Último ciclo</dt><dd id="infoCiclo">—</dd>
    <dt>Velas da estratégia</dt><dd id="infoVela">—</dd>
   </dl>
  </section>

  <section data-sec="pares" hidden>
   <h2>Pares analisados</h2>
   <p class="intro">As moedas e ações tokenizadas que o robô acompanha. A troca é salva na hora.</p>
   <div class="chips" id="chips" style="margin-top:12px"></div>
   <div class="linha">
    <input id="busca" list="lista" placeholder="Digite um ativo ou par, ex.: ETH, SOL ou ETHUSDT" autocomplete="off">
    <datalist id="lista"></datalist>
    <button class="prim" onclick="adicionar()">Adicionar</button>
   </div>
   <div class="s" id="sugestoes"></div>
   <div class="msg" id="msg"></div>
   <div class="s">A troca vale no próximo ciclo do robô (até 15 s), sem precisar religar. Máximo de __MAX_PARES__ pares.
   Um par novo já começa com o histórico de cerca de 1000 velas (uns 10 dias), então pode ser analisado na hora.
   Se remover um par com posição aberta, o robô continua cuidando dela até vender, mas não compra mais nele.</div>
  </section>

  <section data-sec="compra" hidden>
   <h2>Compra e venda</h2>
   <p class="intro">Regras que valem para qualquer estratégia. Salve com o botão <b>Salvar regras</b>, aqui embaixo.</p>
   <h3 class="primeiro">Quando o robô pode comprar</h3>
   <label class="opc"><input type="checkbox" id="ajTend">
    <span><b>Filtro de tendência:</b> só comprar quando o preço estiver acima da média das últimas
    <input type="number" id="ajMedia" min="50" max="500" step="1" aria-label="Número de velas da média de tendência"> velas.</span></label>
   <div class="s">Com velas de 15 minutos, 200 velas são cerca de 2 dias. A ideia é só entrar quando a tendência de fundo
   for de alta e evitar as compras em mercado de lado ou em queda. Não bloqueia vendas.</div>
   <label class="opc sem-caixa"><span><b>Filtro de mercado:</b>
    <select id="ajMercado" aria-label="Filtro de mercado">
     <option value="desligado">Desligado</option>
     <option value="btc_4h_200">BTC acima da média de 200 velas de 4 horas (uns 33 dias)</option>
     <option value="maioria_50d">Mais da metade dos pares acima da média de 50 dias</option></select></span></label>
   <div class="s" id="mercadoInfo"></div>
   <label class="opc"><input type="checkbox" id="ajPregao">
    <span><b>Ações tokenizadas só compram no horário da bolsa americana</b>: segunda a sexta, das 9h30 às 16h00 de Nova York,
    fora os feriados da bolsa.</span></label>
   <div class="s" id="bolsaInfo"></div>
   <h3>Quanto comprar</h3>
   <label class="opc"><span><b>Máximo de posições abertas ao mesmo tempo:</b>
    <input type="number" id="ajPos" min="1" max="10" step="1" aria-label="Máximo de posições abertas ao mesmo tempo"> moedas.</span></label>
   <div class="s" id="posInfo"></div>
   <h3>Quando o robô vende</h3>
   <div class="s">O robô vende a posição inteira quando acontece a primeira destas situações:</div>
   <ul class="venda-lista" id="vendaInfo"></ul>
   <div class="s">Stop-loss, take-profit e proteção de ganho fazem parte da estratégia e são ajustados em
   <a href="#" onclick="mostrarSec('estrategias');return false">Estratégias</a>. Eles são conferidos a cada 15 segundos,
   sem esperar a vela fechar, e valem também para as posições que já estão abertas.</div>
  </section>

  <section data-sec="estrategias" hidden>
   <h2>Estratégias</h2>
   <p class="intro">Escolha uma estratégia pronta ou monte a sua com <b>Estratégia customizada</b>.
   Salve com o botão <b>Salvar regras</b>, aqui embaixo.</p>
   <label class="opc sem-caixa" style="display:block"><b>Estratégia:</b><br>
    <select id="ajPreset" aria-label="Estratégia"></select></label>
   <div class="s" id="presetInfo"></div>
   <fieldset id="estrCampos">
   <h3>Velas e sinal de compra</h3>
   <label class="opc sem-caixa"><span><b>Tamanho das velas:</b>
    <select id="ajIntervalo" aria-label="Tamanho das velas">
     <option value="15m">15 minutos</option><option value="30m">30 minutos</option>
     <option value="1h">1 hora</option><option value="4h">4 horas</option></select></span></label>
   <div class="s" id="intervaloInfo"></div>
   <label class="opc sem-caixa"><span><b>RSI máximo para comprar:</b>
    <input type="number" id="ajRsi" min="30" max="100" step="1" aria-label="RSI máximo para comprar"></span></label>
   <div class="s">Não compra se o RSI estiver nesse valor ou acima: o preço já subiu demais e tende a corrigir. Menor = mais exigente, menos compras.</div>
   <label class="opc sem-caixa"><span><b>Velas de confirmação:</b>
    <input type="number" id="ajConf" min="0" max="3" step="1" aria-label="Velas de confirmação"></span></label>
   <div class="s">0 = compra na vela do cruzamento. 1 ou mais = espera a média rápida continuar acima da lenta por essas velas antes de comprar.</div>
   <h3>Saídas de proteção</h3>
   <label class="opc sem-caixa"><span><b>Stop-loss:</b> vende se o preço cair
    <input type="number" id="ajStop" min="0.5" max="20" step="0.1" aria-label="Stop-loss em porcentagem"> % desde a compra.</span></label>
   <label class="opc sem-caixa"><span><b>Take-profit:</b> vende se o preço subir
    <input type="number" id="ajTake" min="0.5" max="50" step="0.1" aria-label="Take-profit em porcentagem"> % desde a compra.</span></label>
   <div class="s" id="stopInfo"></div>
   <label class="opc"><input type="checkbox" id="ajProt">
    <span><b>Proteção de ganho:</b> depois de subir
    <input type="number" id="ajProtG" min="0.1" max="20" step="0.1" aria-label="Alta que liga a proteção, em porcentagem"> %,
    vende se o preço voltar para
    <input type="number" id="ajProtP" min="0" max="10" step="0.1" aria-label="Ponto de venda da proteção, em porcentagem"> %.</span></label>
   <div class="s">Evita que uma operação que já estava no lucro termine no prejuízo. Também pode cortar operações que voltariam a subir.</div>
   </fieldset>
   <div class="s" style="margin-top:18px">As carteiras da comparação não mudam: cada uma segue a própria estratégia e fica sem o
   filtro de mercado, para servir de comparação.</div>
  </section>

  </div>
  <nav class="dlg-menu" aria-label="Seções das configurações">
   <button data-sec="geral" onclick="mostrarSec('geral')"><span class="ic" aria-hidden="true">◐</span>Geral<span class="ponto" title="Alterações não salvas"></span></button>
   <button data-sec="pares" onclick="mostrarSec('pares')"><span class="ic" aria-hidden="true">◎</span>Pares</button>
   <button data-sec="compra" onclick="mostrarSec('compra')"><span class="ic" aria-hidden="true">⇅</span>Compra e venda<span class="ponto" title="Alterações não salvas"></span></button>
   <button data-sec="estrategias" onclick="mostrarSec('estrategias')"><span class="ic" aria-hidden="true">✦</span>Estratégias<span class="ponto" title="Alterações não salvas"></span></button>
  </nav>
 </div>
 <div class="dlg-rodape">
  <div class="msg" id="msgAj"></div>
  <div class="s" id="rodapeInfo"></div>
  <button onclick="descartarAjustes()" id="btnDescartar" disabled>Descartar alterações</button>
  <button class="prim" id="btnAj" onclick="salvarAjustes()" disabled>Salvar regras</button>
 </div>
</div>
</dialog>

<div class="kpis">
 <div class="card"><div class="k">Patrimônio estimado</div><div class="v" id="pat">—</div></div>
 <div class="card"><div class="k">Resultado total</div><div class="v" id="res">—</div></div>
 <div class="card"><div class="k">Resultado hoje</div><div class="v" id="hoje">—</div></div>
 <div class="card"><div class="k">Operações fechadas / acerto</div><div class="v" id="acerto">—</div></div>
</div>
<div class="grid">
 <div class="card"><h2>Carteira</h2><div class="s" style="margin:-6px 0 10px">Clique em um ativo para ver o histórico de velas dele.</div>
  <div class="carteira" id="carteira"></div></div>
 <div class="card" id="velasCard" style="display:none">
  <div class="topo"><h2 id="velasTit">Velas</h2><button onclick="fecharVelas()">Fechar</button></div>
  <div class="s" style="margin:-6px 0 10px">Cada vela mostra 15 minutos de preço. O corpo vai do preço de abertura ao de fechamento
  (verde = subiu, vermelho = caiu) e o traço fino vai da mínima à máxima. As linhas são as médias que o robô usa para decidir.
  Passe o mouse para ver os valores. Use a rodinha do mouse ou os botões para dar zoom e arraste para os lados para navegar.</div>
  <div class="graf-ctrl" id="velasCtrl">
   <button onclick="vZoom(0.5)" title="Aproximar (menos velas)">+ Aproximar</button>
   <button onclick="vZoom(2)" title="Afastar (mais velas)">− Afastar</button>
   <span class="sep"></span>
   <button class="vper" data-ms="21600000" onclick="vPeriodo(6*3600e3)">6 h</button>
   <button class="vper" data-ms="86400000" onclick="vPeriodo(DIA)">24 h</button>
   <button class="vper" data-ms="259200000" onclick="vPeriodo(3*DIA)">3 dias</button>
   <button class="vper" data-ms="0" onclick="vPeriodo(0)">Tudo</button>
  </div>
  <div class="legenda" id="velasLeg"></div>
  <div class="graf-box"><svg id="gvel" role="img" aria-label="Gráfico de velas do ativo escolhido"></svg><div class="tip" id="vtip"></div></div>
  <div class="s" id="velasInfo"></div>
 </div>
 <div class="card"><h2>Última decisão do robô</h2><div class="decisoes" id="decisoes"></div>
  <div class="s" id="proxima"></div></div>
 <div class="card"><h2>Evolução do patrimônio</h2>
  <div class="s" style="margin:-6px 0 10px">Eixo vertical (Y): patrimônio estimado em USDT, ou seja, o dinheiro disponível mais o valor
  dos ativos ao preço do momento. Eixo horizontal (X): data e hora. Passe o mouse sobre o gráfico para ver o valor de cada momento.
  Para dar zoom, use a rodinha do mouse sobre o gráfico ou os botões abaixo. Com zoom, arraste para os lados para navegar
  e clique duas vezes para voltar a ver tudo.</div>
  <div class="graf-ctrl">
   <button onclick="zoomEm(0.5)" title="Aproximar (mostra um período menor)">+ Aproximar</button>
   <button onclick="zoomEm(2)" title="Afastar (mostra um período maior)">− Afastar</button>
   <span class="sep"></span>
   <button class="per" data-ms="3600000" onclick="periodo(3600e3)">1 h</button>
   <button class="per" data-ms="21600000" onclick="periodo(6*3600e3)">6 h</button>
   <button class="per" data-ms="86400000" onclick="periodo(DIA)">24 h</button>
   <button class="per" data-ms="259200000" onclick="periodo(3*DIA)">3 dias</button>
   <button class="per" data-ms="0" onclick="periodo(0)">Tudo</button>
  </div>
  <div class="graf-box"><svg id="graf" role="img" aria-label="Gráfico da evolução do patrimônio"></svg><div class="tip" id="tip"></div></div>
  <div class="s" id="graf-info"></div></div>
 <div class="card" id="compCard" style="display:none"><h2>Comparação de estratégias (ao vivo, no papel)</h2>
  <div class="s" style="margin:-6px 0 10px">Cinco carteiras simuladas, cada uma começando com 1000 USDT no mesmo momento, com os mesmos
  preços, os mesmos pares e as mesmas regras do painel. Cada uma muda <b>um único ponto</b> da estratégia, para ver qual se sai melhor.
  Elas não mexem no robô principal nem enviam ordens. Clique em uma linha da tabela para ver as operações dela.</div>
  <div style="overflow-x:auto"><table id="compTab"></table></div>
  <div class="legenda" id="compLeg" style="margin-top:14px"></div>
  <div class="graf-box"><svg id="gcomp" role="img" aria-label="Gráfico do patrimônio de cada carteira da comparação"></svg><div class="tip" id="ctip"></div></div>
  <div class="s" id="compInfo"></div>
  <div id="compOps"></div>
 </div>
 <div class="card"><h2>Últimas operações</h2><table id="ops"></table></div>
</div></main>
<script>
const f=(n,d=2)=>n==null?'—':Number(n).toLocaleString('pt-BR',{minimumFractionDigits:d,maximumFractionDigits:d});
const cls=n=>n>0?'pos':n<0?'neg':'';
const hora=t=>t?new Date(t).toLocaleString('pt-BR',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
const ms={m:60e3,h:3600e3,d:864e5};
const nomeAcao={COMPRAR:'Comprar',VENDER:'Vender',AGUARDAR:'Aguardar'};
const SUGESTOES=['BTCUSDT','ETHUSDT','SOLUSDT','BNBUSDT','XRPUSDT','NVDABUSDT','TSLABUSDT','CRCLBUSDT','MUBUSDT','SNDKBUSDT'];
let ativos=[], somenteSaida=[], disponiveis=null, ajustes=null, ajSujo=false, bolsa=null, risco=null, estrategias=null, mercado=null;
const ehAcao=p=>!!(disponiveis&&disponiveis.find(d=>d.par===p&&d.acao));

const abreVelas=p=>`data-par="${p}" role="button" tabindex="0" title="Ver o histórico de velas de ${p}" onclick="abrirVelas('${p}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();abrirVelas('${p}')}"`;
// ---------- Janela de configurações ----------
const SECOES=['geral','pares','compra','estrategias'];
const lerPref=(k,p)=>{try{return localStorage.getItem(k)||p;}catch(e){return p;}};
const gravarPref=(k,v)=>{try{localStorage.setItem(k,v);}catch(e){}};
let secAtual=lerPref('cfg_secao','geral');if(!SECOES.includes(secAtual))secAtual='geral';
function abrirCfg(sec){const d=document.getElementById('cfg');if(!d.open)d.showModal();
 mostrarSec(sec||secAtual);if(!disponiveis)carregarDisponiveis();}
function fecharCfg(){document.getElementById('cfg').close();}
// Clicar fora da janela (no fundo escurecido) também fecha
document.getElementById('cfg').addEventListener('click',e=>{if(e.target.id==='cfg')fecharCfg();});
function mostrarSec(sec){secAtual=sec;gravarPref('cfg_secao',sec);
 document.querySelectorAll('.dlg-conteudo>section').forEach(s=>s.hidden=s.dataset.sec!==sec);
 document.querySelectorAll('.dlg-menu button').forEach(b=>{const a=b.dataset.sec===sec;b.classList.toggle('ativo',a);
  if(a)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
 document.querySelector('.dlg-conteudo').scrollTop=0;renderRodape();}
const CAMPO_SECAO={ajCiclo:'geral',ajPct:'geral',ajPerda:'geral',ajTend:'compra',ajMedia:'compra',ajMercado:'compra',
 ajPregao:'compra',ajPos:'compra'};
const secSujas=new Set();
const NOME_SEC={geral:'Geral',compra:'Compra e venda',estrategias:'Estratégias'};
function renderRodape(){
 const el=document.getElementById('rodapeInfo');if(!el)return;
 const regras=secAtual!=='pares',m=document.getElementById('msgAj');
 el.textContent=ajSujo?'Alterações não salvas em: '+[...secSujas].map(s=>NOME_SEC[s]).join(', ')+'.':
  secAtual==='geral'?'Tema, modo e chaves valem na hora; ciclo e risco são salvos com Salvar regras.':
  regras?'As regras valem a partir da próxima vela analisada, sem religar o robô.':
  'Os pares são salvos na hora, ao adicionar ou remover.';
 el.hidden=!!m.textContent;
 document.getElementById('cfgPend').hidden=!ajSujo;
 document.getElementById('btnAj').disabled=document.getElementById('btnDescartar').disabled=!ajSujo;
 document.getElementById('btnAj').hidden=document.getElementById('btnDescartar').hidden=!(regras||ajSujo);
 document.querySelectorAll('.dlg-menu button').forEach(b=>b.classList.toggle('sujo',secSujas.has(b.dataset.sec)));
}
// ---------- Modo de operação e chaves de API ----------
let modoArquivo=null, modoRodando=null, chavesSit=null, modoEscolhido=null;
const NOME_MODO={papel:'Papel',demo:'Demo',producao:'Produção'};
const CONFIRMACAO='__CONFIRMACAO_PRODUCAO__';
const sufixo=m=>m==='producao'?'Producao':'Demo';
function renderModo(){
 if(!modoArquivo)return;
 if(modoEscolhido===null)modoEscolhido=modoArquivo;
 document.querySelectorAll('input[name=modoOp]').forEach(i=>i.checked=i.value===modoEscolhido);
 let t='Rodando agora: <b>'+NOME_MODO[modoRodando]+'</b>.';
 if(modoArquivo!==modoRodando)t+=' <b class="neg">Modo '+NOME_MODO[modoArquivo]+' salvo:</b> feche as janelas do robô e do painel e '+
  'abra de novo o <b>INICIAR_ROBO.bat</b> e o <b>ABRIR_PAINEL.bat</b> para trocar (e a comparação, se estiver ligada).';
 const precisa=modoEscolhido!=='papel'&&chavesSit&&!chavesSit[modoEscolhido].configurada;
 if(modoEscolhido!==modoArquivo&&precisa)t+='<br>Para usar o modo '+NOME_MODO[modoEscolhido]+', cadastre antes as chaves dele, logo abaixo.';
 $id('modoInfo').innerHTML=t;
 const prod=modoEscolhido==='producao'&&modoArquivo!=='producao';
 $id('confProd').hidden=!prod;
 $id('btnModo').disabled=modoEscolhido===modoArquivo||precisa||(prod&&$id('confProdTxt').value.trim().toUpperCase()!==CONFIRMACAO);
 $id('btnModo').classList.toggle('perigo',modoEscolhido==='producao');
 $id('btnModo').textContent=modoEscolhido===modoArquivo?'Trocar de modo':'Trocar para '+NOME_MODO[modoEscolhido];
}
document.querySelectorAll('input[name=modoOp]').forEach(i=>i.addEventListener('change',()=>{
 modoEscolhido=i.value;$id('msgModo').textContent='';renderModo();}));
document.getElementById('confProdTxt').addEventListener('input',renderModo);
async function postar(url,corpo){
 const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Painel':'1'},body:JSON.stringify(corpo)});
 const d=await r.json();if(!r.ok)throw new Error(d.erro||'erro');return d;}
async function trocarModo(){const m=$id('msgModo');
 try{const d=await postar('/api/modo',{modo:modoEscolhido,confirmacao:$id('confProdTxt').value});
  modoArquivo=d.modo_arquivo;$id('confProdTxt').value='';
  m.innerHTML=d.aviso;m.className='msg ok';renderModo();
 }catch(e){m.textContent=e.message;m.className='msg erro';}}
function renderChaves(){if(!chavesSit)return;
 for(const m of ['demo','producao']){const c=chavesSit[m],el=$id('chSt'+sufixo(m));
  el.textContent=c.configurada?'Cadastrada · API Key termina em '+c.final:'Não cadastrada';
  el.className='chave-st '+(c.configurada?'pos':'');}}
async function salvarChaves(m){const s=sufixo(m),msg=$id('chMsg'+s);
 try{const d=await postar('/api/chaves',{modo:m,api_key:$id('chKey'+s).value,secret:$id('chSec'+s).value});
  $id('chKey'+s).value='';$id('chSec'+s).value='';chavesSit=d.chaves;renderChaves();renderModo();
  msg.textContent='Chaves salvas no chaves.env. Use "Testar" para conferir com a Binance.';msg.className='msg ok';
 }catch(e){msg.textContent=e.message;msg.className='msg erro';}}
async function testarChaves(m){const msg=$id('chMsg'+sufixo(m));msg.textContent='Consultando a Binance…';msg.className='msg';
 try{const d=await postar('/api/chaves/testar',{modo:m});msg.textContent=d.mensagem;msg.className='msg '+(d.ok?'ok':'erro');
 }catch(e){msg.textContent=e.message;msg.className='msg erro';}}
// ---------- Tema (claro, escuro ou igual ao sistema) ----------
function aplicarTema(v){const r=document.documentElement;
 if(v==='claro')r.dataset.theme='light';else if(v==='escuro')r.dataset.theme='dark';else delete r.dataset.theme;}
document.querySelectorAll('input[name=tema]').forEach(i=>{i.checked=i.value===lerPref('tema','sistema');
 i.addEventListener('change',()=>{gravarPref('tema',i.value);aplicarTema(i.value);});});

function msg(t,tipo){const m=document.getElementById('msg');m.textContent=t;m.className='msg '+(tipo||'');}

async function carregarDisponiveis(){
 msg('Carregando a lista de pares da Binance…');
 try{const r=await fetch('/api/pares_disponiveis');const d=await r.json();
  if(!r.ok)throw new Error(d.erro||'erro');
  disponiveis=d.pares;
  document.getElementById('lista').innerHTML=disponiveis.map(p=>`<option value="${p.par}">${p.ativo}</option>`).join('');
  msg(disponiveis.length+' pares em USDT disponíveis para análise.');renderCfg();renderAjustes();
 }catch(e){msg('Não consegui carregar a lista de pares agora ('+e.message+'). Tente de novo em instantes.','erro');}}

function normalizar(t){t=t.trim().toUpperCase().replace(/[^A-Z0-9]/g,'');if(!t)return null;
 if(!disponiveis)return t.endsWith('USDT')?t:t+'USDT';
 const conj=new Set(disponiveis.map(p=>p.par));
 if(conj.has(t))return t; if(conj.has(t+'USDT'))return t+'USDT'; return null;}

async function salvar(lista,txt){
 try{const r=await fetch('/api/pares',{method:'POST',headers:{'Content-Type':'application/json','X-Painel':'1'},body:JSON.stringify({pares:lista})});
  const d=await r.json(); if(!r.ok)throw new Error(d.erro||'erro');
  ativos=d.pares; msg(txt,'ok'); renderCfg(); atualizar();
 }catch(e){msg(e.message,'erro');}}

function adicionar(par){
 const campo=document.getElementById('busca');const p=normalizar(par||campo.value);
 if(!p){msg('Par não encontrado na Binance. Confira o nome (ex.: ETH ou ETHUSDT).','erro');return;}
 if(ativos.includes(p)){msg(p+' já está na lista.','erro');return;}
 if(ativos.length>=__MAX_PARES__){msg('Limite de __MAX_PARES__ pares atingido. Remova um antes de adicionar outro.','erro');return;}
 campo.value='';salvar([...ativos,p],p+' adicionado. O robô começa a analisar no próximo ciclo.');}

function remover(p){
 if(ativos.length<=1){msg('Mantenha pelo menos um par na lista.','erro');return;}
 salvar(ativos.filter(x=>x!==p),p+' removido.');}

function renderCfg(){
 document.getElementById('chips').innerHTML=ativos.map(p=>`<span class="chip">${p}${ehAcao(p)?' <span class="mini" title="Ação tokenizada">ação</span>':''}<button title="Remover" aria-label="Remover ${p}" onclick="remover('${p}')">×</button></span>`).join('')+
  somenteSaida.map(p=>`<span class="chip saida" title="Removido, mas com posição aberta">${p} · só venda</span>`).join('');
 const sug=SUGESTOES.filter(p=>!ativos.includes(p)&&(!disponiveis||disponiveis.some(d=>d.par===p)));
 document.getElementById('sugestoes').innerHTML=sug.length?'Sugestões: '+sug.map(p=>`<button class="sug" onclick="adicionar('${p}')">+ ${p}</button>`).join(''):'';}

document.getElementById('busca').addEventListener('keydown',e=>{if(e.key==='Enter')adicionar();});

// ---------- Regras de compra (filtro de tendência e horário da bolsa) ----------
const $id=id=>document.getElementById(id);
const NOME_VELA={'15m':'15 minutos','30m':'30 minutos','1h':'1 hora','4h':'4 horas'};
const MIN_VELA={'15m':15,'30m':30,'1h':60,'4h':240};
function preencherEstrategia(v){
 if(!$id('ajIntervalo').querySelector(`option[value="${v.intervalo_vela}"]`))
  $id('ajIntervalo').insertAdjacentHTML('beforeend',`<option value="${v.intervalo_vela}">${v.intervalo_vela}</option>`);
 $id('ajIntervalo').value=v.intervalo_vela;
 $id('ajRsi').value=v.rsi_maximo_para_comprar;$id('ajConf').value=v.velas_confirmacao;
 $id('ajStop').value=v.stop_loss_percentual;$id('ajTake').value=v.take_profit_percentual;
 $id('ajProt').checked=v.protecao_ganho_percentual>0;
 $id('ajProtG').value=v.protecao_ganho_percentual>0?v.protecao_ganho_percentual:1.5;
 $id('ajProtP').value=v.protecao_ganho_piso_percentual;
}
function valoresEstrategia(){
 return {intervalo_vela:$id('ajIntervalo').value,rsi_maximo_para_comprar:Number($id('ajRsi').value),
  velas_confirmacao:Number($id('ajConf').value),stop_loss_percentual:Number($id('ajStop').value),
  take_profit_percentual:Number($id('ajTake').value),
  protecao_ganho_percentual:$id('ajProt').checked?Number($id('ajProtG').value):0,
  protecao_ganho_piso_percentual:Number($id('ajProtP').value)};
}
function estrategiaIgual(a,b){
 return Object.keys(a).every(k=>{
  if(k==='protecao_ganho_piso_percentual'&&!a.protecao_ganho_percentual&&!b.protecao_ganho_percentual)return true;
  return k==='intervalo_vela'?a[k]===b[k]:Math.abs(Number(a[k])-Number(b[k]))<1e-9;});
}
let estrSel=null; // id da estratégia pronta escolhida ou 'custom'
function estrategiaDe(v){const e=(estrategias||[]).find(x=>estrategiaIgual(x.valores,v));return e?e.id:'custom';}
function renderEstrategia(){
 const v=valoresEstrategia(),sel=$id('ajPreset');
 const lista=estrategias||[];
 if(estrSel===null&&lista.length)estrSel=estrategiaDe(v);
 const achada=lista.find(e=>e.id===estrSel);
 const opcoes=lista.map(e=>`<option value="${e.id}">${e.nome}${e.na_comparacao?' · na comparação':''}</option>`).join('')+
  '<option value="custom">Estratégia customizada (você escolhe os valores)</option>';
 if(sel.dataset.opcoes!==opcoes){sel.innerHTML=opcoes;sel.dataset.opcoes=opcoes;}
 sel.value=achada?achada.id:'custom';
 $id('estrCampos').disabled=!!achada;
 const salva=ajustes&&lista.find(e=>estrategiaIgual(e.valores,Object.fromEntries(Object.keys(v).map(k=>[k,ajustes[k]]))));
 $id('presetInfo').innerHTML=(achada?achada.descricao+(achada.na_comparacao?' Dá para acompanhar como ela está indo no quadro <b>Comparação de estratégias</b>.':'')+
  ' Os valores abaixo são os desta estratégia. Para mudar algum, escolha <b>Estratégia customizada</b>.':
  'Os campos abaixo estão livres: escolha os valores que quiser.')+
  (ajustes?'<br>Em uso no robô agora: <b>'+(salva?salva.nome:'estratégia customizada')+'</b>.':'');
 const iv=v.intervalo_vela,mt=Number($id('ajMedia').value)||200,horas=mt*(MIN_VELA[iv]||15)/60;
 $id('intervaloInfo').innerHTML='Velas maiores dão menos sinais (menos taxas pagas), mas cada operação dura mais. '+
  `Com velas de ${NOME_VELA[iv]||iv}, a média de tendência de ${mt} velas cobre uns ${horas>=48?f(horas/24,0)+' dias':f(horas,0)+' horas'}. `+
  'Ao trocar, o robô baixa o histórico de novo e decide na próxima vela fechada.';
 const s=v.stop_loss_percentual,t=v.take_profit_percentual;
 $id('stopInfo').innerHTML=(s>0&&t>0?`Cada acerto no take-profit ganha ${f(t/s,1)} vez(es) o que cada stop-loss perde. `:'')+
  'Lembre que cada compra e cada venda pagam 0,1% de taxa. Stop muito apertado com velas grandes faz o robô sair à toa no sobe e desce normal.';
 $id('ajProtG').disabled=$id('ajProtP').disabled=!$id('ajProt').checked;
}
function renderAjustes(){
 if(ajustes&&!ajSujo){
  document.getElementById('ajTend').checked=ajustes.filtro_tendencia;
  document.getElementById('ajMedia').value=ajustes.media_tendencia;
  document.getElementById('ajPregao').checked=ajustes.acoes_somente_no_horario_da_bolsa;
  document.getElementById('ajPos').value=ajustes.maximo_posicoes_abertas;
  $id('ajCiclo').value=ajustes.verificar_a_cada_segundos;$id('ajPct').value=ajustes.percentual_do_saldo_por_operacao;
  $id('ajPerda').value=ajustes.perda_maxima_diaria_percentual;
  $id('ajMercado').value=ajustes.filtro_mercado||'desligado';
  preencherEstrategia(ajustes);estrSel=null;
 }
 renderEstrategia();
 document.getElementById('ajMedia').disabled=!document.getElementById('ajTend').checked;
 const np=Number(document.getElementById('ajPos').value),pc=Number($id('ajPct').value);
 document.getElementById('posInfo').innerHTML=(np>=1&&pc>0?
  `Cada compra usa ${f(pc,0)}% do saldo livre, então com ${np} posições ficam aplicados no máximo uns ${f(Math.min(100,100-100*Math.pow(1-pc/100,np)),0)}% do dinheiro. `:'')+
  'Quando o limite é atingido, novos sinais de compra são ignorados até alguma posição ser vendida. '+
  'Mais posições ao mesmo tempo dão mais operações (e mais dados), mas também aumentam a perda quando o mercado inteiro cai junto.';
 const fm=$id('ajMercado').value;
 let mi='Olha o mercado de cripto como um todo, não cada moeda. Em queda geral quase tudo cai junto, então com o filtro ligado '+
  'o robô <b>não abre compras novas</b> enquanto o mercado estiver em queda. Vendas (stop, take e cruzamento) continuam normais. '+
  'Não vale para ações tokenizadas. O robô confere o mercado a cada 15 minutos.';
 if(fm!=='desligado'&&mercado&&mercado.filtro===fm)
  mi+='<br>Agora: '+(mercado.liberado?'<b class="pos">mercado em alta, compras liberadas</b>':'<b class="neg">mercado em queda, compras novas pausadas</b>')+
   ' — '+mercado.detalhe+' (conferido '+hora(mercado.quando)+').';
 else if(fm!=='desligado')mi+='<br>A situação do mercado aparece aqui depois que o robô conferir (até 15 s depois de salvar).';
 $id('mercadoInfo').innerHTML=mi;
 const ve=valoresEstrategia(),pct=x=>f(x,x%1?1:0)+'%';
 $id('vendaInfo').innerHTML=`<li><b>Stop-loss:</b> o preço cai ${pct(ve.stop_loss_percentual)} desde a compra;</li>`+
  (ve.protecao_ganho_percentual>0?`<li><b>Proteção de ganho:</b> depois de subir ${pct(ve.protecao_ganho_percentual)}, o preço volta para +${pct(ve.protecao_ganho_piso_percentual)};</li>`:'')+
  `<li><b>Take-profit:</b> o preço sobe ${pct(ve.take_profit_percentual)} desde a compra;</li>`+
  '<li><b>Sinal de venda:</b> a média rápida cruza para baixo da lenta (a alta perdeu força).</li>';
 renderRodape();
 const el=document.getElementById('bolsaInfo');if(!bolsa){el.textContent='';return;}
 const q=new Date(bolsa.muda_em),hoje=new Date().toDateString()===q.toDateString();
 const quando=(hoje?'hoje':q.toLocaleDateString('pt-BR',{weekday:'short',day:'2-digit',month:'2-digit'}))+' às '+
  q.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
 let t='Bolsa americana agora: '+(bolsa.aberta?'<b class="pos">aberta</b>, fecha '+quando:'<b>fechada</b>, abre '+quando)+' (no horário do seu computador).';
 if(disponiveis){const a=ativos.filter(ehAcao);
  t+=' '+(a.length?'Ações tokenizadas na sua lista: '+a.join(', ')+'.':'Nenhuma ação tokenizada na sua lista agora.');}
 el.innerHTML=t;
}
['ajCiclo','ajPct','ajPerda','ajTend','ajMedia','ajMercado','ajPregao','ajPos','ajIntervalo','ajRsi','ajConf','ajStop','ajTake','ajProt','ajProtG','ajProtP'].forEach(id=>
 ['input','change'].forEach(ev=>document.getElementById(id).addEventListener(ev,()=>{
 ajSujo=true;secSujas.add(CAMPO_SECAO[id]||'estrategias');document.getElementById('msgAj').textContent='';renderAjustes();})));
$id('ajPreset').addEventListener('change',()=>{
 estrSel=$id('ajPreset').value;
 const e=(estrategias||[]).find(x=>x.id===estrSel);
 if(e)preencherEstrategia(e.valores);
 ajSujo=true;secSujas.add('estrategias');$id('msgAj').textContent='';renderAjustes();});
function descartarAjustes(){ajSujo=false;secSujas.clear();estrSel=null;$id('msgAj').textContent='';renderAjustes();}
async function salvarAjustes(){
 const m=document.getElementById('msgAj');
 const novo={filtro_tendencia:document.getElementById('ajTend').checked,
  media_tendencia:Number(document.getElementById('ajMedia').value),
  acoes_somente_no_horario_da_bolsa:document.getElementById('ajPregao').checked,
  maximo_posicoes_abertas:Number(document.getElementById('ajPos').value),filtro_mercado:$id('ajMercado').value,
  verificar_a_cada_segundos:Number($id('ajCiclo').value),percentual_do_saldo_por_operacao:Number($id('ajPct').value),
  perda_maxima_diaria_percentual:Number($id('ajPerda').value),...valoresEstrategia()};
 try{const r=await fetch('/api/ajustes',{method:'POST',headers:{'Content-Type':'application/json','X-Painel':'1'},body:JSON.stringify(novo)});
  const d=await r.json();if(!r.ok)throw new Error(d.erro||'erro');
  ajustes=d.ajustes;ajSujo=false;secSujas.clear();renderAjustes();
  m.textContent='Regras salvas. Valem a partir da próxima vela analisada.';m.className='msg ok';
 }catch(e){m.textContent=e.message;m.className='msg erro';}
 renderRodape();
}

async function atualizar(){
 const d=await (await fetch('/api/dados')).json();
 ativos=d.pares_ativos;somenteSaida=d.pares_somente_saida;renderCfg();
 ajustes=d.ajustes;bolsa=d.bolsa;risco=d.risco||null;estrategias=d.estrategias||[];mercado=d.mercado||null;renderAjustes();
 const tg=document.getElementById('modo');tg.textContent=d.modo==='producao'?'PRODUÇÃO · DINHEIRO REAL':d.modo.toUpperCase();
 tg.classList.toggle('real',d.modo==='producao');
 $id('infoModo').textContent=(d.modos||{})[d.modo]||d.modo;
 modoRodando=d.modo;modoArquivo=d.modo_arquivo||d.modo;chavesSit=d.chaves||null;renderModo();renderChaves();
 $id('infoCiclo').textContent=d.ultimo_ciclo?new Date(d.ultimo_ciclo).toLocaleString('pt-BR'):'ainda não rodou';
 $id('infoVela').textContent=NOME_VELA[d.intervalo_vela]||d.intervalo_vela;
 document.getElementById('sub').textContent='Último ciclo: '+(d.ultimo_ciclo?new Date(d.ultimo_ciclo).toLocaleString('pt-BR'):'ainda não rodou')+(d.pausado?' — compras pausadas pelo limite diário':'')+(d.mercado&&!d.mercado.liberado?' — compras novas pausadas: mercado em queda':'')+' · atualiza sozinho a cada 15 s';
 document.getElementById('pat').textContent=f(d.patrimonio_atual)+' USDT';
 const r=document.getElementById('res');r.textContent=f(d.resultado_total)+' USDT';r.className='v '+cls(d.resultado_total);
 const h=document.getElementById('hoje');h.textContent=f(d.resultado_hoje)+' USDT';h.className='v '+cls(d.resultado_hoje);
 document.getElementById('acerto').textContent=d.fechadas+' / '+(d.fechadas?f(d.acerto,0)+'%':'—');

 let c=`<div class="card"><div class="k">USDT (dinheiro disponível)</div><div class="v">${f(d.saldo_usdt)}</div><div class="s">Pronto para novas compras</div></div>`;
 for(const a of d.carteira){
  const extra=a.somente_saida?'<br><b>Removido da lista:</b> só será vendido':'';
  if(a.quantidade){
   const lucro=a.valor_atual-a.valor_entrada, vr=lucro/a.valor_entrada*100;
   c+=`<div class="card clic" ${abreVelas(a.par)}><div class="k">${a.ativo}</div><div class="v">${f(a.quantidade,6)}</div>
   <div class="s">Vale ${f(a.valor_atual)} USDT · preço ${f(a.preco_atual,2)}<br>
   Comprado a ${f(a.preco_entrada,2)} · resultado até agora <span class="${cls(lucro)}">${vr>=0?'+':''}${f(vr)}% (${lucro>=0?'+':''}${f(lucro)} USDT)</span>${extra}</div><div class="ver">Ver velas ›</div></div>`;
  } else {
   c+=`<div class="card clic" ${abreVelas(a.par)}><div class="k">${a.ativo}</div><div class="v">0</div><div class="s">Sem posição · preço atual ${a.preco_atual==null?'aguardando':f(a.preco_atual,2)}</div><div class="ver">Ver velas ›</div></div>`;
  }
 }
 document.getElementById('carteira').innerHTML=c;
 marcarCarteira();if(velasPar)carregarVelas();

 document.getElementById('decisoes').innerHTML=d.decisoes.map(x=>{
  if(!x.acao)return `<div class="card dec"><div class="par">${x.par}</div><div class="motivo" style="color:var(--mut)">Aguardando o fechamento da próxima vela para analisar.</div></div>`;
  const det=[x.tendencia?'Tendência: '+x.tendencia:null,x.rsi!=null?'RSI '+f(x.rsi,1):null,'preço '+f(x.preco,2),
   x.media_longa!=null?(x.preco>x.media_longa?'acima':'abaixo')+' da média de '+x.periodo_media_longa+' ('+f(x.media_longa,2)+')':null,
   x.acao_tokenizada?'ação tokenizada, bolsa '+(d.bolsa.aberta?'aberta':'fechada'):null].filter(Boolean).join(' · ');
  return `<div class="card dec"><div class="par">${x.par}</div><span class="acao ${x.acao}">${nomeAcao[x.acao]}</span>
  <div class="motivo">${x.motivo}</div><div class="s">${det}<br>Decidido em ${hora(x.quando)}</div></div>`;}).join('');
 const m=/^(\d+)([mhd])$/.exec(d.intervalo_vela);
 if(m){const p=+m[1]*ms[m[2]],prox=Math.ceil(Date.now()/p)*p+15e3;
  document.getElementById('proxima').textContent='Velas de '+d.intervalo_vela+'. Próxima análise por volta de '+new Date(prox).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})+'.';}

 serieTotal=paraSerie(d.patrimonio);
 // Se o zoom estiver no trecho mais recente, acompanha os novos registros
 if(janela&&janela.seguir&&serieTotal.length){const fim=serieTotal[serieTotal.length-1].t,n=janela.ate-janela.de;
  janela={...janela,de:fim-n,ate:fim};}
 if(janela)buscarDetalhe();
 desenharGrafico();

 document.getElementById('ops').innerHTML='<tr><th>Quando</th><th>Par</th><th>Lado</th><th>Preço</th><th>Valor</th><th>Resultado</th><th>Motivo</th></tr>'+
  (d.operacoes.length?d.operacoes.map(x=>`<tr><td>${new Date(x.quando).toLocaleString('pt-BR')}</td><td>${x.par}</td><td>${x.lado}</td><td>${f(x.preco,4)}</td><td>${f(x.valor_usdt)}</td><td class="${cls(x.lucro_usdt)}">${x.lucro_usdt==null?'':f(x.lucro_usdt)}</td><td>${x.motivo}</td></tr>`).join(''):'<tr><td colspan="7">Nenhuma operação ainda</td></tr>');
}
// ---------- Gráfico do patrimônio: eixos, leitura ao passar o mouse e zoom ----------
// serieTotal: visão geral (até ~7 dias). detalhe: pontos mais finos do trecho com zoom, pedidos ao servidor.
// janela: trecho exibido com zoom ({de, ate} em ms), ou null para mostrar tudo.
let serieTotal=[], detalhe=null, janela=null, geo=null, mouseX=null, arraste=null, tDet=null;
const DIA=864e5, ALTURA_GRAF=280, JANELA_MIN=5*60e3;
const paraSerie=l=>l.map(p=>({t:Date.parse(p.quando),v:p.total_usdt})).filter(p=>!isNaN(p.t));
const PASSOS_T=[60e3,5*60e3,15*60e3,30*60e3,3600e3,2*3600e3,3*3600e3,6*3600e3,12*3600e3,DIA,2*DIA,7*DIA];
function passoBonito(r,n){const b=r/n,p=Math.pow(10,Math.floor(Math.log10(b))),q=b/p;return (q<1.5?1:q<3?2:q<7?5:10)*p;}
function rotuloT(t,span){const d=new Date(t);
 const hm=d.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
 return span>20*3600e3?d.toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'})+' '+hm:hm;}

function limites(){return serieTotal.length>1?{min:serieTotal[0].t,max:serieTotal[serieTotal.length-1].t}:null;}

// Pontos a desenhar: os da janela, mais um de cada lado para a linha chegar até as bordas
function pontosVisiveis(){
 if(!janela)return serieTotal;
 const fonte=(detalhe&&detalhe.de<=janela.de&&detalhe.ate>=janela.ate)?detalhe.pts:serieTotal;
 let i=0;while(i<fonte.length&&fonte[i].t<janela.de)i++;
 let j=i;while(j<fonte.length&&fonte[j].t<=janela.ate)j++;
 return fonte.slice(Math.max(0,i-1),Math.min(fonte.length,j+1));
}

function marcarBotoes(){
 document.querySelectorAll('.graf-ctrl .per').forEach(b=>b.classList.toggle('ativo',
  janela?Number(b.dataset.ms)===janela.periodo:b.dataset.ms==='0'));
 document.getElementById('graf').classList.toggle('arrastavel',!!janela);
}

function esconderPonto(){const h=document.getElementById('hov');if(h)h.style.display='none';document.getElementById('tip').style.display='none';}

function desenharGrafico(){
 const g=document.getElementById('graf'),info=document.getElementById('graf-info');
 const W=Math.max(g.clientWidth,320),H=ALTURA_GRAF;
 g.setAttribute('viewBox',`0 0 ${W} ${H}`);
 marcarBotoes();
 if(serieTotal.length<2){geo=null;esconderPonto();
  g.innerHTML=`<text x="${W/2}" y="${H/2}" text-anchor="middle" class="eixo">Aguardando dados</text>`;info.textContent='';return;}
 const vis=pontosVisiveis();
 const t0=janela?janela.de:vis[0].t,t1=janela?janela.ate:vis[vis.length-1].t,span=Math.max(t1-t0,60e3);
 const dentro=vis.filter(p=>p.t>=t0&&p.t<=t1);
 const M={l:80,r:36,t:14,b:52},iw=W-M.l-M.r,ih=H-M.t-M.b;
 const vs=(dentro.length?dentro:vis).map(p=>p.v);let mn=Math.min(...vs),mx=Math.max(...vs);
 if(mx-mn<0.02){mn-=0.5;mx+=0.5;}else{const pd=(mx-mn)*0.08;mn-=pd;mx+=pd;}
 const x=t=>M.l+(t-t0)/span*iw, y=v=>M.t+(1-(v-mn)/(mx-mn))*ih;
 let s=`<defs><clipPath id="recorte"><rect x="${M.l}" y="${M.t-6}" width="${iw}" height="${ih+6}"/></clipPath></defs>`;
 // Eixo Y: linhas de grade com o valor em USDT
 const py=passoBonito(mx-mn,5),dec=py>=1?0:py>=0.1?1:2;
 for(let v=Math.ceil(mn/py)*py;v<=mx+1e-9;v+=py){const yy=y(v).toFixed(1);
  s+=`<line class="grade" x1="${M.l}" x2="${W-M.r}" y1="${yy}" y2="${yy}"/><text class="eixo" x="${M.l-8}" y="${yy}" dy="4" text-anchor="end">${f(v,dec)}</text>`;}
 // Eixo X: horários alinhados ao relógio local
 const alvo=span/Math.max(2,Math.floor(iw/110)),ult=PASSOS_T[PASSOS_T.length-1];
 const pt=PASSOS_T.find(p=>p>=alvo)||ult*Math.ceil(alvo/ult),off=new Date().getTimezoneOffset()*60e3;
 for(let t=Math.ceil((t0-off)/pt)*pt+off;t<=t1;t+=pt){const xx=x(t).toFixed(1);
  s+=`<line class="grade" x1="${xx}" x2="${xx}" y1="${M.t}" y2="${M.t+ih}" stroke-dasharray="2 3"/><text class="eixo" x="${xx}" y="${M.t+ih+17}" text-anchor="middle">${rotuloT(t,span)}</text>`;}
 s+=`<line x1="${M.l}" x2="${W-M.r}" y1="${M.t+ih}" y2="${M.t+ih}" stroke="var(--mut)"/><line x1="${M.l}" x2="${M.l}" y1="${M.t}" y2="${M.t+ih}" stroke="var(--mut)"/>`;
 s+=`<text class="titulo-eixo" transform="translate(14 ${M.t+ih/2}) rotate(-90)" text-anchor="middle">Patrimônio (USDT)</text>`;
 s+=`<text class="titulo-eixo" x="${M.l+iw/2}" y="${H-8}" text-anchor="middle">Data e hora</text>`;
 // Linha: interrompida nos períodos em que o robô ficou desligado
 let segs=[];
 if(vis.length){
  const dts=vis.slice(1).map((p,i)=>p.t-vis[i].t).sort((a,b)=>a-b);
  const lacuna=Math.max(2*60e3,4*(dts[Math.floor(dts.length/2)]||0));
  segs=[[vis[0]]];
  for(let i=1;i<vis.length;i++){if(vis[i].t-vis[i-1].t>lacuna)segs.push([]);segs[segs.length-1].push(vis[i]);}
 }
 const base=(M.t+ih).toFixed(1);
 s+='<g clip-path="url(#recorte)">';
 for(const sg of segs){const pts=sg.map(p=>x(p.t).toFixed(1)+','+y(p.v).toFixed(1));
  if(sg.length>1){s+=`<polygon fill="var(--line)" opacity="0.08" points="${x(sg[0].t).toFixed(1)},${base} ${pts.join(' ')} ${x(sg[sg.length-1].t).toFixed(1)},${base}"/>`;
   s+=`<polyline fill="none" stroke="var(--line)" stroke-width="2" stroke-linejoin="round" points="${pts.join(' ')}"/>`;}
  else s+=`<circle r="2" fill="var(--line)" cx="${pts[0].split(',')[0]}" cy="${pts[0].split(',')[1]}"/>`;}
 s+='</g>';
 if(!dentro.length)s+=`<text x="${M.l+iw/2}" y="${M.t+ih/2}" text-anchor="middle" class="eixo">Sem registros neste período</text>`;
 s+=`<g id="hov" style="display:none"><line id="hovL" stroke="var(--mut)" stroke-dasharray="3 3" y1="${M.t}" y2="${M.t+ih}"/><circle id="hovC" r="4.5" fill="var(--line)" stroke="var(--card)" stroke-width="2"/></g>`;
 g.innerHTML=s; geo={M,iw,t0,span,x,y,W,pts:dentro};
 info.textContent=`Período exibido: ${new Date(t0).toLocaleString('pt-BR')} até ${new Date(t1).toLocaleString('pt-BR')}.`+
  (segs.length>1?' Os trechos sem linha são períodos sem registro (robô desligado ou sem conexão com a Binance).':'')+
  (janela?' Clique duas vezes no gráfico ou em "Tudo" para voltar a ver o período inteiro.':'');
 if(mouseX!=null&&!arraste)mostrarPonto(mouseX);
}

function mostrarPonto(px){
 if(!geo||!geo.pts.length)return esconderPonto();
 const {M,iw,t0,span,x,y,W,pts}=geo,g=document.getElementById('graf'),tip=document.getElementById('tip');
 const t=t0+Math.min(Math.max(px-M.l,0),iw)/iw*span;
 let lo=0,hi=pts.length-1;while(hi-lo>1){const m=(lo+hi)>>1;if(pts[m].t<t)lo=m;else hi=m;}
 const p=(t-pts[lo].t<=pts[hi].t-t)?pts[lo]:pts[hi],cx=x(p.t),cy=y(p.v);
 document.getElementById('hov').style.display='';
 const L=document.getElementById('hovL');L.setAttribute('x1',cx);L.setAttribute('x2',cx);
 const C=document.getElementById('hovC');C.setAttribute('cx',cx);C.setAttribute('cy',cy);
 const dif=p.v-pts[0].v;
 tip.innerHTML=`<b>${f(p.v)} USDT</b><br>${new Date(p.t).toLocaleString('pt-BR')}<br><span class="${cls(dif)}">${dif>=0?'+':''}${f(dif)} USDT</span> desde o início do período exibido`;
 tip.style.display='block';
 const sc=g.clientWidth/W,tw=tip.offsetWidth,th=tip.offsetHeight;
 let left=cx*sc+14;if(left+tw>g.clientWidth)left=cx*sc-tw-14;
 let top=cy*sc-th-12;if(top<0)top=cy*sc+14;
 tip.style.left=Math.max(0,left)+'px';tip.style.top=top+'px';
}

// ---------- Zoom ----------
function definirJanela(de,ate,periodoMs){
 const lim=limites();if(!lim)return;
 const n=Math.max(JANELA_MIN,ate-de);
 if(n>=lim.max-lim.min){janela=null;return aplicarJanela();}
 if(de<lim.min)de=lim.min;
 ate=de+n;if(ate>lim.max){ate=lim.max;de=ate-n;}
 janela={de,ate,periodo:periodoMs,seguir:ate>=lim.max-1000};
 aplicarJanela();
}
// fator < 1 aproxima, > 1 afasta. tc = momento que fica parado (o ponto sob o mouse)
function zoomEm(fator,tc){
 if(!geo)return;const de=geo.t0,ate=geo.t0+geo.span;if(tc==null)tc=(de+ate)/2;
 const n=Math.max(JANELA_MIN,(ate-de)*fator),novoDe=tc-(tc-de)*n/(ate-de);
 definirJanela(novoDe,novoDe+n);
}
function periodo(ms){
 if(!ms){janela=null;return aplicarJanela();}
 const lim=limites();if(lim)definirJanela(lim.max-ms,lim.max,ms);
}
function aplicarJanela(){
 desenharGrafico();clearTimeout(tDet);
 if(janela)tDet=setTimeout(buscarDetalhe,250);
}
// Pede ao servidor os pontos detalhados do trecho (com folga dos lados, para arrastar sem esperar)
async function buscarDetalhe(){
 const j=janela;if(!j)return;
 const folga=(j.ate-j.de)*0.5,de=Math.round(j.de-folga),ate=Math.round(j.ate+folga);
 try{const r=await fetch(`/api/patrimonio?de=${de}&ate=${ate}`);if(!r.ok)return;
  detalhe={de,ate,pts:paraSerie((await r.json()).patrimonio)};desenharGrafico();
 }catch(e){}
}

const elGraf=document.getElementById('graf');
function posicao(e){const r=elGraf.getBoundingClientRect(),px=(e.clientX-r.left)*geo.W/r.width;
 return {px,t:geo.t0+Math.min(Math.max(px-geo.M.l,0),geo.iw)/geo.iw*geo.span};}
elGraf.addEventListener('wheel',e=>{
 if(!geo)return;e.preventDefault();
 const d=e.deltaMode===1?e.deltaY*33:e.deltaY;
 zoomEm(Math.min(2,Math.max(0.5,Math.exp(d*0.0015))),posicao(e).t);
},{passive:false});
elGraf.addEventListener('pointerdown',e=>{
 if(!geo||!janela||e.button!==0)return;
 e.preventDefault();
 arraste={x:e.clientX,de:janela.de,ate:janela.ate};
 elGraf.setPointerCapture(e.pointerId);elGraf.classList.add('arrastando');esconderPonto();
});
elGraf.addEventListener('pointermove',e=>{
 if(!geo)return;
 if(arraste){const r=elGraf.getBoundingClientRect(),dt=-(e.clientX-arraste.x)/r.width*geo.W/geo.iw*(arraste.ate-arraste.de);
  definirJanela(arraste.de+dt,arraste.ate+dt);return;}
 mouseX=posicao(e).px;mostrarPonto(mouseX);
});
function fimArraste(){if(!arraste)return;arraste=null;elGraf.classList.remove('arrastando');}
elGraf.addEventListener('pointerup',fimArraste);elGraf.addEventListener('pointercancel',fimArraste);
elGraf.addEventListener('pointerleave',()=>{if(arraste)return;mouseX=null;esconderPonto();});
elGraf.addEventListener('dblclick',()=>periodo(0));
window.addEventListener('resize',desenharGrafico);

// ---------- Histórico de velas do ativo escolhido na Carteira ----------
// vd: dados vindos de /api/velas. vjan: trecho exibido, em posições de vela ({i0, n, per}).
let velasPar=null, vd=null, vjan=null, vgeo=null, varr=null, vMouseX=null;
const ALT_VEL=340;
const MEDIAS_VEL=[['rapida','Média rápida','--c-rap',false],['lenta','Média lenta','--c-len',false],['longa','Média de tendência','--c-lon',true]];
function fp(v){if(v==null)return '—';const a=Math.abs(v);return f(v,a>=10?2:a>=1?4:6);}
const hm=t=>new Date(t).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});

function marcarCarteira(){document.querySelectorAll('#carteira .clic').forEach(c=>{
 const sel=c.dataset.par===velasPar;c.classList.toggle('sel',sel);c.setAttribute('aria-pressed',sel);
 const v=c.querySelector('.ver');if(v)v.textContent=sel?'Fechar velas ›':'Ver velas ›';});}
function abrirVelas(par){
 if(velasPar===par)return fecharVelas();
 velasPar=par;vd=null;vjan=null;vMouseX=null;vEsconder();
 const card=document.getElementById('velasCard');card.style.display='';
 document.getElementById('velasTit').textContent='Velas de '+par;
 document.getElementById('velasInfo').textContent='Carregando o histórico da Binance…';
 document.getElementById('gvel').innerHTML='';document.getElementById('velasLeg').innerHTML='';
 marcarCarteira();carregarVelas();
 card.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function fecharVelas(){velasPar=null;vd=null;vgeo=null;document.getElementById('velasCard').style.display='none';marcarCarteira();}

async function carregarVelas(){
 const par=velasPar;if(!par)return;
 try{const r=await fetch('/api/velas?par='+encodeURIComponent(par));const d=await r.json();
  if(par!==velasPar)return;
  if(!r.ok)throw new Error(d.erro||'erro');
  const N=d.velas.length;if(!N)throw new Error('a Binance não devolveu velas para este par');
  if(vd&&vjan&&vd.velas.length){
   // O histórico anda uma vela a cada 15 min: mantém o mesmo trecho na tela, ou acompanha o fim
   const nAnt=vd.velas.length,noFim=vjan.i0+vjan.n>=nAnt-0.5;
   vjan.i0-=Math.round((d.velas[0][0]-vd.velas[0][0])/d.intervalo_ms);
   if(noFim)vjan.i0=N-vjan.n;
  }
  vd=d;
  if(!vjan){const n=Math.min(N,Math.round(DIA/d.intervalo_ms));vjan={i0:N-n,n,per:DIA};}
  legendaVelas();desenharVelas();
 }catch(e){if(par===velasPar)document.getElementById('velasInfo').textContent='Não consegui carregar as velas agora ('+e.message+'). Tento de novo na próxima atualização.';}
}

function legendaVelas(){
 let h=MEDIAS_VEL.filter(([k])=>vd.medias[k]).map(([k,nome,cor,tr])=>{const m=vd.medias[k];
  return `<span><i style="border-top:2px ${tr?'dashed':'solid'} var(${cor})"></i>${nome} (${m.periodo} velas)${k==='longa'&&!m.ligado?' — filtro desligado':''}</span>`;}).join('');
 h+='<span><b class="pos">▲</b> compra do robô</span><span><b class="neg">▼</b> venda do robô</span>';
 if(vd.acao)h+='<span><i class="faixa"></i>pregão da bolsa americana</span>';
 if(vd.posicao)h+='<span><i style="border-top:2px dashed var(--acc)"></i>posição aberta: compra, stop-loss e take-profit</span>';
 document.getElementById('velasLeg').innerHTML=h;
}

function vDefinir(i0,n,per){
 if(!vd)return;const N=vd.velas.length;
 n=Math.min(N,Math.max(Math.min(12,N),n));i0=Math.min(N-n,Math.max(0,i0));
 vjan={i0,n,per:per==null?null:per};desenharVelas();
}
function vZoom(fator,ic){if(!vjan)return;if(ic==null)ic=vjan.i0+vjan.n/2;
 const n=vjan.n*fator;vDefinir(ic-(ic-vjan.i0)*n/vjan.n,n);}
function vPeriodo(ms){if(!vd)return;const N=vd.velas.length,n=ms?Math.round(ms/vd.intervalo_ms):N;vDefinir(N-n,n,ms);}
function vEsconder(){const h=document.getElementById('vhov');if(h)h.style.display='none';document.getElementById('vtip').style.display='none';}

function desenharVelas(){
 const g=document.getElementById('gvel'),info=document.getElementById('velasInfo');
 document.querySelectorAll('#velasCtrl .vper').forEach(b=>b.classList.toggle('ativo',!!vjan&&vjan.per===Number(b.dataset.ms)));
 if(!vd||!vjan||!velasPar){vgeo=null;return;}
 const W=Math.max(g.clientWidth,320),H=ALT_VEL;g.setAttribute('viewBox',`0 0 ${W} ${H}`);
 const V=vd.velas,iv=vd.intervalo_ms,t0=V[0][0],{i0,n}=vjan;
 const M={l:80,r:16,t:12,b:46},iw=W-M.l-M.r,ih=H-M.t-M.b,cw=iw/n;
 const a=Math.max(0,Math.floor(i0)),b=Math.min(V.length-1,Math.ceil(i0+n)-1);
 const x=i=>M.l+(i-i0+0.5)*cw, xt=t=>M.l+((t-t0)/iv-i0)*cw;
 let mn=Infinity,mx=-Infinity;
 for(let i=a;i<=b;i++){mn=Math.min(mn,V[i][3]);mx=Math.max(mx,V[i][2]);}
 for(const [k] of MEDIAS_VEL){const m=vd.medias[k];if(!m)continue;
  for(let i=a;i<=b;i++){const v=m.valores[i];if(v!=null){mn=Math.min(mn,v);mx=Math.max(mx,v);}}}
 const pos=vd.posicao;if(pos){mn=Math.min(mn,pos.stop);mx=Math.max(mx,pos.take);}
 const pd=(mx-mn)*0.06||Math.abs(mx)*0.001||1;mn-=pd;mx+=pd;
 const y=v=>M.t+(1-(v-mn)/(mx-mn))*ih;
 let s=`<defs><clipPath id="vrec"><rect x="${M.l}" y="${M.t}" width="${iw}" height="${ih}"/></clipPath></defs>`;
 // Faixas do pregão americano (só para ações tokenizadas)
 if(vd.acao){s+='<g clip-path="url(#vrec)">';let ini=null;
  for(let i=a;i<=b+1;i++){const p=i<=b&&V[i][6];
   if(p&&ini===null)ini=i;
   if(!p&&ini!==null){s+=`<rect x="${(x(ini)-cw/2).toFixed(1)}" y="${M.t}" width="${((i-ini)*cw).toFixed(1)}" height="${ih}" fill="var(--pregao)"/>`;ini=null;}}
  s+='</g>';}
 // Eixo Y: preço
 const py=passoBonito(mx-mn,5),dec=Math.min(6,Math.max(0,-Math.floor(Math.log10(py))));
 for(let v=Math.ceil(mn/py)*py;v<=mx+py*1e-6;v+=py){const yy=y(v).toFixed(1);
  s+=`<line class="grade" x1="${M.l}" x2="${W-M.r}" y1="${yy}" y2="${yy}"/><text class="eixo" x="${M.l-8}" y="${yy}" dy="4" text-anchor="end">${f(v,dec)}</text>`;}
 // Eixo X: horários alinhados ao relógio local
 const tA=t0+i0*iv,span=n*iv;
 const alvo=span/Math.max(2,Math.floor(iw/110)),ult=PASSOS_T[PASSOS_T.length-1];
 const pt=PASSOS_T.find(p=>p>=alvo)||ult*Math.ceil(alvo/ult),off=new Date().getTimezoneOffset()*60e3;
 for(let t=Math.ceil((tA-off)/pt)*pt+off;t<=tA+span;t+=pt){const xx=xt(t).toFixed(1);
  s+=`<line class="grade" x1="${xx}" x2="${xx}" y1="${M.t}" y2="${M.t+ih}" stroke-dasharray="2 3"/><text class="eixo" x="${xx}" y="${M.t+ih+17}" text-anchor="middle">${rotuloT(t,span)}</text>`;}
 s+=`<line x1="${M.l}" x2="${W-M.r}" y1="${M.t+ih}" y2="${M.t+ih}" stroke="var(--mut)"/><line x1="${M.l}" x2="${M.l}" y1="${M.t}" y2="${M.t+ih}" stroke="var(--mut)"/>`;
 s+=`<text class="titulo-eixo" transform="translate(14 ${M.t+ih/2}) rotate(-90)" text-anchor="middle">Preço (USDT)</text>`;
 s+=`<text class="titulo-eixo" x="${M.l+iw/2}" y="${H-6}" text-anchor="middle">Data e hora</text>`;
 s+='<g clip-path="url(#vrec)">';
 // Velas: corpo da abertura ao fechamento, pavio da mínima à máxima
 const bw=Math.max(1,cw*0.7);
 for(let i=a;i<=b;i++){const [t,ab,mxv,mnv,fe,fechada]=V[i],cor=fe>=ab?'var(--pos)':'var(--neg)',xx=x(i).toFixed(1);
  const yt=y(Math.max(ab,fe)),yb=y(Math.min(ab,fe));
  s+=`<line x1="${xx}" x2="${xx}" y1="${y(mxv).toFixed(1)}" y2="${y(mnv).toFixed(1)}" stroke="${cor}"${fechada?'':' opacity="0.5"'}/>`+
   `<rect x="${(x(i)-bw/2).toFixed(1)}" y="${yt.toFixed(1)}" width="${bw.toFixed(1)}" height="${Math.max(1,yb-yt).toFixed(1)}" fill="${cor}"${fechada?'':' opacity="0.5"'}/>`;}
 // Médias móveis
 for(const [k,,cor,tr] of MEDIAS_VEL){const m=vd.medias[k];if(!m)continue;const pts=[];
  for(let i=Math.max(0,a-1);i<=Math.min(V.length-1,b+1);i++){const v=m.valores[i];if(v!=null)pts.push(x(i).toFixed(1)+','+y(v).toFixed(1));}
  if(pts.length>1)s+=`<polyline fill="none" stroke="var(${cor})" stroke-width="1.6" stroke-linejoin="round"${tr?' stroke-dasharray="6 4"':''} points="${pts.join(' ')}"/>`;}
 // Posição aberta: preço de compra, stop-loss e take-profit
 if(pos)for(const [v,txt,cor] of [[pos.preco_entrada,'compra','var(--acc)'],[pos.stop,'stop-loss','var(--neg)'],[pos.take,'take-profit','var(--pos)']]){
  const yy=y(v).toFixed(1);
  s+=`<line x1="${M.l}" x2="${W-M.r}" y1="${yy}" y2="${yy}" stroke="${cor}" stroke-dasharray="6 4"/><text x="${W-M.r-6}" y="${yy}" dy="-5" text-anchor="end" class="eixo" style="fill:${cor}">${txt} ${fp(v)}</text>`;}
 // Compras e vendas do robô
 for(const op of vd.operacoes){const i=Math.floor((op.t-t0)/iv);if(i<a||i>b)continue;const xx=x(i).toFixed(1);
  if(op.lado==='COMPRA')s+=`<path d="M${xx} ${(y(V[i][3])+6).toFixed(1)} l-6 10 h12 z" fill="var(--pos)" stroke="var(--card)"/>`;
  else s+=`<path d="M${xx} ${(y(V[i][2])-6).toFixed(1)} l-6 -10 h12 z" fill="var(--neg)" stroke="var(--card)"/>`;}
 s+='</g>';
 s+=`<g id="vhov" style="display:none"><line id="vhovL" stroke="var(--mut)" stroke-dasharray="3 3" y1="${M.t}" y2="${M.t+ih}"/></g>`;
 g.innerHTML=s;vgeo={M,cw,i0,W,x,a,b};
 g.classList.toggle('arrastavel',n<V.length);
 const dias=V.length*iv/DIA;
 info.textContent=`Mostrando ${b-a+1} velas, de ${new Date(V[a][0]).toLocaleString('pt-BR')} até ${new Date(V[b][0]+iv).toLocaleString('pt-BR')}. `+
  `O histórico tem ${V.length} velas (cerca de ${f(dias,dias<2?1:0)} dias), as mesmas que o robô usa nas contas.`+
  (V[V.length-1][5]?'':' A última vela, mais clara, ainda está em formação.')+
  (n<V.length?' Clique duas vezes no gráfico para voltar às últimas 24 h.':'');
 if(vMouseX!=null&&!varr)vMostrar(vMouseX);
}

function vMostrar(px){
 if(!vgeo||!vd)return vEsconder();
 const {M,cw,i0,W,x,a,b}=vgeo,g=document.getElementById('gvel'),tip=document.getElementById('vtip');
 const i=Math.min(b,Math.max(a,Math.floor(i0+(px-M.l)/cw)));
 const V=vd.velas,iv=vd.intervalo_ms,[t,ab,mxv,mnv,fe,fechada,pregao]=V[i],cx=x(i);
 document.getElementById('vhov').style.display='';
 const L=document.getElementById('vhovL');L.setAttribute('x1',cx);L.setAttribute('x2',cx);
 const vr=(fe/ab-1)*100;
 const md=MEDIAS_VEL.map(([k,nome])=>{const m=vd.medias[k],v=m&&m.valores[i];return v==null?'':`<br>${nome} (${m.periodo}): ${fp(v)}`;}).join('');
 const ops=vd.operacoes.filter(op=>Math.floor((op.t-V[0][0])/iv)===i).map(op=>
  `<br><b class="${op.lado==='COMPRA'?'pos':'neg'}">${op.lado==='COMPRA'?'▲ Compra':'▼ Venda'}</b> a ${fp(op.preco)}`+
  (op.lucro!=null?` · resultado <span class="${cls(op.lucro)}">${op.lucro>=0?'+':''}${f(op.lucro)} USDT</span>`:'')).join('');
 tip.innerHTML=`<b>${new Date(t).toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'})}, ${hm(t)} até ${hm(t+iv)}</b>${fechada?'':' (em formação)'}`+
  `<br>Abertura ${fp(ab)} · Fechamento ${fp(fe)}<br>Máxima ${fp(mxv)} · Mínima ${fp(mnv)}`+
  `<br><span class="${cls(vr)}">${vr>=0?'+':''}${f(vr)}%</span> nesta vela`+(vd.acao?`<br>${pregao?'Durante o pregão':'Fora do pregão'} da bolsa americana`:'')+md+ops;
 tip.style.display='block';
 const sc=g.clientWidth/W,tw=tip.offsetWidth;
 let left=cx*sc+14;if(left+tw>g.clientWidth)left=cx*sc-tw-14;
 tip.style.left=Math.max(0,left)+'px';tip.style.top='8px';
}

const elVel=document.getElementById('gvel');
function vPosicao(e){const r=elVel.getBoundingClientRect();return (e.clientX-r.left)*vgeo.W/r.width;}
elVel.addEventListener('wheel',e=>{
 if(!vgeo)return;e.preventDefault();
 const d=e.deltaMode===1?e.deltaY*33:e.deltaY;
 vZoom(Math.min(2,Math.max(0.5,Math.exp(d*0.0015))),vgeo.i0+(vPosicao(e)-vgeo.M.l)/vgeo.cw);
},{passive:false});
elVel.addEventListener('pointerdown',e=>{
 if(!vgeo||!vjan||e.button!==0||vjan.n>=vd.velas.length)return;
 e.preventDefault();varr={x:e.clientX,i0:vjan.i0};
 elVel.setPointerCapture(e.pointerId);elVel.classList.add('arrastando');vEsconder();
});
elVel.addEventListener('pointermove',e=>{
 if(!vgeo)return;
 if(varr){const r=elVel.getBoundingClientRect(),dx=(e.clientX-varr.x)*vgeo.W/r.width;
  vDefinir(varr.i0-dx/vgeo.cw,vjan.n,null);return;}
 vMouseX=vPosicao(e);vMostrar(vMouseX);
});
function vFimArraste(){if(!varr)return;varr=null;elVel.classList.remove('arrastando');}
elVel.addEventListener('pointerup',vFimArraste);elVel.addEventListener('pointercancel',vFimArraste);
elVel.addEventListener('pointerleave',()=>{if(varr)return;vMouseX=null;vEsconder();});
elVel.addEventListener('dblclick',()=>vPeriodo(DIA));
window.addEventListener('resize',desenharVelas);

// ---------- Comparação de estratégias (carteiras simuladas lado a lado) ----------
let comp=null, compSel=null, cgeo=null, cMouseX=null;
const CORES_COMP=['var(--v1)','var(--v2)','var(--v3)','var(--v4)','var(--v5)'];
async function carregarComparacao(){
 try{const r=await fetch('/api/comparacao');if(!r.ok)return;comp=await r.json();}catch(e){return;}
 const card=document.getElementById('compCard');
 if(!comp.carteiras||!comp.carteiras.length){card.style.display='none';return;}
 card.style.display='';
 comp.carteiras.forEach(c=>{c.cor=CORES_COMP[c.ordem%CORES_COMP.length];
  c.pts=c.serie.map(p=>({t:Date.parse(p[0]),v:p[1]})).filter(p=>!isNaN(p.t));});
 renderComparacao();
}
function selComp(id){compSel=compSel===id?null:id;renderComparacao();}
function renderComparacao(){
 const cs=comp.carteiras;
 const tecla=id=>`onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selComp('${id}')}"`;
 document.getElementById('compTab').innerHTML='<tr><th>Carteira</th><th>Patrimônio</th><th>Resultado</th><th>Vendas</th><th>Acerto</th><th>Taxas pagas</th><th>Abertas</th></tr>'+
  cs.map(c=>`<tr class="lin${compSel===c.id?' sel':''}" tabindex="0" role="button" onclick="selComp('${c.id}')" ${tecla(c.id)}>
   <td><span class="cor" style="background:${c.cor}"></span><b>${c.nome}</b><div class="s" style="margin-top:2px;white-space:normal">${c.descricao}</div></td>
   <td>${f(c.patrimonio)}</td><td class="${cls(c.resultado)}">${c.resultado>=0?'+':''}${f(c.resultado)} (${c.resultado>=0?'+':''}${f(c.resultado_percentual)}%)</td>
   <td>${c.vendas}</td><td>${c.vendas?f(100*c.acertos/c.vendas,0)+'%':'—'}</td><td>${f(c.taxas)}</td><td>${c.posicoes.length}</td></tr>`).join('');
 document.getElementById('compLeg').innerHTML=cs.map(c=>`<span><i style="border-top:2px solid ${c.cor}"></i>${c.nome}</span>`).join('')+
  '<span><i style="border-top:1px dashed var(--mut)"></i>Valor inicial (1000 USDT)</span>';
 const ini=cs.map(c=>c.inicio).filter(Boolean).sort()[0],ult=cs.map(c=>c.ultimo_ciclo).filter(Boolean).sort().pop();
 let info=ini?`Comparação iniciada em ${new Date(ini).toLocaleString('pt-BR')}.`:'';
 if(ult){const atraso=(Date.now()-Date.parse(ult))/60e3;
  info+=atraso>3?` <b class="neg">A comparação parece parada desde ${new Date(ult).toLocaleString('pt-BR')}.</b> Para religar, abra o arquivo COMPARAR_ESTRATEGIAS.bat.`
   :` Última atualização às ${new Date(ult).toLocaleTimeString('pt-BR')}.`;}
 info+=' Com poucas operações, a diferença entre as carteiras ainda pode ser sorte: o ideal é deixar rodar alguns dias.';
 document.getElementById('compInfo').innerHTML=info;
 const sel=cs.find(c=>c.id===compSel),box=document.getElementById('compOps');
 if(!sel){box.innerHTML='';}
 else{
  const pos=sel.posicoes.length?sel.posicoes.map(p=>`${p.par} comprado a ${f(p.preco_entrada,4)}, agora ${f(p.preco_atual,4)} (<span class="${cls(p.variacao)}">${p.variacao>=0?'+':''}${f(p.variacao)}%</span>)`).join(' · '):'nenhuma';
  box.innerHTML=`<h2 style="margin-top:18px"><span class="cor" style="background:${sel.cor}"></span>${sel.nome}</h2>
   <div class="s" style="margin:-6px 0 10px">Posições abertas: ${pos}</div>
   <div style="overflow-x:auto"><table><tr><th>Quando</th><th>Par</th><th>Lado</th><th>Preço</th><th>Resultado</th><th>Motivo</th></tr>`+
   (sel.operacoes.length?sel.operacoes.map(o=>`<tr><td>${new Date(o.quando).toLocaleString('pt-BR')}</td><td>${o.par}</td><td>${o.lado}</td><td>${f(o.preco,4)}</td><td class="${cls(o.lucro)}">${o.lucro==null?'':f(o.lucro)}</td><td>${o.motivo}</td></tr>`).join('')
   :'<tr><td colspan="6">Nenhuma operação ainda</td></tr>')+'</table></div>';
 }
 desenharComp();
}
function desenharComp(){
 if(!comp)return;
 const g=document.getElementById('gcomp'),W=Math.max(g.clientWidth,320),H=300;
 g.setAttribute('viewBox',`0 0 ${W} ${H}`);
 const cs=comp.carteiras.filter(c=>c.pts.length),todos=cs.flatMap(c=>c.pts);
 if(todos.length<2){cgeo=null;g.innerHTML=`<text x="${W/2}" y="${H/2}" text-anchor="middle" class="eixo">Aguardando dados</text>`;return;}
 const t0=Math.min(...cs.map(c=>c.pts[0].t)),t1=Math.max(...cs.map(c=>c.pts[c.pts.length-1].t)),span=Math.max(t1-t0,60e3);
 const M={l:80,r:24,t:14,b:52},iw=W-M.l-M.r,ih=H-M.t-M.b;
 let mn=Math.min(1000,...todos.map(p=>p.v)),mx=Math.max(1000,...todos.map(p=>p.v));
 if(mx-mn<1){mn-=0.5;mx+=0.5;}else{const pd=(mx-mn)*0.08;mn-=pd;mx+=pd;}
 const x=t=>M.l+(t-t0)/span*iw,y=v=>M.t+(1-(v-mn)/(mx-mn))*ih;
 let s='';
 const py=passoBonito(mx-mn,5),dec=py>=1?0:py>=0.1?1:2;
 for(let v=Math.ceil(mn/py)*py;v<=mx+1e-9;v+=py){const yy=y(v).toFixed(1);
  s+=`<line class="grade" x1="${M.l}" x2="${W-M.r}" y1="${yy}" y2="${yy}"/><text class="eixo" x="${M.l-8}" y="${yy}" dy="4" text-anchor="end">${f(v,dec)}</text>`;}
 const alvo=span/Math.max(2,Math.floor(iw/110)),ultP=PASSOS_T[PASSOS_T.length-1];
 const pt=PASSOS_T.find(p=>p>=alvo)||ultP*Math.ceil(alvo/ultP),off=new Date().getTimezoneOffset()*60e3;
 for(let t=Math.ceil((t0-off)/pt)*pt+off;t<=t1;t+=pt){const xx=x(t).toFixed(1);
  s+=`<text class="eixo" x="${xx}" y="${M.t+ih+17}" text-anchor="middle">${rotuloT(t,span)}</text>`;}
 s+=`<line x1="${M.l}" x2="${W-M.r}" y1="${M.t+ih}" y2="${M.t+ih}" stroke="var(--mut)"/>`;
 s+=`<line x1="${M.l}" x2="${W-M.r}" y1="${y(1000).toFixed(1)}" y2="${y(1000).toFixed(1)}" stroke="var(--mut)" stroke-dasharray="4 4"/>`;
 s+=`<text class="titulo-eixo" transform="translate(14 ${M.t+ih/2}) rotate(-90)" text-anchor="middle">Patrimônio (USDT)</text>`;
 s+=`<text class="titulo-eixo" x="${M.l+iw/2}" y="${H-8}" text-anchor="middle">Data e hora</text>`;
 // A carteira escolhida na tabela é desenhada por último, por cima das outras
 for(const c of [...cs].sort((a,b)=>(a.id===compSel)-(b.id===compSel))){const destaque=!compSel||compSel===c.id;
  s+=`<polyline fill="none" stroke="${c.cor}" stroke-width="${compSel===c.id?3:2}" stroke-linejoin="round" opacity="${destaque?1:0.35}" points="${c.pts.map(p=>x(p.t).toFixed(1)+','+y(p.v).toFixed(1)).join(' ')}"/>`;}
 s+=`<g id="chov" style="display:none"><line id="chovL" stroke="var(--mut)" stroke-dasharray="3 3" y1="${M.t}" y2="${M.t+ih}"/>`+
  cs.map((c,i)=>`<circle id="chovC${i}" r="4.5" fill="${c.cor}" stroke="var(--card)" stroke-width="2"/>`).join('')+'</g>';
 g.innerHTML=s;cgeo={M,iw,t0,span,x,y,W,cs};
 if(cMouseX!=null)mostrarComp(cMouseX);
}
function valorEm(pts,t){let lo=0,hi=pts.length-1;if(t<=pts[0].t)return pts[0];if(t>=pts[hi].t)return pts[hi];
 while(hi-lo>1){const m=(lo+hi)>>1;if(pts[m].t<=t)lo=m;else hi=m;}return pts[lo];}
function mostrarComp(px){
 const tip=document.getElementById('ctip');
 if(!cgeo){tip.style.display='none';return;}
 const {M,iw,t0,span,x,y,W,cs}=cgeo,g=document.getElementById('gcomp');
 const t=t0+Math.min(Math.max(px-M.l,0),iw)/iw*span,cx=x(t);
 document.getElementById('chov').style.display='';
 const L=document.getElementById('chovL');L.setAttribute('x1',cx);L.setAttribute('x2',cx);
 const linhas=cs.map((c,i)=>{const p=valorEm(c.pts,t),C=document.getElementById('chovC'+i);
  C.setAttribute('cx',x(p.t));C.setAttribute('cy',y(p.v));return {c,v:p.v};}).sort((a,b)=>b.v-a.v);
 tip.innerHTML=`${new Date(t).toLocaleString('pt-BR')}<br>`+linhas.map(l=>`<div class="ctip-l"><span><span class="cor" style="background:${l.c.cor}"></span>${l.c.nome}</span><b style="font-size:12px" class="${cls(l.v-1000)}">${f(l.v)}</b></div>`).join('');
 tip.style.display='block';
 const sc=g.clientWidth/W,tw=tip.offsetWidth;
 let left=cx*sc+14;if(left+tw>g.clientWidth)left=cx*sc-tw-14;
 tip.style.left=Math.max(0,left)+'px';tip.style.top='8px';
}
(()=>{const g=document.getElementById('gcomp');
 g.addEventListener('pointermove',e=>{const r=g.getBoundingClientRect();cMouseX=(e.clientX-r.left)*(cgeo?cgeo.W/r.width:1);mostrarComp(cMouseX);});
 g.addEventListener('pointerleave',()=>{cMouseX=null;const h=document.getElementById('chov');if(h)h.style.display='none';document.getElementById('ctip').style.display='none';});
 window.addEventListener('resize',desenharComp);})();
carregarComparacao();setInterval(carregarComparacao,15000);
atualizar();setInterval(atualizar,15000);
</script></body></html>"""


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _reduzir(pontos, maximo=800):
    """Reduz a série do gráfico para no máximo ~'maximo' pontos, guardando em cada trecho
    o menor e o maior valor (assim picos e quedas continuam aparecendo)."""
    if len(pontos) <= maximo:
        return pontos
    faixas = maximo // 2
    tam = len(pontos) / faixas
    indices = {0, len(pontos) - 1}
    for i in range(faixas):
        ini, fim = int(i * tam), int((i + 1) * tam)
        if fim <= ini:
            continue
        trecho = range(ini, fim)
        indices.add(min(trecho, key=lambda k: pontos[k]["total_usdt"]))
        indices.add(max(trecho, key=lambda k: pontos[k]["total_usdt"]))
    return [pontos[k] for k in sorted(indices)]


def _mercado(banco, ajustes):
    """Última resposta do filtro de mercado gravada pelo robô (None com o filtro desligado)."""
    bruto = banco.obter("mercado")
    if ajustes.get("filtro_mercado", "desligado") == "desligado" or not bruto:
        return None
    m = json.loads(bruto)
    return m if m.get("filtro") == ajustes["filtro_mercado"] else None


def testar_chaves(modo, cfg, caminho_chaves=None, criar_conexao=None):
    """Confere as chaves do modo com a Binance: se ela aceita e, na conta real, se a chave não pode sacar."""
    api_key, secret = carregar_chaves(caminho_chaves, modo)
    if not api_key or not secret:
        return {"ok": False, "mensagem": "Nenhuma chave cadastrada para esse modo."}
    producao = modo == "producao"
    ex = (criar_conexao or BinanceDemo)(URL_PRODUCAO if producao else cfg["url_api"], api_key, secret)
    try:
        ex.sincronizar_relogio()
        if producao:
            problemas = problemas_da_chave_producao(ex.restricoes_da_chave())
            if problemas:
                return {"ok": False, "mensagem": "A Binance aceitou a chave, mas o robô NÃO vai ligar com ela: "
                                                 + "; ".join(problemas) + "."}
        usdt = ex.saldos().get("USDT", 0.0)
    except ErroBinance as e:
        texto = str(e)
        if any(c in texto for c in ("HTTP 401", "-2015", "-2014", "-1022", "-2008")):
            msg = ("A Binance recusou a chave. Confira se copiou a API Key e a Secret Key completas e se a chave é "
                   "desta conta" + (" (e, se restringiu por IP, se o IP deste computador está liberado)." if producao else "."))
        else:
            msg = f"Não consegui falar com a Binance agora ({texto[:120]}). Tente de novo em instantes."
        return {"ok": False, "mensagem": msg}
    saldo = f"{usdt:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return {"ok": True, "mensagem": ("Chave da conta real funcionando, sem permissão de saque ou transferência."
                                     if producao else "Chave da conta Demo funcionando.")
                                    + f" Saldo livre: {saldo} USDT."}


def dados_painel(banco, modo, pares_padrao, intervalo_vela, cfg, caminho_config=None, caminho_chaves=None):
    ops = banco.operacoes(200)
    ajustes = banco.ajustes(ajustes_padrao(cfg))
    fechadas = [o for o in ops if o["lucro_usdt"] is not None]
    ganhos = [o for o in fechadas if o["lucro_usdt"] > 0]
    # ~7 dias de histórico com um registro a cada 15 s
    hist = banco.historico_patrimonio(40_000)
    posicoes = banco.posicoes()
    ativos = banco.pares(pares_padrao)
    somente_saida = [p for p in posicoes if p not in ativos]

    carteira, decisoes = [], []
    for par in ativos + somente_saida:
        preco = _num(banco.obter(f"preco_{par}"))
        pos = posicoes.get(par)
        item = {"par": par, "ativo": par[:-4] if par.endswith("USDT") else par,
                "preco_atual": preco, "quantidade": 0, "somente_saida": par in somente_saida}
        if pos:
            preco_ref = preco or pos["preco_entrada"]
            item.update(quantidade=pos["quantidade"], preco_entrada=pos["preco_entrada"],
                        valor_entrada=pos["valor_entrada_usdt"], preco_atual=preco_ref,
                        valor_atual=pos["quantidade"] * preco_ref)
        carteira.append(item)
        bruto = banco.obter(f"decisao_{par}")
        decisoes.append({"par": par, **(json.loads(bruto) if bruto else {})})

    return {
        "modo": modo,
        "ultimo_ciclo": banco.obter("ultimo_ciclo"),
        "pausado": banco.obter("pausado_por_perda") == "1",
        "patrimonio_atual": hist[-1]["total_usdt"] if hist else None,
        "saldo_usdt": _num(banco.obter("saldo_usdt", banco.obter("saldo_papel_usdt"))),
        "resultado_total": sum(o["lucro_usdt"] for o in fechadas),
        "resultado_hoje": banco.lucro_do_dia(),
        "fechadas": len(fechadas),
        "acerto": 100 * len(ganhos) / len(fechadas) if fechadas else 0,
        "pares_ativos": ativos,
        "pares_somente_saida": somente_saida,
        "carteira": carteira,
        "decisoes": decisoes,
        "intervalo_vela": ajustes["intervalo_vela"],
        "ajustes": ajustes,
        "estrategias": estrategias_prontas(cfg),
        "risco": {"percentual_do_saldo_por_operacao": cfg["risco"]["percentual_do_saldo_por_operacao"]},
        "bolsa": situacao_bolsa(),
        "mercado": _mercado(banco, ajustes),
        "modos": MODOS,
        "modo_arquivo": modo_no_arquivo(caminho_config),
        "chaves": situacao_chaves(caminho_chaves),
        "patrimonio": _reduzir(hist),
        "operacoes": ops[:50],
    }


def dados_velas(banco, cfg, par, brutas, acao):
    """Velas do par com as mesmas médias que o robô calcula, mais as operações e a posição aberta."""
    agora_ms = int(time.time() * 1000)
    velas = [[v["abertura_ms"], v["abre"], v["max"], v["min"], v["fecha"], v["fechamento_ms"] < agora_ms,
              bool(acao and bolsa_aberta_ms(v["abertura_ms"]) and bolsa_aberta_ms(v["fechamento_ms"]))]
             for v in brutas]
    # Como o robô, as médias usam só velas fechadas: a vela em formação fica sem valor
    fechamentos = [v[4] for v in velas if v[5]]
    e, ajustes = cfg["estrategia"], banco.ajustes(ajustes_padrao(cfg))

    def serie(periodo):
        ema = media_movel_exponencial(fechamentos, periodo)
        valores = [None] * (periodo - 1) + [round(x, 8) for x in ema]
        valores = valores[:len(fechamentos)]
        return valores + [None] * (len(velas) - len(valores))

    medias = {"rapida": {"periodo": e["media_rapida"], "valores": serie(e["media_rapida"])},
              "lenta": {"periodo": e["media_lenta"], "valores": serie(e["media_lenta"])},
              "longa": {"periodo": ajustes["media_tendencia"], "valores": serie(ajustes["media_tendencia"]),
                        "ligado": ajustes["filtro_tendencia"]}}
    ops = [{"t": int(datetime.fromisoformat(o["quando"]).timestamp() * 1000), "lado": o["lado"],
            "preco": o["preco"], "lucro": o["lucro_usdt"]} for o in banco.operacoes_do_par(par)]
    pos = banco.posicoes().get(par)
    posicao = None
    if pos:
        entrada = pos["preco_entrada"]
        posicao = {"preco_entrada": entrada, "stop": entrada * (1 - ajustes["stop_loss_percentual"] / 100),
                   "take": entrada * (1 + ajustes["take_profit_percentual"] / 100)}
    iv = intervalo_em_ms(ajustes["intervalo_vela"]) or (
        velas[1][0] - velas[0][0] if len(velas) > 1 else 900_000)
    return {"par": par, "intervalo": ajustes["intervalo_vela"], "intervalo_ms": iv, "acao": bool(acao),
            "velas": velas, "medias": medias, "operacoes": ops, "posicao": posicao}


class ListaDePares:
    """Lista de pares disponíveis na fonte de preços, guardada por 1 hora (consulta pesada)."""

    def __init__(self, exchange):
        self.ex = exchange
        self._lista, self._quando = None, 0
        self._trava = threading.Lock()

    def obter(self):
        with self._trava:
            if self._lista is None or time.time() - self._quando > 3600:
                self._lista = self.ex.pares_disponiveis("USDT")
                self._quando = time.time()
            return self._lista


def servir(banco, modo, porta, pares_padrao, intervalo_vela, exchange, cfg,
           caminho_config=None, caminho_chaves=None, criar_conexao=None):
    lista_pares = ListaDePares(exchange)
    # Só aceita pedidos endereçados ao próprio painel: bloqueia sites que tentem se passar por ele
    hosts_validos = {f"127.0.0.1:{porta}", f"localhost:{porta}"}

    class Handler(BaseHTTPRequestHandler):
        def _responder(self, codigo, corpo, tipo="application/json"):
            if not isinstance(corpo, bytes):
                corpo = json.dumps(corpo, ensure_ascii=False).encode()
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            if self.headers.get("Host") not in hosts_validos:
                return self._responder(403, {"erro": "requisição recusada"})
            if self.path.startswith("/api/dados"):
                self._responder(200, dados_painel(banco, modo, pares_padrao, intervalo_vela, cfg,
                                                  caminho_config, caminho_chaves))
            elif self.path.startswith("/api/patrimonio"):
                # Detalhe de um trecho do gráfico (usado no zoom). Datas em milissegundos.
                try:
                    q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    de, ate = (datetime.fromtimestamp(int(q[k][0]) / 1000, timezone.utc)
                               .isoformat(timespec="seconds") for k in ("de", "ate"))
                except (KeyError, ValueError, OverflowError, OSError):
                    return self._responder(400, {"erro": "período inválido"})
                self._responder(200, {"patrimonio": _reduzir(banco.patrimonio_entre(de, ate))})
            elif self.path.startswith("/api/comparacao"):
                self._responder(200, {"carteiras": resumo_comparacao(
                    taxa_percentual=cfg["papel"]["taxa_percentual"])})
            elif self.path.startswith("/api/velas"):
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                par = (q.get("par") or [""])[0].strip().upper()
                if not re.fullmatch(r"[A-Z0-9]{2,20}", par):
                    return self._responder(400, {"erro": "par inválido"})
                try:
                    info = {p["par"]: p for p in lista_pares.obter()}.get(par)
                    if info is None:
                        return self._responder(400, {"erro": f"{par} não está disponível na Binance"})
                    intervalo = banco.ajustes(ajustes_padrao(cfg))["intervalo_vela"]
                    brutas = exchange.velas(par, intervalo, limite=VELAS_HISTORICO)
                except Exception as e:
                    return self._responder(503, {"erro": f"Binance indisponível: {str(e)[:150]}"})
                self._responder(200, dados_velas(banco, cfg, par, brutas, info.get("acao")))
            elif self.path.startswith("/api/pares_disponiveis"):
                try:
                    self._responder(200, {"pares": lista_pares.obter()})
                except Exception as e:
                    self._responder(503, {"erro": f"Binance indisponível: {str(e)[:150]}"})
            else:
                self._responder(200, HTML.replace("__MAX_PARES__", str(MAX_PARES))
                                .replace("__CONFIRMACAO_PRODUCAO__", CONFIRMACAO_PRODUCAO).encode(),
                                "text/html; charset=utf-8")

        def do_POST(self):
            if self.path not in ("/api/pares", "/api/ajustes", "/api/modo", "/api/chaves", "/api/chaves/testar"):
                return self._responder(404, {"erro": "não encontrado"})
            # Cabeçalho próprio + endereço do painel: impede que outros sites alterem a configuração
            if self.headers.get("X-Painel") != "1" or self.headers.get("Host") not in hosts_validos:
                return self._responder(403, {"erro": "requisição recusada"})
            try:
                tamanho = int(self.headers.get("Content-Length", "0"))
                pedido = json.loads(self.rfile.read(min(tamanho, 10_000)) or b"{}")
            except ValueError:
                return self._responder(400, {"erro": "pedido inválido"})
            if self.path == "/api/ajustes":
                try:
                    novos = validar_ajustes(pedido, cfg)
                except ValueError as e:
                    return self._responder(400, {"erro": str(e)})
                banco.definir_ajustes(novos)
                return self._responder(200, {"ok": True, "ajustes": novos})
            if self.path == "/api/modo":
                novo = str(pedido.get("modo", ""))
                if novo not in MODOS:
                    return self._responder(400, {"erro": "Modo inválido."})
                if novo in NOMES_CHAVES and not situacao_chaves(caminho_chaves)[novo]["configurada"]:
                    return self._responder(400, {"erro": "Cadastre antes as chaves desse modo, em Chaves de API."})
                if novo == "producao" and str(pedido.get("confirmacao", "")).strip().upper() != CONFIRMACAO_PRODUCAO:
                    return self._responder(400, {"erro": f"Para ligar o modo Produção, digite {CONFIRMACAO_PRODUCAO} "
                                                         "no campo de confirmação."})
                try:
                    definir_modo(novo, caminho_config)
                except ValueError as e:
                    return self._responder(400, {"erro": str(e)})
                nome = MODOS[novo].split(":")[0]
                aviso = (f"Modo {nome} salvo. Ele só passa a valer depois de fechar e abrir de novo o robô e o painel."
                         if novo != modo else f"Modo {nome} salvo: é o modo em que o robô já está rodando.")
                return self._responder(200, {"ok": True, "modo_arquivo": novo, "aviso": aviso})
            if self.path == "/api/chaves":
                try:
                    salvar_chaves(str(pedido.get("modo", "")), pedido.get("api_key", ""), pedido.get("secret", ""),
                                  caminho_chaves)
                except ValueError as e:
                    return self._responder(400, {"erro": str(e)})
                # Nunca devolve as chaves: só se estão cadastradas e o final da API Key
                return self._responder(200, {"ok": True, "chaves": situacao_chaves(caminho_chaves)})
            if self.path == "/api/chaves/testar":
                m = str(pedido.get("modo", ""))
                if m not in NOMES_CHAVES:
                    return self._responder(400, {"erro": "Esse modo não usa chaves."})
                return self._responder(200, testar_chaves(m, cfg, caminho_chaves, criar_conexao))
            try:
                novos = [str(p).strip().upper() for p in pedido.get("pares", [])]
            except (TypeError, AttributeError):
                return self._responder(400, {"erro": "pedido inválido"})
            novos = list(dict.fromkeys(novos))  # remove repetidos mantendo a ordem
            if not novos:
                return self._responder(400, {"erro": "Mantenha pelo menos um par na lista."})
            if len(novos) > MAX_PARES:
                return self._responder(400, {"erro": f"Máximo de {MAX_PARES} pares."})
            try:
                validos = {p["par"] for p in lista_pares.obter()}
            except Exception:
                return self._responder(503, {"erro": "Não consegui confirmar os pares com a Binance agora. "
                                                     "Tente de novo em instantes."})
            invalidos = [p for p in novos if p not in validos]
            if invalidos:
                return self._responder(400, {"erro": f"Par não disponível na Binance: {', '.join(invalidos)}"})
            banco.definir_pares(novos)
            self._responder(200, {"ok": True, "pares": novos})

        def log_message(self, *a):
            pass

    # 127.0.0.1: o painel só abre no seu próprio computador
    srv = ThreadingHTTPServer(("127.0.0.1", porta), Handler)
    print(f"Painel aberto em http://localhost:{porta}  (Ctrl+C para fechar)")
    srv.serve_forever()
