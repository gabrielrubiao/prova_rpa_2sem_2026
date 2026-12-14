"""Automacao desktop do ERP legado (Tkinter) via PyAutoGUI (Aulas 06 e 07)."""

from __future__ import annotations

import csv
import logging
import time
from pathlib import Path
from typing import Any

import pyautogui
import pygetwindow as gw
import pyperclip

from config.settings import Settings
from modules.state import StateManager

TITULO_JANELA_ERP = "ERP Legado - Contas a Pagar"
TITULO_JANELA_ERRO = "ERP Legado - Erro"


def _carregar_aprovados(lote_resultado_csv: Path) -> list[dict[str, str]]:
    if not lote_resultado_csv.exists():
        raise FileNotFoundError(
            f"Arquivo {lote_resultado_csv} nao encontrado. Execute 'lote' antes de 'desktop'."
        )
    aprovados: list[dict[str, str]] = []
    with open(lote_resultado_csv, "r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("status") or "").strip() == "APROVADO":
                aprovados.append(dict(row))
    return aprovados


def _formatar_valor_erp(valor_str: str) -> str:
    valor = float(valor_str.replace(",", "."))
    return f"{valor:.2f}".replace(".", ",")


def _ativar_janela_erp() -> gw.Win32Window:
    janelas = gw.getWindowsWithTitle(TITULO_JANELA_ERP)
    if not janelas:
        raise RuntimeError(
            f"Janela '{TITULO_JANELA_ERP}' nao encontrada. Abra 'python sistema/erp_desktop.py' antes."
        )
    janela = janelas[0]
    if janela.isMinimized:
        janela.restore()
    janela.activate()
    time.sleep(0.3)
    # Clica no primeiro campo (ID do pagamento) para garantir foco.
    pyautogui.click(janela.left + int(janela.width * 0.55), janela.top + 100)
    return janela


def _digitar_campo(texto: str) -> None:
    pyperclip.copy(texto)
    pyautogui.hotkey("ctrl", "a")
    pyautogui.press("backspace")
    pyautogui.hotkey("ctrl", "v")


def executar_desktop(
    settings: Settings, state: StateManager, logger: logging.Logger
) -> dict[str, Any]:
    """Lanca pagamentos APROVADO no ERP desktop via PyAutoGUI com evidencias."""
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = settings.PYAUTOGUI_PAUSE

    aprovados = _carregar_aprovados(settings.SAIDA_DIR / "lote_resultado.csv")
    janela = _ativar_janela_erp()

    evidencias_dir = settings.SAIDA_DIR / "evidencias"
    evidencias_dir.mkdir(parents=True, exist_ok=True)
    img_antes = evidencias_dir / "antes_primeiro_lancamento.png"
    img_depois = evidencias_dir / "apos_ultimo_lancamento.png"

    pyautogui.screenshot(str(img_antes))
    logger.info("Evidencia inicial salva em %s.", img_antes)

    lancados = 0
    pulados = 0
    for item in aprovados:
        id_pagamento = item["id_pagamento"].strip()
        if state.desktop_ja_lancado(id_pagamento):
            pulados += 1
            logger.info("Desktop | %s ja registrado no estado; pulando.", id_pagamento)
            continue

        cnpj = item["cnpj"].strip()
        valor_erp = _formatar_valor_erp(item["valor"].strip())
        vencimento = item["vencimento"].strip()

        _ativar_janela_erp()
        _digitar_campo(id_pagamento)
        pyautogui.press("tab")
        _digitar_campo(cnpj)
        pyautogui.press("tab")
        _digitar_campo(valor_erp)
        pyautogui.press("tab")
        _digitar_campo(vencimento)
        pyautogui.press("enter")

        time.sleep(0.25)
        erros = gw.getWindowsWithTitle(TITULO_JANELA_ERRO)
        if erros:
            pyautogui.press("enter")
            logger.error(
                "Desktop | ERP rejeitou o lancamento %s (janela de erro exibida).",
                id_pagamento,
            )
            continue

        state.registrar_desktop(id_pagamento)
        lancados += 1
        logger.info(
            "Desktop | %s lancado (valor=%s, vencimento=%s).",
            id_pagamento,
            valor_erp,
            vencimento,
        )

    time.sleep(0.3)
    janela.activate()
    pyautogui.screenshot(str(img_depois))
    logger.info(
        "Evidencia final salva em %s. Registros lancados=%d (pulados=%d).",
        img_depois,
        lancados,
        pulados,
    )
    print(f"Total de registros lancados no ERP desktop: {lancados}")
    return {
        "lancados": lancados,
        "pulados": pulados,
        "evidencia_antes": str(img_antes),
        "evidencia_depois": str(img_depois),
    }
