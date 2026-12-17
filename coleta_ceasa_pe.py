#!/usr/bin/env python3
"""
Coletor de cotacoes da CEASA/PE
================================

Percorre um intervalo de datas e coleta a cotacao diaria publicada em
https://www.ceasape.org.br/cotacao/<categoria>?data=DD/MM/AAAA

Projeto: Atividade Extensionista I - UNINTER
Fonte:   CEASA/PE (Centrais de Abastecimento de Pernambuco)

Principios de projeto
---------------------
1. Cache do HTML bruto em disco. O parsing e refeito a partir do cache,
   sem nova requisicao. Se a regra de parsing mudar, nao se recoleta nada.
2. Retomavel. Interrompeu? Rode de novo: pula o que ja tem.
3. Sem categoria hardcoded. As categorias sao descobertas na propria pagina.
4. Educado com o servidor. Delay configuravel entre requisicoes.

Dependencias
------------
    pip install requests pandas lxml beautifulsoup4

Uso
---
    python coleta_ceasa_pe.py --inicio 01/01/2026 --fim 27/07/2026
    python coleta_ceasa_pe.py --listar-categorias
    python coleta_ceasa_pe.py --inicio 01/01/2026 --fim 27/07/2026 --so-parsear
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta
from io import StringIO
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.ceasape.org.br"
COTACAO_URL = f"{BASE_URL}/cotacao"

DIR_RAIZ = Path(__file__).resolve().parent
DIR_CACHE = DIR_RAIZ / "cache_html"
DIR_DADOS = DIR_RAIZ / "dados"

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

log = logging.getLogger("ceasa")


# --------------------------------------------------------------------------
# Utilitarios
# --------------------------------------------------------------------------

def sem_acento(texto: str) -> str:
    """Remove acentos e normaliza para minusculas sem espacos nas pontas."""
    nfkd = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in nfkd if not unicodedata.combining(c)).strip().lower()


def para_float(valor) -> float | None:
    """Converte preco em formato brasileiro ('1.234,56') para float."""
    if valor is None:
        return None
    txt = str(valor).strip()
    if not txt or txt in {"-", "--", "nan"}:
        return None
    txt = re.sub(r"[^\d,.\-]", "", txt)
    if not txt:
        return None
    # 1.234,56 -> 1234.56   |   40,00 -> 40.00
    if "," in txt:
        txt = txt.replace(".", "").replace(",", ".")
    try:
        return float(txt)
    except ValueError:
        return None


def dias_no_intervalo(inicio: date, fim: date, incluir_domingo: bool = False):
    """Gera datas do intervalo. Domingo fora por padrao (CEASA nao cota)."""
    atual = inicio
    while atual <= fim:
        if incluir_domingo or atual.weekday() != 6:
            yield atual
        atual += timedelta(days=1)


def parse_data_br(texto: str) -> date:
    return datetime.strptime(texto, "%d/%m/%Y").date()


# --------------------------------------------------------------------------
# Descoberta de categorias
# --------------------------------------------------------------------------

def descobrir_categorias(sessao: requests.Session) -> dict[str, str]:
    """
    Le a pagina de cotacao e extrai os slugs das categorias a partir dos links.
    Retorna {slug: rotulo}. Nada de lista fixa no codigo.
    """
    log.info("Descobrindo categorias em %s", COTACAO_URL)
    resposta = sessao.get(COTACAO_URL, timeout=30)
    resposta.raise_for_status()
    resposta.encoding = resposta.apparent_encoding or "utf-8"

    sopa = BeautifulSoup(resposta.text, "lxml")
    categorias: dict[str, str] = {}

    for link in sopa.find_all("a", href=True):
        href = link["href"]
        if "/cotacao/" not in href:
            continue
        slug = href.rstrip("/").split("/cotacao/")[-1].split("?")[0].strip()
        if not slug or "/" in slug:
            continue
        texto = " ".join(link.get_text(strip=True).split())
        genericos = {"saiba mais", "ver mais", "acessar", "clique aqui", "leia mais", ""}
        rotulo = slug.replace("-", " ").capitalize() if sem_acento(texto) in genericos else texto
        categorias.setdefault(slug, rotulo)

    if not categorias:
        log.error(
            "Nenhuma categoria encontrada. O site pode ter mudado de estrutura. "
            "Salvei o HTML em %s para inspecao.",
            DIR_CACHE / "_debug_indice.html",
        )
        DIR_CACHE.mkdir(parents=True, exist_ok=True)
        (DIR_CACHE / "_debug_indice.html").write_text(resposta.text, encoding="utf-8")

    return categorias


# --------------------------------------------------------------------------
# Coleta (rede -> cache)
# --------------------------------------------------------------------------

def caminho_cache(dia: date, slug: str) -> Path:
    return DIR_CACHE / dia.isoformat() / f"{slug}.html"


def baixar(
    sessao: requests.Session,
    dia: date,
    slug: str,
    delay: float,
    recoletar: bool,
    tentativas: int = 3,
) -> str | None:
    """Baixa o HTML de (dia, categoria) e grava no cache. Retorna o HTML."""
    destino = caminho_cache(dia, slug)

    if destino.exists() and not recoletar:
        return destino.read_text(encoding="utf-8")

    url = f"{COTACAO_URL}/{slug}"
    parametros = {"data": dia.strftime("%d/%m/%Y")}

    for tentativa in range(1, tentativas + 1):
        try:
            resposta = sessao.get(url, params=parametros, timeout=30)
            resposta.raise_for_status()
            resposta.encoding = resposta.apparent_encoding or "utf-8"
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(resposta.text, encoding="utf-8")
            time.sleep(delay)
            return resposta.text
        except requests.RequestException as erro:
            espera = delay * (2 ** tentativa)
            log.warning(
                "Falha %s/%s em %s %s: %s. Nova tentativa em %.1fs",
                tentativa, tentativas, dia, slug, erro, espera,
            )
            time.sleep(espera)

    log.error("Desisti de %s %s apos %s tentativas", dia, slug, tentativas)
    return None


# --------------------------------------------------------------------------
# Parsing (cache -> DataFrame)
# --------------------------------------------------------------------------

MAPA_COLUNAS = {
    "produto": "produto",
    "und": "unidade",
    "unidade": "unidade",
    "embalagem": "unidade",
    "proced": "procedencia",
    "procedencia": "procedencia",
    "origem": "procedencia",
    "tipo": "tipo",
    "classificacao": "tipo",
    "min": "preco_min",
    "minimo": "preco_min",
    "med": "preco_medio",
    "medio": "preco_medio",
    "media": "preco_medio",
    "max": "preco_max",
    "maximo": "preco_max",
    "sit": "situacao",
    "situacao": "situacao",
    "situacao de mercado": "situacao",
}


def normalizar_coluna(bruta: str) -> str:
    chave = sem_acento(bruta).replace(".", "").replace(":", "").strip()
    if chave in MAPA_COLUNAS:
        return MAPA_COLUNAS[chave]
    for prefixo, destino in MAPA_COLUNAS.items():
        if chave.startswith(prefixo):
            return destino
    return re.sub(r"\W+", "_", chave).strip("_") or "coluna_sem_nome"


def extrair_tabela(html: str, dia: date, slug: str, rotulo: str) -> pd.DataFrame:
    """Extrai a tabela de cotacao do HTML. DataFrame vazio se nao houver."""
    try:
        tabelas = pd.read_html(StringIO(html), decimal=",", thousands=".", flavor="lxml")
    except ValueError:
        return pd.DataFrame()

    if not tabelas:
        return pd.DataFrame()

    # A tabela relevante e a que tem mais linhas.
    tabela = max(tabelas, key=len).copy()
    tabela.columns = [normalizar_coluna(c) for c in tabela.columns]

    if "produto" not in tabela.columns:
        log.debug("Sem coluna 'produto' em %s %s. Colunas: %s",
                  dia, slug, list(tabela.columns))
        return pd.DataFrame()

    for coluna in ("preco_min", "preco_medio", "preco_max"):
        if coluna in tabela.columns:
            tabela[coluna] = tabela[coluna].map(para_float)

    for coluna in ("produto", "unidade", "procedencia", "tipo", "situacao"):
        if coluna in tabela.columns:
            tabela[coluna] = (
                tabela[coluna].astype(str)
                .str.replace(r"\s+", " ", regex=True)
                .str.strip()
            )

    tabela = tabela[tabela["produto"].notna()]
    tabela = tabela[~tabela["produto"].str.lower().isin(["nan", "", "produto"])]

    if tabela.empty:
        return tabela

    tabela.insert(0, "categoria", rotulo)
    tabela.insert(0, "categoria_slug", slug)
    tabela.insert(0, "data", dia.isoformat())
    return tabela


# --------------------------------------------------------------------------
# Orquestracao
# --------------------------------------------------------------------------

def executar(args: argparse.Namespace) -> int:
    DIR_CACHE.mkdir(parents=True, exist_ok=True)
    DIR_DADOS.mkdir(parents=True, exist_ok=True)

    sessao = requests.Session()
    sessao.headers.update({"User-Agent": USER_AGENT})

    categorias = descobrir_categorias(sessao)
    if not categorias:
        return 1

    if args.categorias:
        pedidas = {c.strip() for c in args.categorias.split(",")}
        categorias = {s: r for s, r in categorias.items() if s in pedidas}
        if not categorias:
            log.error("Nenhuma das categorias pedidas existe. Use --listar-categorias.")
            return 1

    log.info("Categorias: %s", ", ".join(f"{s} ({r})" for s, r in categorias.items()))

    if args.listar_categorias:
        return 0

    inicio = parse_data_br(args.inicio)
    fim = parse_data_br(args.fim)
    if inicio > fim:
        log.error("Data inicial posterior a final.")
        return 1

    dias = list(dias_no_intervalo(inicio, fim, args.incluir_domingo))
    total = len(dias) * len(categorias)
    log.info("%s dias x %s categorias = %s requisicoes", len(dias), len(categorias), total)

    partes: list[pd.DataFrame] = []
    feitas = 0
    dias_vazios = 0

    for dia in dias:
        linhas_do_dia = 0
        for slug, rotulo in categorias.items():
            feitas += 1

            if args.so_parsear:
                destino = caminho_cache(dia, slug)
                html = destino.read_text(encoding="utf-8") if destino.exists() else None
            else:
                html = baixar(sessao, dia, slug, args.delay, args.recoletar)

            if not html:
                continue

            tabela = extrair_tabela(html, dia, slug, rotulo)
            if not tabela.empty:
                partes.append(tabela)
                linhas_do_dia += len(tabela)

            if feitas % 50 == 0:
                log.info("Progresso: %s/%s (%.1f%%)", feitas, total, 100 * feitas / total)

        if linhas_do_dia == 0:
            dias_vazios += 1
            log.debug("Dia sem cotacao: %s", dia)
        else:
            log.debug("%s -> %s linhas", dia, linhas_do_dia)

    if not partes:
        log.error(
            "Nada foi extraido. Provavel mudanca na estrutura da tabela. "
            "Inspecione um arquivo em %s e me mande o trecho da tabela.", DIR_CACHE
        )
        return 1

    consolidado = pd.concat(partes, ignore_index=True)
    consolidado = consolidado.sort_values(["data", "categoria", "produto"])

    saida = DIR_DADOS / "cotacoes_ceasa_pe.csv"
    consolidado.to_csv(saida, index=False, encoding="utf-8-sig")

    log.info("=" * 62)
    log.info("Linhas coletadas ....... %s", len(consolidado))
    log.info("Dias com cotacao ....... %s", consolidado["data"].nunique())
    log.info("Dias sem cotacao ....... %s", dias_vazios)
    log.info("Produtos distintos ..... %s", consolidado["produto"].nunique())
    log.info("Periodo ................ %s a %s",
             consolidado["data"].min(), consolidado["data"].max())
    log.info("Arquivo ................ %s", saida)
    log.info("=" * 62)

    resumo = (
        consolidado.groupby("categoria")
        .agg(linhas=("produto", "size"), produtos=("produto", "nunique"))
        .sort_values("linhas", ascending=False)
    )
    print("\nPor categoria:\n")
    print(resumo.to_string())

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Coleta cotacoes historicas da CEASA/PE.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--inicio", default="01/01/2026", help="DD/MM/AAAA")
    parser.add_argument("--fim", default=date.today().strftime("%d/%m/%Y"), help="DD/MM/AAAA")
    parser.add_argument("--delay", type=float, default=1.2, help="Segundos entre requisicoes")
    parser.add_argument("--categorias", help="Slugs separados por virgula")
    parser.add_argument("--listar-categorias", action="store_true",
                        help="Mostra as categorias encontradas e sai")
    parser.add_argument("--recoletar", action="store_true",
                        help="Ignora o cache e baixa tudo de novo")
    parser.add_argument("--so-parsear", action="store_true",
                        help="Nao acessa a rede; reprocessa o cache")
    parser.add_argument("--incluir-domingo", action="store_true")
    parser.add_argument("--verboso", action="store_true")

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verboso else logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )

    try:
        return executar(args)
    except KeyboardInterrupt:
        log.warning("Interrompido. O cache foi preservado: rode de novo para retomar.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
