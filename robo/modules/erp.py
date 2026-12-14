"""Lancamento de faturas na API REST do ERP com fila, workers e retry (Aulas 12 e 13)."""

from __future__ import annotations

import csv
import logging
import queue
import threading
from pathlib import Path
from typing import Any

import openpyxl
import requests
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import Settings
from modules.state import StateManager

CAMPOS_ERP = ("numero", "status", "id_erp", "tentativas")


class _Retryable503Error(RuntimeError):
    """Excecao interna para acionar retry apenas em HTTP 503."""


def _carregar_faturas_relatorio(xlsx_path: Path) -> list[dict[str, Any]]:
    """Le a aba 'faturas' do relatorio_faturas.xlsx."""
    if not xlsx_path.exists():
        raise FileNotFoundError(
            f"Relatorio {xlsx_path} nao encontrado. Execute 'faturas' antes de 'erp'."
        )
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb["faturas"]
        linhas = ws.iter_rows(values_only=True)
        cabecalho = next(linhas, None)
        if not cabecalho:
            return []
        cols = {str(c).strip().lower(): i for i, c in enumerate(cabecalho) if c}
        registros: list[dict[str, Any]] = []
        for row in linhas:
            if not row or row[cols["numero"]] is None:
                continue
            registros.append(
                {
                    "numero": str(row[cols["numero"]]).strip(),
                    "documento": str(row[cols["documento"]]).strip(),
                    "vencimento": str(row[cols["vencimento"]]).strip(),
                    "valor_brl": round(float(row[cols["valor_brl"]]), 2),
                }
            )
        return registros
    finally:
        wb.close()


def _enviar_com_retry(
    item: dict[str, Any],
    settings: Settings,
    logger: logging.Logger,
) -> tuple[str, str, int]:
    """Envia POST ao ERP com backoff exponencial somente em 503 e erros de conexao."""
    headers = {
        "Authorization": f"Bearer {settings.API_ERP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "numero": item["numero"],
        "documento": item["documento"],
        "vencimento": item["vencimento"],
        "valor_brl": round(float(item["valor_brl"]), 2),
    }
    tentativas = 0

    def _antes_retry(retry_state: RetryCallState) -> None:
        logger.warning(
            "Retry %d/%d para fatura %s apos falha transitoria: %s",
            retry_state.attempt_number,
            settings.MAX_RETRIES,
            item["numero"],
            retry_state.outcome.exception() if retry_state.outcome else "desconhecida",
        )

    try:
        retrying = Retrying(
            stop=stop_after_attempt(settings.MAX_RETRIES),
            wait=wait_exponential(multiplier=0.5, min=0.5, max=8.0),
            retry=retry_if_exception_type(
                (_Retryable503Error, requests.ConnectionError, requests.Timeout)
            ),
            before_sleep=_antes_retry,
            reraise=True,
        )
        for attempt in retrying:
            with attempt:
                tentativas = attempt.retry_state.attempt_number
                resp = requests.post(
                    settings.API_ERP_URL,
                    json=payload,
                    headers=headers,
                    timeout=settings.TIMEOUT_SEGUNDOS,
                )
                if resp.status_code == 503:
                    raise _Retryable503Error("HTTP 503 Service Unavailable")
                if resp.status_code == 201:
                    dados = resp.json()
                    id_erp = str(dados.get("id_erp") or "")
                    return "LANCADO", id_erp, tentativas
                if resp.status_code == 409:
                    return "JA_LANCADO", "", tentativas
                # Erros definitivos (400, 401, etc.): nao repete.
                logger.error(
                    "Erro definitivo ao lancar %s (HTTP %d): %s",
                    item["numero"],
                    resp.status_code,
                    resp.text,
                )
                return "FALHA", "", tentativas
    except (_Retryable503Error, requests.RequestException) as exc:
        logger.error(
            "Falha ao lancar %s apos %d tentativas: %s",
            item["numero"],
            tentativas,
            exc,
        )
        return "FALHA", "", tentativas

    return "FALHA", "", tentativas


def executar_erp(
    settings: Settings, state: StateManager, logger: logging.Logger
) -> dict[str, Any]:
    """Envia faturas para a API do ERP usando Queue, workers e idempotencia."""
    xlsx_path = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
    faturas = _carregar_faturas_relatorio(xlsx_path)

    resultados_por_indice: dict[int, dict[str, Any]] = {}
    resultados_lock = threading.Lock()
    fila: queue.Queue[tuple[int, dict[str, Any]] | None] = queue.Queue()

    pendentes = 0
    for idx, item in enumerate(faturas):
        salvo = state.obter_erp(item["numero"])
        if salvo is not None:
            resultados_por_indice[idx] = {
                "numero": item["numero"],
                "status": "JA_LANCADO",
                "id_erp": str(salvo.get("id_erp") or ""),
                "tentativas": 0,
            }
            logger.info(
                "Fatura %s ja registrada no estado -> JA_LANCADO (tentativas=0).",
                item["numero"],
            )
        else:
            fila.put((idx, item))
            pendentes += 1

    num_workers = max(2, settings.ERP_WORKERS)

    def _worker() -> None:
        while True:
            tarefa = fila.get()
            if tarefa is None:
                fila.task_done()
                return
            idx, item = tarefa
            try:
                status, id_erp, tentativas = _enviar_com_retry(item, settings, logger)
                if status in ("LANCADO", "JA_LANCADO"):
                    state.registrar_erp(item["numero"], status, id_erp)
                logger.info(
                    "Fatura %s -> %s (id_erp=%s, tentativas=%d)",
                    item["numero"],
                    status,
                    id_erp or "-",
                    tentativas,
                )
                with resultados_lock:
                    resultados_por_indice[idx] = {
                        "numero": item["numero"],
                        "status": status,
                        "id_erp": id_erp,
                        "tentativas": tentativas,
                    }
            except Exception as exc:  # noqa: BLE001
                logger.exception("Erro inesperado no worker ao processar %s: %s", item["numero"], exc)
                with resultados_lock:
                    resultados_por_indice[idx] = {
                        "numero": item["numero"],
                        "status": "FALHA",
                        "id_erp": "",
                        "tentativas": 1,
                    }
            finally:
                fila.task_done()

    threads: list[threading.Thread] = []
    if pendentes > 0:
        for i in range(num_workers):
            t = threading.Thread(target=_worker, name=f"ERPWorker-{i + 1}", daemon=True)
            t.start()
            threads.append(t)

        fila.join()
        for _ in threads:
            fila.put(None)
        for t in threads:
            t.join(timeout=5.0)

    linhas_saida = [resultados_por_indice[i] for i in range(len(faturas))]
    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)
    destino = settings.SAIDA_DIR / "lancamentos_erp.csv"
    with open(destino, "w", encoding="utf-8", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(CAMPOS_ERP), delimiter=",")
        escritor.writeheader()
        escritor.writerows(linhas_saida)

    contagem: dict[str, int] = {}
    for item in linhas_saida:
        st = item["status"]
        contagem[st] = contagem.get(st, 0) + 1

    logger.info(
        "Lancamentos ERP salvos em %s (%s).",
        destino,
        contagem,
    )
    return {"arquivo": str(destino), "total": len(linhas_saida), "por_status": contagem}
