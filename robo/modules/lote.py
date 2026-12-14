"""Processamento e validacao de lotes de pagamento (Aulas 02 e 04)."""

from __future__ import annotations

import csv
import logging
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl

from config.settings import Settings

CAMPOS_SAIDA = ("lote", "id_pagamento", "cnpj", "valor", "vencimento", "status")
_CNPJ_MASK_CHARS_RE = re.compile(r"[.\-/]")


def normalizar_valor(valor_bruto: str | float | int | None) -> float | None:
    """Normaliza valores monetarios brasileiros/americanos; retorna None se invalido."""
    if valor_bruto is None:
        return None
    if isinstance(valor_bruto, (int, float)):
        numero = float(valor_bruto)
        return round(numero, 2) if math.isfinite(numero) else None

    texto = str(valor_bruto).strip()
    if not texto:
        return None

    texto = re.sub(r"(?i)r\$", "", texto).strip()
    texto = texto.replace(" ", "")
    if not texto:
        return None

    if "," in texto:
        # Formato BR: ponto e separador de milhar e virgula e decimal.
        texto = texto.replace(".", "").replace(",", ".")

    if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", texto):
        return None

    try:
        numero = float(texto)
    except ValueError:
        return None

    if not math.isfinite(numero):
        return None
    return round(numero, 2)


def extrair_digitos_cnpj(cnpj_bruto: str | None) -> str | None:
    """Remove caracteres de mascara de CNPJ e valida se restam exatamente 14 digitos."""
    if cnpj_bruto is None:
        return None
    limpo = _CNPJ_MASK_CHARS_RE.sub("", str(cnpj_bruto).strip())
    if not re.fullmatch(r"\d{14}", limpo):
        return None
    return limpo


def validar_cnpj(cnpj_bruto: str | None) -> bool:
    """Valida CNPJ com 14 digitos e algoritmo oficial dos dois digitos verificadores."""
    digitos = extrair_digitos_cnpj(cnpj_bruto)
    if digitos is None:
        return False
    if len(set(digitos)) == 1:
        return False

    def _calcular_digito(base: str, pesos: tuple[int, ...]) -> int:
        soma = sum(int(d) * p for d, p in zip(base, pesos))
        resto = soma % 11
        return 0 if resto < 2 else 11 - resto

    pesos_1 = (5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    pesos_2 = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)
    d1 = _calcular_digito(digitos[:12], pesos_1)
    d2 = _calcular_digito(digitos[:13], pesos_2)
    return int(digitos[12]) == d1 and int(digitos[13]) == d2


def formatar_cnpj(cnpj_bruto: str) -> str:
    """Formata um CNPJ de 14 digitos no padrao 00.000.000/0000-00."""
    digitos = extrair_digitos_cnpj(cnpj_bruto)
    if digitos is None:
        raise ValueError(f"CNPJ invalido para formatacao: {cnpj_bruto!r}")
    return f"{digitos[:2]}.{digitos[2:5]}.{digitos[5:8]}/{digitos[8:12]}-{digitos[12:]}"


def normalizar_data(data_bruta: str | None) -> str | None:
    """Normaliza datas dd/mm/aaaa ou aaaa-mm-dd para dd/mm/aaaa."""
    if data_bruta is None:
        return None
    texto = str(data_bruta).strip()
    if not texto:
        return None
    for formato in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(texto, formato)
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            continue
    return None


def carregar_categorias_fornecedores(xlsx_path: Path) -> dict[str, str]:
    """Carrega mapa {cnpj_14_digitos: categoria} a partir de fornecedores.xlsx."""
    categorias: dict[str, str] = {}
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb.active
        linhas = ws.iter_rows(values_only=True)
        cabecalho = next(linhas, None)
        if not cabecalho:
            return categorias
        colunas = {str(col).strip().lower(): idx for idx, col in enumerate(cabecalho) if col}
        idx_doc = colunas.get("documento", 0)
        idx_cat = colunas.get("categoria", 2)

        for row in linhas:
            if not row or len(row) <= max(idx_doc, idx_cat):
                continue
            doc_raw = str(row[idx_doc] or "").strip()
            cat_raw = str(row[idx_cat] or "").strip()
            digitos = extrair_digitos_cnpj(doc_raw)
            if digitos and cat_raw:
                categorias[digitos] = cat_raw
    finally:
        wb.close()
    return categorias


def classificar_linhas_lote(
    nome_lote: str,
    linhas: list[dict[str, str]],
    categorias_por_cnpj: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
    logger: logging.Logger | None = None,
) -> list[dict[str, str]]:
    """Aplica regras de negocio linha a linha com break em ERRO_CRITICO."""
    resultados: list[dict[str, str]] = []
    indice_parada: int | None = None

    for idx, linha in enumerate(linhas):
        id_pagamento = (linha.get("id_pagamento") or "").strip()
        cnpj_raw = (linha.get("cnpj_fornecedor") or "").strip()
        valor_raw = (linha.get("valor") or "").strip()
        vencimento_raw = (linha.get("vencimento") or "").strip()

        valor = normalizar_valor(valor_raw)
        vencimento = normalizar_data(vencimento_raw) or ""

        # Regra 1: valor invalido ou <= 0 -> ERRO_CRITICO e break no lote.
        if valor is None or valor <= 0:
            registro = {
                "lote": nome_lote,
                "id_pagamento": id_pagamento,
                "cnpj": "",
                "valor": "",
                "vencimento": "",
                "status": "ERRO_CRITICO",
            }
            resultados.append(registro)
            if logger:
                logger.error(
                    "Lote %s | %s | ERRO_CRITICO (valor=%r)",
                    nome_lote,
                    id_pagamento,
                    valor_raw,
                )
            indice_parada = idx
            break

        valor_fmt = f"{valor:.2f}"

        # Regra 2: CNPJ invalido -> REJEITADO_CADASTRO.
        if not validar_cnpj(cnpj_raw):
            registro = {
                "lote": nome_lote,
                "id_pagamento": id_pagamento,
                "cnpj": cnpj_raw,
                "valor": valor_fmt,
                "vencimento": vencimento,
                "status": "REJEITADO_CADASTRO",
            }
            resultados.append(registro)
            if logger:
                logger.warning(
                    "Lote %s | %s | REJEITADO_CADASTRO (cnpj=%s)",
                    nome_lote,
                    id_pagamento,
                    cnpj_raw,
                )
            continue

        digitos_cnpj = extrair_digitos_cnpj(cnpj_raw)
        assert digitos_cnpj is not None
        cnpj_fmt = formatar_cnpj(digitos_cnpj)

        # Regra 3: Valor acima do limite de alcada -> AUDITORIA.
        if valor > limite_alcada:
            registro = {
                "lote": nome_lote,
                "id_pagamento": id_pagamento,
                "cnpj": cnpj_fmt,
                "valor": valor_fmt,
                "vencimento": vencimento,
                "status": "AUDITORIA",
            }
            resultados.append(registro)
            if logger:
                logger.warning(
                    "Lote %s | %s | AUDITORIA (valor=%.2f > limite_alcada=%.2f)",
                    nome_lote,
                    id_pagamento,
                    valor,
                    limite_alcada,
                )
            continue

        # Regra 4: Fornecedor de Marketing com valor > limite_marketing -> AUDITORIA.
        categoria = categorias_por_cnpj.get(digitos_cnpj, "")
        if categoria.strip().lower() == "marketing" and valor > limite_marketing:
            registro = {
                "lote": nome_lote,
                "id_pagamento": id_pagamento,
                "cnpj": cnpj_fmt,
                "valor": valor_fmt,
                "vencimento": vencimento,
                "status": "AUDITORIA",
            }
            resultados.append(registro)
            if logger:
                logger.warning(
                    "Lote %s | %s | AUDITORIA (Marketing valor=%.2f > limite_marketing=%.2f)",
                    nome_lote,
                    id_pagamento,
                    valor,
                    limite_marketing,
                )
            continue

        # Regra 5: Aprovado.
        registro = {
            "lote": nome_lote,
            "id_pagamento": id_pagamento,
            "cnpj": cnpj_fmt,
            "valor": valor_fmt,
            "vencimento": vencimento,
            "status": "APROVADO",
        }
        resultados.append(registro)
        if logger:
            logger.info(
                "Lote %s | %s | APROVADO (valor=%s, vencimento=%s)",
                nome_lote,
                id_pagamento,
                valor_fmt,
                vencimento,
            )

    if indice_parada is not None:
        for restante in linhas[indice_parada + 1 :]:
            id_restante = (restante.get("id_pagamento") or "").strip()
            resultados.append(
                {
                    "lote": nome_lote,
                    "id_pagamento": id_restante,
                    "cnpj": "",
                    "valor": "",
                    "vencimento": "",
                    "status": "NAO_PROCESSADO",
                }
            )
            if logger:
                logger.info(
                    "Lote %s | %s | NAO_PROCESSADO (lote interrompido por ERRO_CRITICO)",
                    nome_lote,
                    id_restante,
                )

    return resultados


def processar_arquivo_lote(
    arquivo_csv: Path,
    categorias_por_cnpj: dict[str, str],
    limite_alcada: float,
    limite_marketing: float,
    logger: logging.Logger | None = None,
) -> list[dict[str, str]]:
    """Le um arquivo de lote com resiliencia (try/except/finally) e classifica linhas."""
    nome_lote = arquivo_csv.stem
    try:
        with open(arquivo_csv, "r", encoding="utf-8-sig", newline="") as fh:
            leitor = csv.DictReader(fh, delimiter=";")
            linhas = [dict(row) for row in leitor]
        return classificar_linhas_lote(
            nome_lote=nome_lote,
            linhas=linhas,
            categorias_por_cnpj=categorias_por_cnpj,
            limite_alcada=limite_alcada,
            limite_marketing=limite_marketing,
            logger=logger,
        )
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        if logger:
            logger.error("Falha ao ler arquivo de lote %s: %s", arquivo_csv, exc)
        return []
    finally:
        if logger:
            logger.info("Fim da tentativa de processamento do lote %s.", nome_lote)


def executar_lotes(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Processa todos os lotes de pagamento e grava robo/saida/lote_resultado.csv."""
    fornecedores_xlsx = settings.DADOS_DIR / "fornecedores.xlsx"
    categorias_por_cnpj: dict[str, str] = {}
    try:
        categorias_por_cnpj = carregar_categorias_fornecedores(fornecedores_xlsx)
    except OSError as exc:
        logger.error("Nao foi possivel ler %s: %s", fornecedores_xlsx, exc)
    finally:
        logger.info("Fim da leitura do cadastro de fornecedores para lotes.")

    lotes_dir = settings.DADOS_DIR / "lotes"
    arquivos_lote = sorted(lotes_dir.glob("*.csv")) if lotes_dir.exists() else []
    if not arquivos_lote:
        logger.error("Nenhum arquivo de lote encontrado em %s.", lotes_dir)

    todos_resultados: list[dict[str, str]] = []
    for arquivo in arquivos_lote:
        resultados_lote = processar_arquivo_lote(
            arquivo_csv=arquivo,
            categorias_por_cnpj=categorias_por_cnpj,
            limite_alcada=settings.LIMITE_ALCADA,
            limite_marketing=settings.LIMITE_MARKETING,
            logger=logger,
        )
        todos_resultados.extend(resultados_lote)

    settings.SAIDA_DIR.mkdir(parents=True, exist_ok=True)
    destino = settings.SAIDA_DIR / "lote_resultado.csv"
    with open(destino, "w", encoding="utf-8", newline="") as fh:
        escritor = csv.DictWriter(fh, fieldnames=list(CAMPOS_SAIDA), delimiter=",")
        escritor.writeheader()
        escritor.writerows(todos_resultados)

    contagem: dict[str, int] = {}
    for item in todos_resultados:
        st = item["status"]
        contagem[st] = contagem.get(st, 0) + 1

    logger.info(
        "Processamento de lotes concluido: %d registros salvos em %s (%s).",
        len(todos_resultados),
        destino,
        contagem,
    )
    return {"arquivo": str(destino), "total": len(todos_resultados), "por_status": contagem}
