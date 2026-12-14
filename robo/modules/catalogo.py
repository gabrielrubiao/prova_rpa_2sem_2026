"""Coleta do catalogo de precos respeitando robots.txt (Aula 10)."""

from __future__ import annotations

import csv
import logging
import re
import time
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from config.settings import Settings
from modules.faturas import parse_valor_fatura

CAMPOS_CATALOGO = ("sku", "nome", "fornecedor", "preco", "em_promocao")


def _carregar_robots(
    base_url: str, user_agent: str, timeout: float
) -> RobotFileParser:
    parsed = urlparse(base_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    resp = requests.get(
        robots_url,
        headers={"User-Agent": user_agent},
        timeout=timeout,
    )
    resp.raise_for_status()
    rp.parse(resp.text.splitlines())
    return rp


def _extrair_produtos_pagina(html: str) -> tuple[list[dict[str, str]], str | None]:
    soup = BeautifulSoup(html, "html.parser")
    produtos: list[dict[str, str]] = []

    for card in soup.select("article.produto-card"):
        sku_el = card.select_one(".sku")
        sku = (
            sku_el.get_text(strip=True)
            if sku_el
            else str(card.get("data-sku") or "").strip()
        )
        nome_el = card.select_one(".produto-nome")
        nome = " ".join(nome_el.get_text().split()) if nome_el else ""
        forn_el = card.select_one(".fornecedor")
        fornecedor = " ".join(forn_el.get_text().split()) if forn_el else ""

        promo_el = card.select_one(".preco--promocional")
        reg_el = card.select_one(".preco--regular")
        if promo_el is not None:
            em_promocao = "sim"
            preco_txt = promo_el.get_text(strip=True)
        elif reg_el is not None:
            em_promocao = "nao"
            preco_txt = reg_el.get_text(strip=True)
        else:
            em_promocao = "nao"
            preco_txt = ""

        preco_limpo = re.sub(r"(?i)r\$", "", preco_txt).strip()
        preco_num = parse_valor_fatura(preco_limpo)
        if preco_num is None:
            continue

        produtos.append(
            {
                "sku": sku,
                "nome": nome,
                "fornecedor": fornecedor,
                "preco": f"{preco_num:.2f}",
                "em_promocao": em_promocao,
            }
        )

    prox_el = soup.select_one("nav.paginacao a.proxima")
    proxima_href = str(prox_el["href"]) if prox_el and prox_el.get("href") else None
    return produtos, proxima_href


def executar_catalogo(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Raspa todas as paginas do catalogo respeitando robots.txt e Crawl-delay."""
    headers = {"User-Agent": settings.user_agent}
    rp = _carregar_robots(settings.CATALOGO_URL, settings.user_agent, settings.TIMEOUT_SEGUNDOS)

    delay = rp.crawl_delay(settings.user_agent)
    atraso = float(delay) if delay is not None else 0.0
    logger.info(
        "robots.txt carregado para %s (Crawl-delay=%s).",
        settings.user_agent,
        delay,
    )

    url_atual: str | None = settings.CATALOGO_URL
    visitadas: set[str] = set()
    produtos: list[dict[str, str]] = []

    while url_atual and url_atual not in visitadas:
        if not rp.can_fetch(settings.user_agent, url_atual):
            logger.warning("Acesso bloqueado pelo robots.txt: %s", url_atual)
            break

        if visitadas and atraso > 0:
            time.sleep(atraso)

        visitadas.add(url_atual)
        resp = requests.get(
            url_atual,
            headers=headers,
            timeout=settings.TIMEOUT_SEGUNDOS,
        )
        if resp.status_code != 200:
            raise RuntimeError(
                f"Status inesperado ao acessar catalogo {url_atual}: {resp.status_code}"
            )

        itens_pagina, proxima_href = _extrair_produtos_pagina(resp.text)
        produtos.extend(itens_pagina)
        logger.info(
            "Catalogo pagina %s: %d produtos extraidos.",
            url_atual,
            len(itens_pagina),
        )

        if proxima_href:
            candidata = urljoin(url_atual, proxima_href)
            url_atual = candidata if rp.can_fetch(settings.user_agent, candidata) else None
        else:
            url_atual = None

    produtos.sort(key=lambda p: p["sku"])
    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)
    destino = settings.SAIDA_DIR / "catalogo.csv"
    with open(destino, "w", encoding="utf-8", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(CAMPOS_CATALOGO), delimiter=",")
        escritor.writeheader()
        escritor.writerows(produtos)

    logger.info("Catalogo salvo em %s (%d produtos).", destino, len(produtos))
    return {"arquivo": str(destino), "total": len(produtos)}
