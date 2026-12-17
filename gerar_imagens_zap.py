#!/usr/bin/env python3
"""
Gera as imagens diarias de precos do CEASA/PE para enviar no WhatsApp.

Uso:
    python gerar_imagens_zap.py --csv cotacoes_ceasa_pe.csv
    python gerar_imagens_zap.py --csv cotacoes_ceasa_pe.csv --data 15/12/2026

As fotos dos produtos sao opcionais. Se existir a pasta "fotos" com um
arquivo de nome igual ao da coluna FOTO da lista abaixo (ex.: fotos/tomate.jpg),
a foto entra na linha. Se nao existir, a linha sai so com o texto.
Formatos aceitos: .jpg .jpeg .png .webp
"""

import argparse, re, sys, unicodedata
from datetime import date
from pathlib import Path

import pandas as pd
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ----------------------------------------------------------------------------
# O QUE SAI EM CADA IMAGEM
# Para trocar um produto, mude a linha. A ordem aqui e a ordem na imagem.
# (prefixo do produto no CEASA, tipo, unidade, nome que aparece, nome da foto)
# ----------------------------------------------------------------------------
GRUPOS = [
    ("RAÍZES E TUBÉRCULOS", "raizes", [
        ("BATATINHA",       "LAVADA-COMUM", "SC. 25KG",   "BATATA INGLESA",      "batata-inglesa"),
        ("BATATA DOCE",     "BATATEIRA",    "SC. 50KG",   "BATATA-DOCE ROXA",    "batata-doce"),
        ("BATATA DOCE",     "PAULISTINHA",  "SC.25 KG",   "BATATA-DOCE BRANCA",  "batata-doce-branca"),
        ("AIPIM",           "ROSA",         "CX 25KG",    "MACAXEIRA",           "macaxeira"),
        ("INHAME DA COSTA", "PRIMEIRA",     "15 KG",      "INHAME",              "inhame"),
        ("BETERRABA",       "COMUM",        "SACO 20KG",  "BETERRABA",           "beterraba"),
    ]),
    ("CEBOLA, ALHO E TEMPEROS", "temperos", [
        ("CEBOLA",        "PERA",     "SACO 20 KG",     "CEBOLA",      "cebola"),
        ("CEBOLA",        "ROXA",     "SACO 20 KG",     "CEBOLA ROXA", "cebola-roxa"),
        ("ALHO NACIONAL", "ROXO Nº5", "CX 10KG",        "ALHO",        "alho"),
        ("COENTRO",       "",         "MOLHO 8-10KG",   "COENTRO",     "coentro"),
        ("SALSA",         "",         "MOLHO 0,395 KG", "SALSA",       "salsa"),
        ("CEBOLINHA",     "",         "MOLHO 0,8-1KG",  "CEBOLINHA",   "cebolinha"),
    ]),
    ("LEGUMES", "legumes", [
        ("TOMATE",         "PRIMEIRA", "CX 25-28KG",   "TOMATE",   "tomate"),
        ("PIMENTAO VERDE", "PRIMEIRA", "CX.13A14",     "PIMENTÃO", "pimentao"),
        ("PEPINO",         "CAIPIRA",  "SACO 28-30KG", "PEPINO",   "pepino"),
        ("CHUCHU",         "COMUM",    "SACO 18-20KG", "CHUCHU",   "chuchu"),
        ("ABOBORA",        "LEITE",    "KG",           "JERIMUM",  "abobora"),
        ("REPOLHO",        "HÍBRIDO",  "SACO 25-27KG", "REPOLHO",  "repolho"),
        ("COUVE",          "COMUM",    "KG",           "COUVE",    "couve"),
    ]),
    ("FRUTAS DA REGIÃO", "frutas-regiao", [
        ("BANANA",         "PACOVAN CAT I", "CENTO",      "BANANA",  "banana"),
        ("LARANJA PERA",   "GRANDE",        "CENTO",      "LARANJA", "laranja"),
        ("LIMAO TAITI",    "-",             "CX.25a27",   "LIMÃO",   "limao"),
        ("MAMAO",          "FORMOSA",       "KG",         "MAMÃO",   "mamao"),
        ("MANGA",          "ESPADA",        "CX 23-27KG", "MANGA",   "manga"),
        ("ABACAXI PEROLA", "MÉDIO",         "CENTO",      "ABACAXI", "abacaxi"),
        ("COCO",           "SECO GRANDE",   "CENTO",      "COCO",    "coco"),
    ]),
    ("OUTRAS FRUTAS", "outras-frutas", [
        ("MELANCIA-REDONDA",       "GRANDE",              "KG",           "MELANCIA",    "melancia"),
        ("MELAO",                  "ESPANHOL",            "KG",           "MELÃO",       "melao"),
        ("ABACATE",                "MANTEIGA",            "KG",           "ABACATE",     "abacate"),
        ("MACA GALA",              "120a165 FRUTOS",      "CX 18KG",      "MAÇÃ",        "maca"),
        ("PERA DANJOUR IMPORTADA", "TIPO 120-150 FRUTOS", "CX 18-20KG",   "PERA",        "pera"),
        # Variedade a confirmar na caixa: Isabel preta, Nubia ou Vitoria.
        ("UVA ISABEL",             "PRETA",               "CX 18-20KG",   "UVA ESCURA",  "uva-escura"),
        ("UVA",                    "ITALIA",              "CX.14-18KG",   "UVA ITÁLIA",  "uva-italia"),
    ]),
]

VERDE, ESCURO, CINZA = (20, 83, 45), (21, 19, 15), (90, 85, 74)
FUNDO, CARTAO, LINHA, CAIXA = (244, 243, 239), (255, 255, 255), (221, 217, 208), (250, 249, 246)
CLARO, APAGADO = (201, 228, 211), (150, 145, 135)

LARG, ALT_LINHA, TOPO, RODAPE, FOTO = 1080, 152, 206, 150, 112

DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

BUSCA_FONTE = [
    "/usr/share/fonts/truetype/google-fonts/ofl/firasans",
    "/usr/share/fonts/truetype/google-fonts/ofl/archivoblack",
    "C:/Windows/Fonts", "/usr/share/fonts", "/Library/Fonts",
]


def achar_fonte(*nomes):
    for raiz in BUSCA_FONTE:
        p = Path(raiz)
        if not p.exists():
            continue
        for nome in nomes:
            for achado in p.rglob(nome):
                return str(achado)
    return None


_F_BOLD = achar_fonte("FiraSans-Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
_F_REG = achar_fonte("FiraSans-Regular.ttf", "arial.ttf", "DejaVuSans.ttf")
_F_ALT = achar_fonte("ArchivoBlack-Regular.ttf", "ariblk.ttf") or _F_BOLD
if not (_F_BOLD and _F_REG):
    sys.exit("Nao encontrei fontes no sistema. Instale a Fira Sans ou ajuste BUSCA_FONTE.")

fb = lambda s: ImageFont.truetype(_F_BOLD, s)
fr = lambda s: ImageFont.truetype(_F_REG, s)
fa = lambda s: ImageFont.truetype(_F_ALT, s)


def chave(s):
    s = unicodedata.normalize("NFKD", str(s))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9 ]", " ", s)).strip().upper()


def reais(v):
    inteiro, centavos = f"{v:,.2f}".split(".")
    return "R$ " + inteiro.replace(",", ".") + "," + centavos


def ler_csv(caminho):
    df = pd.read_csv(caminho, dtype=str, keep_default_na=False)
    df.columns = [c.strip().lstrip("\ufeff") for c in df.columns]
    df["data"] = pd.to_datetime(df["data"], errors="coerce")
    for origem, destino in (("prmin", "pmin"), ("prmcom", "pcom"), ("prmax", "pmax")):
        limpo = (df[origem].str.replace(r"[R$\s.]", "", regex=True)
                           .str.replace(",", ".", regex=False))
        df[destino] = pd.to_numeric(limpo, errors="coerce")
    # O CEASA publica a linha mesmo sem negocio no dia: sai R$ 0,00 nos tres campos.
    # Isso e 14% das linhas de hortifruti. Tratamos como "sem cotacao".
    df["vazio"] = df[["pmin", "pcom", "pmax"]].fillna(0).eq(0).all(axis=1)
    return df.dropna(subset=["data"])


def selecionar_dia(df, pedido):
    """Dia pedido; se nao houver cotacao, cai no dia publicado mais recente antes dele."""
    hf = df[np.isin(df["categoria_slug"].astype("object"), ["hortalicas", "frutas"])]
    validas = hf[~hf["vazio"].to_numpy()]
    if validas.empty:
        sys.exit("O CSV nao tem cotacao de hortalicas nem de frutas.")
    dias = sorted({pd.Timestamp(d).date() for d in validas["data"].unique()})
    alvo = pedido or date.today()
    anteriores = [d for d in dias if d <= alvo]
    escolhido = anteriores[-1] if anteriores else dias[0]
    return escolhido, validas[validas["data"].dt.date.to_numpy() == escolhido]


def buscar(tabela, itens):
    achados, faltando = [], []
    for prod, tipo, unid, rotulo, slug in itens:
        m = np.array([chave(p).startswith(chave(prod)) and chave(t) == chave(tipo)
                      and chave(u) == chave(unid)
                      for p, t, u in zip(tabela["produto"], tabela["tipo"], tabela["unidade"])],
                     dtype=bool)
        sel = tabela[m]
        if sel.empty:
            faltando.append(rotulo)
            continue
        # O mesmo produto pode vir de varias procedencias (ex.: cebola ARG, PE-BA-RN,
        # RS-SC). Preferimos a regional, que e a que chega em Carpina.
        regional = sel[[bool(re.search(r"\bPE\b", str(p))) for p in sel["procedencia"]]]
        r = (regional if not regional.empty else sel).iloc[0]
        partes = [x for x in (str(r["tipo"]).strip(), str(r["unidade"]).strip(),
                              str(r["procedencia"]).strip()) if x and x != "-"]
        achados.append((rotulo, partes, r["pmin"], r["pcom"], r["pmax"], slug))
    return achados, faltando


def encurtar(d, partes, fonte, largura):
    """Tira pedacos do detalhe ate caber na largura disponivel."""
    for n in range(len(partes), 0, -1):
        txt = " · ".join(partes[:n])
        if d.textlength(txt, font=fonte) <= largura:
            return txt
    txt = partes[0]
    while txt and d.textlength(txt + "…", font=fonte) > largura:
        txt = txt[:-1]
    return txt + "…" if txt else ""


def carregar_foto(pasta, slug):
    if not pasta:
        return None
    for ext in (".jpg", ".jpeg", ".png", ".webp", ".JPG", ".JPEG", ".PNG"):
        caminho = Path(pasta) / (slug + ext)
        if caminho.exists():
            try:
                im = Image.open(caminho).convert("RGB")
            except Exception as e:
                print(f"  !! nao consegui abrir {caminho.name}: {e}")
                return None
            lado = min(im.size)
            esq, topo = (im.width - lado) // 2, (im.height - lado) // 2
            im = im.crop((esq, topo, esq + lado, topo + lado))
            im = im.resize((FOTO, FOTO), Image.LANCZOS)
            mascara = Image.new("L", (FOTO, FOTO), 0)
            ImageDraw.Draw(mascara).rounded_rectangle([0, 0, FOTO, FOTO], 16, fill=255)
            im.putalpha(mascara)
            return im
    return None


def marcador(d, x, y):
    """Espaco da foto quando o arquivo ainda nao existe."""
    d.rounded_rectangle([x, y, x + FOTO, y + FOTO], 16,
                        fill=(236, 234, 228), outline=LINHA, width=2)
    cx, cy = x + FOTO / 2, y + FOTO / 2
    d.rounded_rectangle([cx - 26, cy - 20, cx + 26, cy + 20], 6,
                        outline=(188, 184, 174), width=3)
    d.ellipse([cx - 16, cy - 12, cx - 4, cy], outline=(188, 184, 174), width=3)
    d.line([cx - 22, cy + 15, cx - 2, cy - 5, cx + 10, cy + 7, cx + 20, cy - 2],
           fill=(188, 184, 174), width=3)


def caixa(d, x, y, w, h, rotulo, valor, forte):
    d.rounded_rectangle([x, y, x + w, y + h], 10,
                        fill=VERDE if forte else CAIXA,
                        outline=VERDE if forte else LINHA, width=2)
    f1 = fb(18) if forte else fr(17)
    d.text((x + (w - d.textlength(rotulo, font=f1)) / 2, y + 9), rotulo, font=f1,
           fill=CLARO if forte else CINZA)
    f2 = fa(29) if forte else fb(24)
    d.text((x + (w - d.textlength(valor, font=f2)) / 2, y + 33), valor, font=f2,
           fill=(255, 255, 255) if forte else ESCURO)


def montar(itens, titulo, dia, pasta_fotos, saida):
    altura = TOPO + ALT_LINHA * len(itens) + RODAPE
    img = Image.new("RGB", (LARG, altura), FUNDO)
    d = ImageDraw.Draw(img)

    d.rectangle([0, 0, LARG, TOPO - 22], fill=VERDE)
    d.text((50, 24), titulo, font=fa(44), fill=(255, 255, 255))
    d.text((50, 90), f"CEASA/PE · {DIAS[dia.weekday()]}, {dia.day} de {MESES[dia.month - 1]}",
           font=fb(32), fill=CLARO)
    d.text((50, 134), "preços de atacado · confira a unidade de cada produto",
           font=fr(25), fill=(160, 200, 175))

    lado, meio, vao = 128, 180, 10
    x0 = LARG - 50 - (lado * 2 + meio + vao * 2)
    util = x0 - 182 - 18          # espaco do texto ate a primeira caixa de preco

    y = TOPO
    for rotulo, partes, pmin, pcom, pmax, slug in itens:
        d.rounded_rectangle([30, y, LARG - 30, y + ALT_LINHA - 14], 16,
                            fill=CARTAO, outline=LINHA, width=2)
        fy = y + (ALT_LINHA - 14 - FOTO) // 2
        foto = carregar_foto(pasta_fotos, slug)
        if foto is None:
            marcador(d, 48, fy)
        else:
            img.paste(foto, (48, fy), foto)

        fnome = fb(37)
        while d.textlength(rotulo, font=fnome) > util and fnome.size > 26:
            fnome = fb(fnome.size - 1)
        d.text((182, y + 30), rotulo, font=fnome, fill=ESCURO)
        fdet = fr(24)
        d.text((182, y + 78), encurtar(d, partes, fdet, util), font=fdet, fill=CINZA)

        cy = y + 32
        caixa(d, x0, cy, lado, 72, "MÍNIMO", reais(pmin), False)
        caixa(d, x0 + lado + vao, cy, meio, 72, "MAIS PRATICADO", reais(pcom), True)
        caixa(d, x0 + lado + meio + vao * 2, cy, lado, 72, "MÁXIMO", reais(pmax), False)
        y += ALT_LINHA

    base = altura - RODAPE + 12
    d.text((50, base), "Fonte: CEASA/PE. O valor de compra sai da negociação",
           font=fr(24), fill=CINZA)
    d.text((50, base + 32), "e varia com quantidade e qualidade.", font=fr(24), fill=CINZA)
    d.text((50, base + 76), "Projeto de extensão universitária — UNINTER",
           font=fr(22), fill=APAGADO)

    img.save(saida)
    return img.size


def pagina_indice(dia, gerados):
    """Pagina para abrir no celular e compartilhar as imagens no WhatsApp.

    No celular, o botao usa o compartilhamento do proprio sistema. Onde ele
    nao existir (navegador de computador), vira um link para baixar.
    """
    data = f"{DIAS[dia.weekday()]}, {dia.day} de {MESES[dia.month - 1]}"
    cartoes = "\n".join(
        f"""  <section class="c">
    <h2>{t}</h2>
    <img src="{a}" alt="Preços de {t.lower()} no CEASA/PE em {data}" loading="lazy">
    <button class="b" data-arq="{a}" data-tit="{t}">Mandar no WhatsApp</button>
    <a class="b alt" href="{a}" download>Baixar a imagem</a>
  </section>"""
        for t, a in gerados)

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Imagens do dia — Preços do CEASA</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:#f4f3ef;color:#15130f}}
header{{background:#14532d;color:#fff;padding:18px 16px}}
h1{{margin:0;font-size:22px}}
header p{{margin:6px 0 0;color:#c9e4d3;font-size:16px}}
a.voltar{{display:block;padding:14px 16px;background:#1f6b3b;color:#fff;
text-decoration:none;font-weight:600;text-align:center}}
main{{padding:14px}}
.c{{background:#fff;border:1px solid #ddd9d0;border-radius:14px;
padding:14px;margin-bottom:16px}}
.c h2{{margin:0 0 10px;font-size:18px}}
.c img{{width:100%;height:auto;border-radius:10px;display:block;
border:1px solid #ddd9d0}}
.b{{display:block;width:100%;margin-top:10px;padding:14px;border-radius:10px;
border:0;background:#14532d;color:#fff;font-size:17px;font-weight:600;
text-align:center;text-decoration:none;cursor:pointer}}
.b.alt{{background:#fff;color:#14532d;border:2px solid #14532d}}
footer{{padding:16px;color:#5a554a;font-size:14px;line-height:1.5}}
</style>
</head>
<body>
<header>
  <h1>Imagens do dia</h1>
  <p>Cotação de {data}</p>
</header>
<a class="voltar" href="../">&larr; Voltar para o painel</a>
<main>
{cartoes}
</main>
<footer>
  Fonte: CEASA/PE. Preços de atacado — o valor de compra sai da negociação.<br>
  Projeto de extensão universitária — UNINTER.
</footer>
<script>
document.querySelectorAll(".b[data-arq]").forEach(function (b) {{
  if (!navigator.canShare) {{ b.style.display = "none"; return; }}
  b.addEventListener("click", async function () {{
    b.disabled = true;
    var original = b.textContent;
    b.textContent = "Preparando…";
    try {{
      var r = await fetch(b.dataset.arq);
      var blob = await r.blob();
      var f = new File([blob], b.dataset.arq, {{ type: "image/png" }});
      if (navigator.canShare({{ files: [f] }})) {{
        await navigator.share({{ files: [f], title: b.dataset.tit }});
      }} else {{
        b.style.display = "none";
      }}
    }} catch (e) {{
      if (e && e.name !== "AbortError") {{
        b.textContent = "Não deu — use Baixar a imagem";
        return;
      }}
    }} finally {{
      b.disabled = false;
      if (b.textContent === "Preparando…") b.textContent = original;
    }}
  }});
}});
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="arquivo cotacoes_ceasa_pe.csv")
    ap.add_argument("--data", help="dia desejado, DD/MM/AAAA (padrao: hoje)")
    ap.add_argument("--fotos", default="fotos", help="pasta com as fotos dos produtos")
    ap.add_argument("--saida", default=".", help="pasta onde salvar as imagens")
    ap.add_argument("--index", action="store_true",
                    help="tambem gera um index.html para abrir no celular")
    args = ap.parse_args()

    pedido = None
    if args.data:
        d, m, a = args.data.split("/")
        pedido = date(int(a), int(m), int(d))

    df = ler_csv(args.csv)
    dia, tabela = selecionar_dia(df, pedido)
    print(f"Cotação de {DIAS[dia.weekday()]}, {dia.strftime('%d/%m/%Y')}")
    if pedido and dia != pedido:
        print(f"  (o dia pedido, {pedido.strftime('%d/%m')}, não tem cotação publicada)")

    pasta = Path(args.fotos)
    if not pasta.exists():
        print(f"  pasta de fotos '{pasta}' não existe — saindo só com texto")
        pasta = None

    Path(args.saida).mkdir(parents=True, exist_ok=True)
    gerados = []
    for titulo, apelido, itens in GRUPOS:
        achados, faltando = buscar(tabela, itens)
        if not achados:
            print(f"  !! {titulo}: nenhum produto encontrado nesse dia"); continue
        arq = Path(args.saida) / f"ceasa_{dia.strftime('%Y-%m-%d')}_{apelido}.png"
        tam = montar(achados, titulo, dia, pasta, arq)
        gerados.append((titulo, arq.name))
        print(f"  {arq.name}  {tam[0]}x{tam[1]}")
        if faltando:
            print(f"    sem cotação hoje: {', '.join(faltando)}")

    if args.index and gerados:
        pagina = Path(args.saida) / "index.html"
        pagina.write_text(pagina_indice(dia, gerados), encoding="utf-8")
        print(f"  {pagina.name}  ({len(gerados)} imagens)")


if __name__ == "__main__":
    main()
