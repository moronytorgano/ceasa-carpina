#!/usr/bin/env python3
"""
Gerador do Painel de Precos - Feira de Carpina
===============================================

Le o CSV produzido por coleta_ceasa_pe.py e gera:

  site/index.html   painel web (abre em qualquer celular)
  site/dados.json   a cotacao em formato de dados
  whatsapp/cotacao_AAAA-MM-DD.png   imagem para enviar no grupo

Projeto: Atividade Extensionista II - UNINTER
Autor:   Morony Torgano Andrade Ciriaco - RU 4573243
Fonte:   CEASA/PE (reproducao autorizada mediante citacao da fonte)

Uso:
    python gerar_painel.py
    python gerar_painel.py --data 15/12/2026
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

DIR = Path(__file__).resolve().parent
CSV = DIR / "dados" / "cotacoes_ceasa_pe.csv"
# "docs" e a pasta que o GitHub Pages publica direto do ramo principal.
DIR_SITE = DIR / "docs"
DIR_ZAP = DIR / "whatsapp"

# Produtos que aparecem em destaque, na ordem.
# Edite esta lista conforme o que os feirantes pedirem.
DESTAQUES = [
    "TOMATE", "BATATINHA", "CEBOLA", "AIPIM MACAXEIRA", "INHAME DA COSTA",
    "BATATA DOCE", "BANANA", "COENTRO", "PIMENTAO VERDE", "CENOURA VERMELHA",
    "CHUCHU", "ABOBORA JERIMUM", "MELANCIA REDONDA", "LARANJA PERA",
    "MANGA", "ALFACE", "COUVE", "REPOLHO",
]

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]
MESES = ["", "janeiro", "fevereiro", "março", "abril", "maio", "junho",
         "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def chave(texto: str) -> str:
    limpo = re.sub(r"[^A-Za-z0-9 ]", " ", sem_acento(texto))
    return re.sub(r"\s+", " ", limpo).strip().upper()


def para_float(valor) -> float | None:
    if pd.isna(valor):
        return None
    txt = re.sub(r"[^\d,.\-]", "", str(valor))
    if not txt:
        return None
    if "," in txt:
        txt = txt.replace(".", "").replace(",", ".")
    try:
        return float(txt)
    except ValueError:
        return None


def reais(valor: float) -> str:
    inteiro, centavos = f"{valor:,.2f}".split(".")
    return "R$ " + inteiro.replace(",", ".") + "," + centavos


def por_extenso(d: date) -> str:
    return f"{DIAS[d.weekday()]}, {d.day} de {MESES[d.month]} de {d.year}"


# --------------------------------------------------------------------------
# Leitura
# --------------------------------------------------------------------------

def carregar() -> pd.DataFrame:
    if not CSV.exists():
        raise SystemExit(
            f"Arquivo nao encontrado: {CSV}\n"
            "Rode coleta_ceasa_pe.py antes de gerar o painel."
        )
    df = pd.read_csv(CSV, encoding="utf-8-sig")
    df.columns = [c.strip() for c in df.columns]
    df = df.rename(columns={"prmin": "pmin", "prmcom": "pcom", "prmax": "pmax"})
    for col in ("pmin", "pcom", "pmax"):
        df[col] = df[col].map(para_float)
    df["data"] = pd.to_datetime(df["data"])
    for col in ("produto", "tipo", "unidade", "procedencia", "situacao"):
        df[col] = df[col].astype("object").fillna("").astype(str).str.strip()
        df[col] = df[col].replace({"nan": "", "NAN": ""})
    # linha sem cotacao = os tres precos zerados ou ausentes
    df["vazio"] = df[["pmin", "pcom", "pmax"]].fillna(0).eq(0).all(axis=1).to_numpy()
    return df


def selecionar_dia(df: pd.DataFrame, pedido: date | None):
    """Devolve (data_da_cotacao, tabela). Se o dia pedido nao tem cotacao,
    cai para o dia publicado mais recente antes dele."""
    hortifruti = df[df.categoria_slug.astype("object").isin(["hortalicas", "frutas"]).to_numpy()]
    validas = hortifruti[~hortifruti.vazio.to_numpy()]
    dias = sorted({pd.Timestamp(d).date() for d in validas.data.unique()})
    if not dias:
        raise SystemExit("Nenhum dia com cotacao valida no CSV.")
    alvo = pedido or date.today()
    anteriores = [d for d in dias if d <= alvo]
    escolhido = anteriores[-1] if anteriores else dias[0]
    tabela = validas[validas.data.dt.date.to_numpy() == escolhido]
    return escolhido, tabela


# --------------------------------------------------------------------------
# Montagem dos itens
# --------------------------------------------------------------------------

def montar_itens(tabela: pd.DataFrame) -> list[dict]:
    itens = []
    for _, linha in tabela.iterrows():
        produto = linha.produto.strip()
        if not produto:
            continue
        itens.append({
            "produto": produto,
            "tipo": linha.tipo.strip(),
            "unidade": linha.unidade.strip(),
            "procedencia": linha.procedencia.strip(),
            "min": linha.pmin,
            "comum": linha.pcom,
            "max": linha.pmax,
            "situacao": linha.situacao.strip() or "—",
            "busca": chave(f"{produto} {linha.tipo} {linha.unidade}"),
        })

    ordem = {nome: i for i, nome in enumerate(DESTAQUES)}

    def posicao(item):
        k = chave(item["produto"])
        for nome, i in ordem.items():
            if k.startswith(nome):
                return (0, i, item["produto"], item["tipo"])
        return (1, 0, item["produto"], item["tipo"])

    itens.sort(key=posicao)
    return itens


def defasagem(data_cotacao: date, hoje: date) -> str | None:
    """Aviso quando a cotacao exibida nao e a de hoje."""
    if data_cotacao == hoje:
        return None
    dias = (hoje - data_cotacao).days
    if dias == 1:
        quando = "ontem"
    else:
        quando = f"há {dias} dias"
    return (f"Esta é a cotação de {DIAS[data_cotacao.weekday()]}, "
            f"{data_cotacao.strftime('%d/%m')} ({quando}). "
            "O CEASA não publica aos sábados e domingos.")


# --------------------------------------------------------------------------
# Painel HTML
# --------------------------------------------------------------------------

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
     background:#f4f3ef;color:#15130f;line-height:1.5;
     -webkit-text-size-adjust:100%}
header{background:#14532d;color:#fff;padding:18px 16px}
h1{font-size:23px;font-weight:700;letter-spacing:-.2px}
.data{font-size:17px;margin-top:6px;font-weight:600}
.aviso{background:#fff3cd;color:#5c4408;border-left:7px solid #b8860b;
       padding:14px 16px;font-size:17px;font-weight:600}
.busca-area{padding:14px 16px;background:#fff;border-bottom:2px solid #ddd9d0;
            position:sticky;top:0;z-index:5}
input[type=search]{width:100%;font-size:19px;padding:14px 16px;
     border:2px solid #8a8577;border-radius:10px;background:#fff;color:#15130f;
     min-height:52px}
input[type=search]:focus{outline:4px solid #14532d;outline-offset:1px}
.contagem{font-size:15px;color:#4a463d;margin-top:8px}
main{padding:12px 16px 32px}
.item{background:#fff;border:2px solid #ddd9d0;border-radius:12px;
      padding:14px 16px;margin-bottom:12px}
.nome{font-size:20px;font-weight:700}
.detalhe{font-size:16px;color:#3d3930;margin-top:3px}
.precos{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}
.preco{border-radius:9px;padding:9px 10px;text-align:center;
       border:2px solid #ddd9d0;background:#faf9f6}
.preco .rot{font-size:13px;color:#4a463d;text-transform:uppercase;
            letter-spacing:.4px;font-weight:600}
.preco .val{font-size:19px;font-weight:700;margin-top:2px;white-space:nowrap}
.preco.destaque{grid-column:1/-1;background:#14532d;border-color:#14532d;
                padding:11px 10px}
.preco.destaque .rot{color:#c9e4d3;font-size:14px}
.preco.destaque .val{color:#fff;font-size:27px}
.sit{display:inline-block;margin-top:11px;font-size:15px;font-weight:700;
     padding:5px 12px;border-radius:999px;border:2px solid}
.sit-estavel{background:#eef2ee;color:#2b4031;border-color:#2b4031}
.sit-firme{background:#fdeee8;color:#8a3410;border-color:#8a3410}
.sit-fraco{background:#e9eff7;color:#17395f;border-color:#17395f}
.sit-outro{background:#f1efe8;color:#3d3930;border-color:#3d3930}
.vazio{text-align:center;padding:44px 16px;font-size:18px;color:#4a463d}
footer{padding:20px 16px 36px;font-size:15px;color:#3d3930;
       border-top:2px solid #ddd9d0;background:#fff}
footer p{margin-bottom:9px}
@media(min-width:720px){
  .lista{display:grid;grid-template-columns:1fr 1fr;gap:12px}
  .item{margin-bottom:0}
}
"""

JS = """
var campo=document.getElementById('busca');
var itens=Array.prototype.slice.call(document.querySelectorAll('.item'));
var contagem=document.getElementById('contagem');
var vazio=document.getElementById('vazio');
var total=itens.length;
function semAcento(s){
  return s.normalize('NFD').replace(/[\\u0300-\\u036f]/g,'').toUpperCase();
}
function filtrar(){
  var termo=semAcento(campo.value.trim());
  var vis=0;
  for(var i=0;i<itens.length;i++){
    var ok = termo==='' || itens[i].dataset.busca.indexOf(termo)>=0;
    itens[i].style.display = ok ? '' : 'none';
    if(ok) vis++;
  }
  contagem.textContent = termo==='' ?
    (total+' produtos cotados') : (vis+' de '+total+' produtos');
  vazio.style.display = vis===0 ? 'block' : 'none';
}
campo.addEventListener('input',filtrar);
filtrar();
"""


def classe_situacao(situacao: str) -> str:
    s = chave(situacao)
    if s.startswith("ESTAVEL"):
        return "sit-estavel"
    if s.startswith("FIRME"):
        return "sit-firme"
    if s.startswith("FRACO"):
        return "sit-fraco"
    return "sit-outro"


def escapar(texto: str) -> str:
    return (str(texto).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def gerar_html(data_cotacao: date, itens: list[dict], aviso: str | None,
               gerado_em: datetime) -> str:
    blocos = []
    for it in itens:
        detalhe = " · ".join(p for p in (it["tipo"], it["unidade"]) if p)
        proc = f' · {escapar(it["procedencia"])}' if it["procedencia"] else ""
        precos = []
        for rotulo, valor, destaque in (
            ("Mais praticado", it["comum"], True),
            ("Mínimo", it["min"], False),
            ("Máximo", it["max"], False),
        ):
            if valor is None:
                continue
            cls = "preco destaque" if destaque else "preco"
            precos.append(
                f'<div class="{cls}"><div class="rot">{rotulo}</div>'
                f'<div class="val">{reais(valor)}</div></div>'
            )
        blocos.append(
            f'<article class="item" data-busca="{escapar(it["busca"])}">'
            f'<h2 class="nome">{escapar(it["produto"])}</h2>'
            f'<p class="detalhe">{escapar(detalhe)}{proc}</p>'
            f'<div class="precos">{"".join(precos)}</div>'
            f'<span class="sit {classe_situacao(it["situacao"])}">'
            f'{escapar(it["situacao"])}</span>'
            f"</article>"
        )

    bloco_aviso = f'<p class="aviso">{escapar(aviso)}</p>' if aviso else ""

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Preços do CEASA — Feira de Carpina</title>
<meta name="description" content="Preço de atacado do CEASA/PE do dia, para feirantes e quitandeiros de Carpina.">
<style>{CSS}</style>
</head>
<body>
<header>
  <h1>Preços do CEASA/PE</h1>
  <p class="data">Cotação de {por_extenso(data_cotacao)}</p>
</header>
<a href="imagens/" style="display:block;background:#1f6b3b;color:#fff;text-decoration:none;padding:15px 16px;font-size:17px;font-weight:600;text-align:center;border-bottom:1px solid rgba(255,255,255,.2)">Imagens de hoje para mandar no grupo &rarr;</a>
{bloco_aviso}
<div class="busca-area">
  <label for="busca" style="display:block;font-size:16px;font-weight:600;margin-bottom:7px">
    Procurar produto
  </label>
  <input type="search" id="busca" placeholder="tomate, inhame, banana…"
         autocomplete="off" enterkeyhint="search">
  <p class="contagem" id="contagem" aria-live="polite"></p>
</div>
<main>
  <div class="lista">
{chr(10).join(blocos)}
  </div>
  <p class="vazio" id="vazio" style="display:none">
    Nenhum produto com esse nome na cotação de hoje.
  </p>
</main>
<footer>
  <p><strong>Fonte:</strong> Centrais de Abastecimento de Pernambuco (CEASA/PE),
     cotação diária. Reprodução sem fins lucrativos autorizada mediante citação da fonte.</p>
  <p>Os preços são de <strong>atacado</strong>, por embalagem fechada. O valor
     efetivo de compra é definido na negociação e varia com a quantidade e a
     qualidade do lote.</p>
  <p>O CEASA publica hortaliças e frutas de segunda a sexta-feira. Não há
     publicação aos sábados, domingos e feriados.</p>
  <p>Página atualizada em {gerado_em.strftime('%d/%m/%Y às %H:%M')}.
     Projeto de extensão universitária — UNINTER.</p>
</footer>
<script>{JS}</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Gera o painel de precos.")
    parser.add_argument("--data", help="DD/MM/AAAA (padrao: hoje)")
    parser.add_argument("--saida", help="pasta de saida (padrao: docs)")
    args = parser.parse_args()

    global DIR_SITE
    if args.saida:
        DIR_SITE = Path(args.saida)

    pedido = None
    if args.data:
        pedido = datetime.strptime(args.data, "%d/%m/%Y").date()

    df = carregar()
    data_cotacao, tabela = selecionar_dia(df, pedido)
    itens = montar_itens(tabela)
    hoje = pedido or date.today()
    aviso = defasagem(data_cotacao, hoje)
    agora = datetime.now()

    DIR_SITE.mkdir(parents=True, exist_ok=True)
    (DIR_SITE / "index.html").write_text(
        gerar_html(data_cotacao, itens, aviso, agora), encoding="utf-8")

    (DIR_SITE / "dados.json").write_text(json.dumps({
        "data_cotacao": data_cotacao.isoformat(),
        "gerado_em": agora.isoformat(timespec="seconds"),
        "fonte": "CEASA/PE",
        "total_itens": len(itens),
        "itens": itens,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"Cotação de {data_cotacao} — {len(itens)} itens")
    if aviso:
        print("Aviso:", aviso)
    print("Gerado:", DIR_SITE / "index.html")
    print("Gerado:", DIR_SITE / "dados.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
