"""Montagem e envio de e-mail resumo com anexo via smtplib (Aula 12)."""

from __future__ import annotations

import csv
import logging
import smtplib
from collections import Counter
from email.message import EmailMessage
from pathlib import Path
from typing import Any

import openpyxl

from config.settings import Settings
from modules.logger import mascarar_email


def _contar_csv_por_coluna(caminho: Path, coluna: str) -> Counter[str]:
    contagem: Counter[str] = Counter()
    if not caminho.exists():
        return contagem
    with open(caminho, "r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            valor = (row.get(coluna) or "").strip()
            if valor:
                contagem[valor] += 1
    return contagem


def _contar_linhas_csv(caminho: Path) -> int:
    if not caminho.exists():
        return 0
    with open(caminho, "r", encoding="utf-8", newline="") as fh:
        return sum(1 for _ in csv.DictReader(fh))


def _resumo_excel_faturas(xlsx_path: Path) -> dict[str, int]:
    resumo = {"faturas": 0, "pendencias": 0, "anomalias": 0}
    if not xlsx_path.exists():
        return resumo
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        for aba in resumo:
            if aba in wb.sheetnames:
                linhas = sum(1 for _ in wb[aba].iter_rows(min_row=2, values_only=True))
                resumo[aba] = linhas
    finally:
        wb.close()
    return resumo


def montar_corpo_resumo(saida_dir: Path) -> str:
    """Consolida os indicadores de todas as etapas para o corpo do e-mail."""
    pagamentos = _contar_csv_por_coluna(saida_dir / "lote_resultado.csv", "status")
    lancamentos_erp = _contar_csv_por_coluna(
        saida_dir / "lancamentos_erp.csv", "status"
    )
    aprovacoes_portal = _contar_csv_por_coluna(
        saida_dir / "portal_aprovacoes.csv", "status"
    )
    total_catalogo = _contar_linhas_csv(saida_dir / "catalogo.csv")
    excel_info = _resumo_excel_faturas(saida_dir / "relatorio_faturas.xlsx")

    linhas = [
        "Resumo da execucao do robo ContaFacil BPO - Contas a Pagar",
        "=" * 60,
        "",
        "1. Pagamentos em Lotes (por status):",
    ]
    if pagamentos:
        for st, qtd in sorted(pagamentos.items()):
            linhas.append(f"   - {st}: {qtd}")
    else:
        linhas.append("   - Nenhum registro encontrado.")

    linhas.extend(
        [
            "",
            "2. Faturas em PDF (relatorio_faturas.xlsx):",
            f"   - Faturas validas processadas: {excel_info['faturas']}",
            f"   - Faturas em pendencias: {excel_info['pendencias']}",
            f"   - Anomalias detectadas: {excel_info['anomalias']}",
            "",
            "3. Lancamentos na API do ERP:",
        ]
    )
    if lancamentos_erp:
        for st, qtd in sorted(lancamentos_erp.items()):
            linhas.append(f"   - {st}: {qtd}")
    else:
        linhas.append("   - Nenhum lancamento registrado.")

    linhas.extend(["", "4. Aprovacoes no Portal de Fornecedores:"])
    if aprovacoes_portal:
        for st, qtd in sorted(aprovacoes_portal.items()):
            linhas.append(f"   - {st}: {qtd}")
    else:
        linhas.append("   - Nenhuma aprovacao registrada.")

    linhas.extend(
        [
            "",
            "5. Catalogo de Precos:",
            f"   - Produtos coletados: {total_catalogo}",
            "",
            "Em anexo segue o arquivo relatorio_faturas.xlsx.",
        ]
    )
    return "\n".join(linhas)


def executar_email(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Envia o e-mail de resumo da execucao com relatorio_faturas.xlsx anexado."""
    anexo_path = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
    if not anexo_path.exists():
        raise FileNotFoundError(
            f"Anexo obrigatorio nao encontrado: {anexo_path}. Execute 'faturas' antes."
        )

    msg = EmailMessage()
    msg["From"] = settings.EMAIL_REMETENTE
    msg["To"] = settings.EMAIL_DESTINATARIO
    msg["Subject"] = f"[RPA ContaFacil] Resumo da execucao - {settings.BOT_NAME}"
    msg.set_content(montar_corpo_resumo(settings.SAIDA_DIR), charset="utf-8")

    dados_anexo = anexo_path.read_bytes()
    msg.add_attachment(
        dados_anexo,
        maintype="application",
        subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=anexo_path.name,
    )

    with smtplib.SMTP(
        settings.SMTP_HOST, settings.SMTP_PORT, timeout=settings.TIMEOUT_SEGUNDOS
    ) as smtp:
        if settings.SMTP_USAR_TLS:
            smtp.starttls()
        if settings.SMTP_USUARIO and settings.SMTP_SENHA:
            smtp.login(settings.SMTP_USUARIO, settings.SMTP_SENHA)
        smtp.send_message(msg)

    logger.info(
        "E-mail de resumo enviado para %s via %s:%d (TLS=%s).",
        mascarar_email(settings.EMAIL_DESTINATARIO),
        settings.SMTP_HOST,
        settings.SMTP_PORT,
        settings.SMTP_USAR_TLS,
    )
    return {
        "destinatario": settings.EMAIL_DESTINATARIO,
        "assunto": msg["Subject"],
        "anexo": str(anexo_path),
    }
