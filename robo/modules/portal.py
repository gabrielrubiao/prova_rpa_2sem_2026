"""Automacao web do Portal de Fornecedores com Selenium (Aulas 08 e 09)."""

from __future__ import annotations

import csv
import logging
import re
import unicodedata
from typing import Any
from urllib.parse import quote, urljoin

from selenium import webdriver
from selenium.common.exceptions import WebDriverException
from selenium.webdriver.chrome.options import Options as ChromeOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options as EdgeOptions
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

from config.settings import Settings
from modules.faturas import parse_valor_fatura
from modules.state import StateManager

CAMPOS_PENDENCIAS = ("numero", "fornecedor", "cnpj", "categoria", "valor", "vencimento")
CAMPOS_APROVACOES = ("numero", "centro_custo", "status", "protocolo")

CENTROS_CUSTO = {
    "tecnologia": "CC-100",
    "limpeza": "CC-200",
    "logistica": "CC-300",
    "escritorio": "CC-400",
    "marketing": "CC-500",
}


def _normalizar_chave(texto: str) -> str:
    sem_acento = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(ch)
    )
    return sem_acento.strip().lower()


def _criar_driver(headless: bool) -> WebDriver:
    """Inicializa ChromeDriver (ou EdgeDriver como fallback) sem scripts manuais."""
    chrome_opts = ChromeOptions()
    if headless:
        chrome_opts.add_argument("--headless=new")
    chrome_opts.add_argument("--no-sandbox")
    chrome_opts.add_argument("--disable-dev-shm-usage")
    chrome_opts.add_argument("--window-size=1366,900")
    try:
        return webdriver.Chrome(options=chrome_opts)
    except WebDriverException:
        edge_opts = EdgeOptions()
        if headless:
            edge_opts.add_argument("--headless=new")
        edge_opts.add_argument("--window-size=1366,900")
        return webdriver.Edge(options=edge_opts)


def _fazer_login(driver: WebDriver, wait: WebDriverWait, settings: Settings) -> None:
    driver.get(settings.PORTAL_URL)
    campo_usuario = wait.until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, "#usuario"))
    )
    campo_senha = wait.until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, "#senha"))
    )
    botao_entrar = wait.until(
        EC.element_to_be_clickable((By.XPATH, "//button[@id='entrar']"))
    )
    campo_usuario.clear()
    campo_usuario.send_keys(settings.PORTAL_USUARIO)
    campo_senha.clear()
    campo_senha.send_keys(settings.PORTAL_SENHA)
    botao_entrar.click()

    wait.until(EC.url_contains("faturas.html"))
    wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#conteudo")))


def _extrair_pendencias(
    driver: WebDriver, wait: WebDriverWait, logger: logging.Logger
) -> list[dict[str, str]]:
    pendencias: list[dict[str, str]] = []
    pagina_atual = 1

    while True:
        wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, "#conteudo")))
        wait.until(
            EC.text_to_be_present_in_element(
                (By.CSS_SELECTOR, "#info-pagina"), f"Pagina {pagina_atual} de "
            )
        )

        info_texto = driver.find_element(By.CSS_SELECTOR, "#info-pagina").text.strip()
        m_pag = re.search(r"Pagina\s+(\d+)\s+de\s+(\d+)", info_texto)
        total_paginas = int(m_pag.group(2)) if m_pag else pagina_atual

        linhas = driver.find_elements(
            By.XPATH, "//table[@id='tabela-faturas']/tbody/tr"
        )
        for tr in linhas:
            numero = tr.find_element(By.CSS_SELECTOR, "td.numero").text.strip()
            fornecedor = tr.find_element(By.CSS_SELECTOR, "td.fornecedor").text.strip()
            cnpj = tr.find_element(By.CSS_SELECTOR, "td.cnpj").text.strip()
            categoria = tr.find_element(By.CSS_SELECTOR, "td.categoria").text.strip()
            valor_txt = tr.find_element(By.CSS_SELECTOR, "td.valor").text.strip()
            vencimento = tr.find_element(By.CSS_SELECTOR, "td.vencimento").text.strip()

            valor_num = parse_valor_fatura(valor_txt)
            pendencias.append(
                {
                    "numero": numero,
                    "fornecedor": fornecedor,
                    "cnpj": cnpj,
                    "categoria": categoria,
                    "valor": f"{valor_num:.2f}" if valor_num is not None else valor_txt,
                    "vencimento": vencimento,
                }
            )

        logger.info(
            "Portal pagina %d/%d extraida (%d faturas acumuladas).",
            pagina_atual,
            total_paginas,
            len(pendencias),
        )
        if pagina_atual >= total_paginas:
            break

        botao_proxima = wait.until(
            EC.element_to_be_clickable((By.XPATH, "//button[@id='proxima']"))
        )
        botao_proxima.click()
        pagina_atual += 1

    return pendencias


def _aprovar_fatura(
    driver: WebDriver,
    wait: WebDriverWait,
    settings: Settings,
    fatura: dict[str, str],
) -> dict[str, str]:
    numero = fatura["numero"]
    categoria = fatura["categoria"]
    centro_custo = CENTROS_CUSTO.get(_normalizar_chave(categoria))
    if not centro_custo:
        raise ValueError(f"Categoria sem centro de custo mapeado: {categoria!r}")

    url_aprovar = urljoin(
        settings.PORTAL_URL, f"aprovar.html?numero={quote(numero)}"
    )
    driver.get(url_aprovar)

    # Aguarda carregamento assincrono das opcoes do Select.
    wait.until(
        EC.presence_of_element_located(
            (By.XPATH, f"//select[@id='centro-custo']/option[@value='{centro_custo}']")
        )
    )
    select_el = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "#centro-custo"))
    )
    Select(select_el).select_by_value(centro_custo)

    # Preenche observacao dentro do iframe.
    wait.until(
        EC.frame_to_be_available_and_switch_to_it(
            (By.CSS_SELECTOR, "#frame-observacao")
        )
    )
    campo_obs = wait.until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, "#observacao"))
    )
    campo_obs.clear()
    campo_obs.send_keys(f"Aprovado pelo robo - RA {settings.SEU_RA}")
    driver.switch_to.default_content()

    botao_aprovar = wait.until(
        EC.element_to_be_clickable((By.XPATH, "//button[@id='aprovar']"))
    )
    botao_aprovar.click()

    alerta = wait.until(EC.alert_is_present())
    alerta.accept()

    link_comprovante = wait.until(
        EC.element_to_be_clickable((By.CSS_SELECTOR, "#link-comprovante"))
    )
    aba_original = driver.current_window_handle
    abas_antes = set(driver.window_handles)
    link_comprovante.click()

    wait.until(EC.number_of_windows_to_be(len(abas_antes) + 1))
    novas_abas = [h for h in driver.window_handles if h not in abas_antes]
    driver.switch_to.window(novas_abas[0])

    try:
        protocolo_el = wait.until(
            EC.visibility_of_element_located((By.CSS_SELECTOR, "#protocolo"))
        )
        protocolo = protocolo_el.text.strip()
    finally:
        driver.close()
        driver.switch_to.window(aba_original)

    return {
        "numero": numero,
        "centro_custo": centro_custo,
        "status": "APROVADA",
        "protocolo": protocolo,
    }


def executar_portal(
    settings: Settings, state: StateManager, logger: logging.Logger
) -> dict[str, Any]:
    """Executa login, extracao paginada e aprovacoes no Portal de Fornecedores."""
    driver: WebDriver | None = None
    pendencias: list[dict[str, str]] = []
    aprovacoes: list[dict[str, str]] = []

    try:
        driver = _criar_driver(headless=settings.SELENIUM_HEADLESS)
        wait = WebDriverWait(driver, settings.TIMEOUT_SEGUNDOS)

        _fazer_login(driver, wait, settings)
        pendencias = _extrair_pendencias(driver, wait, logger)

        settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)
        destino_pend = settings.SAIDA_DIR / "portal_pendencias.csv"
        with open(destino_pend, "w", encoding="utf-8", newline="") as fh:
            escritor = csv.DictWriter(
                fh, fieldnames=list(CAMPOS_PENDENCIAS), delimiter=","
            )
            escritor.writeheader()
            escritor.writerows(pendencias)

        for fatura in pendencias:
            numero = fatura["numero"]
            valor = float(fatura["valor"])

            salvo = state.obter_portal(numero)
            if salvo and salvo.get("status") == "APROVADA":
                registro = {
                    "numero": numero,
                    "centro_custo": str(salvo.get("centro_custo") or ""),
                    "status": "APROVADA",
                    "protocolo": str(salvo.get("protocolo") or ""),
                }
                aprovacoes.append(registro)
                logger.info(
                    "Portal %s ja aprovada no estado (protocolo=%s).",
                    numero,
                    registro["protocolo"],
                )
                continue

            if valor > settings.LIMITE_ALCADA:
                registro = {
                    "numero": numero,
                    "centro_custo": "",
                    "status": "AGUARDANDO_HUMANO",
                    "protocolo": "",
                }
                aprovacoes.append(registro)
                logger.warning(
                    "Portal %s valor %.2f > alcada %.2f -> AGUARDANDO_HUMANO.",
                    numero,
                    valor,
                    settings.LIMITE_ALCADA,
                )
                continue

            try:
                registro = _aprovar_fatura(driver, wait, settings, fatura)
                state.registrar_portal(
                    numero=registro["numero"],
                    centro_custo=registro["centro_custo"],
                    status=registro["status"],
                    protocolo=registro["protocolo"],
                )
                aprovacoes.append(registro)
                logger.info(
                    "Portal %s APROVADA (%s | protocolo=%s).",
                    numero,
                    registro["centro_custo"],
                    registro["protocolo"],
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Erro ao aprovar fatura %s no portal: %s", numero, exc)
                # Garante retorno ao contexto principal antes da proxima fatura.
                try:
                    driver.switch_to.default_content()
                except WebDriverException:
                    pass
    finally:
        if driver is not None:
            driver.quit()
            logger.info("Navegador Selenium encerrado.")

    destino_aprov = settings.SAIDA_DIR / "portal_aprovacoes.csv"
    with open(destino_aprov, "w", encoding="utf-8", newline="") as fh:
        escritor = csv.DictWriter(
            fh, fieldnames=list(CAMPOS_APROVACOES), delimiter=","
        )
        escritor.writeheader()
        escritor.writerows(aprovacoes)

    contagem: dict[str, int] = {}
    for item in aprovacoes:
        st = item["status"]
        contagem[st] = contagem.get(st, 0) + 1

    logger.info(
        "Portal concluido: %d pendencias e %d registros de aprovacao (%s).",
        len(pendencias),
        len(aprovacoes),
        contagem,
    )
    return {
        "pendencias_arquivo": str(settings.SAIDA_DIR / "portal_pendencias.csv"),
        "aprovacoes_arquivo": str(destino_aprov),
        "pendencias": len(pendencias),
        "aprovacoes_por_status": contagem,
    }
