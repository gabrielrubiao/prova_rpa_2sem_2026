"""Leitura de faturas em PDF, Regex, cotacoes assincronas e relatorio Excel (Aulas 11 e 13)."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import openpyxl
import pandas as pd
from pypdf import PdfReader

logging.getLogger("pypdf").setLevel(logging.CRITICAL)

from config.settings import Settings
from modules.logger import mascarar_email
from modules.lote import extrair_digitos_cnpj, formatar_cnpj, normalizar_data

CAMPOS_OBRIGATORIOS = (
    "numero",
    "documento",
    "emissao",
    "vencimento",
    "valor_original",
    "email_contato",
)

COLUNAS_FATURAS = [
    "arquivo",
    "numero",
    "documento",
    "razao_social",
    "categoria",
    "emissao",
    "vencimento",
    "moeda",
    "valor_original",
    "cotacao",
    "valor_brl",
    "email_contato",
]
COLUNAS_PENDENCIAS = ["arquivo", "motivo"]
COLUNAS_RESUMO = ["razao_social", "qtd_faturas", "total_brl"]
COLUNAS_ANOMALIAS = ["arquivo", "tipo", "detalhe"]

_RE_NUMERO = re.compile(
    r"(?:Numero|Doc\s*No\.?|Invoice\s*number)\s*:?\s*(NF-\d{4}-\d{4})\b",
    re.IGNORECASE,
)
_RE_NUMERO_FALLBACK = re.compile(r"\b(NF-\d{4}-\d{4})\b", re.IGNORECASE)
_RE_DOCUMENTO = re.compile(
    r"(?:CNPJ|Supplier\s*ID|Tax\s*ID)\s*:?\s*(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14}|\d{9})\b",
    re.IGNORECASE,
)
_RE_DOCUMENTO_FALLBACK = re.compile(
    r"\b(\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})\b"
)
_RE_EMISSAO = re.compile(
    r"(?:Emissao|Issue\s*date|(?<!Due\s)Date)\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_RE_VENCIMENTO = re.compile(
    r"(?:Vencimento|Due\s*date|Due)\s*:?\s*(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_RE_VALOR = re.compile(
    r"(?:VALOR\s+TOTAL|Total)\s*:?\s*(?:R\$|USD|EUR)?\s*([\d.,]+)",
    re.IGNORECASE,
)
_RE_EMAIL = re.compile(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")


def normalizar_documento_fatura(doc_bruto: str | None) -> str | None:
    """Normaliza documento como CNPJ mascarado (14 digitos) ou NIF (9 digitos)."""
    if not doc_bruto:
        return None
    texto = str(doc_bruto).strip()
    cnpj_digitos = extrair_digitos_cnpj(texto)
    if cnpj_digitos is not None:
        return formatar_cnpj(cnpj_digitos)
    apenas_digitos = re.sub(r"\D", "", texto)
    if len(apenas_digitos) == 9:
        return apenas_digitos
    return None


def chave_documento(doc_bruto: str | None) -> str | None:
    """Retorna chave canonica (somente digitos) para cruzamento com fornecedores.xlsx."""
    if not doc_bruto:
        return None
    cnpj_digitos = extrair_digitos_cnpj(doc_bruto)
    if cnpj_digitos is not None:
        return cnpj_digitos
    apenas_digitos = re.sub(r"\D", "", str(doc_bruto))
    if len(apenas_digitos) == 9:
        return apenas_digitos
    return None


def parse_valor_fatura(valor_texto: str | None) -> float | None:
    """Converte valor monetario de PDF (BR 1.500,00 ou US 1,200.00 / 2380.75)."""
    if not valor_texto:
        return None
    texto = valor_texto.strip().replace(" ", "")
    if not texto:
        return None

    if "," in texto and "." in texto:
        # O ultimo separador define o decimal.
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")

    if not re.fullmatch(r"\d+(?:\.\d+)?", texto):
        return None
    return round(float(texto), 2)


def extrair_campos_texto_fatura(texto: str) -> dict[str, Any]:
    """Extrai campos estruturados dos 3 leiautes de fatura via Regex."""
    resultado: dict[str, Any] = {campo: None for campo in CAMPOS_OBRIGATORIOS}

    m_num = _RE_NUMERO.search(texto) or _RE_NUMERO_FALLBACK.search(texto)
    if m_num:
        resultado["numero"] = m_num.group(1).upper()

    m_doc = _RE_DOCUMENTO.search(texto) or _RE_DOCUMENTO_FALLBACK.search(texto)
    if m_doc:
        resultado["documento"] = normalizar_documento_fatura(m_doc.group(1))

    m_emi = _RE_EMISSAO.search(texto)
    if m_emi:
        resultado["emissao"] = normalizar_data(m_emi.group(1))

    m_ven = _RE_VENCIMENTO.search(texto)
    if m_ven:
        resultado["vencimento"] = normalizar_data(m_ven.group(1))

    m_val = _RE_VALOR.search(texto)
    if m_val:
        resultado["valor_original"] = parse_valor_fatura(m_val.group(1))

    m_email = _RE_EMAIL.search(texto)
    if m_email:
        resultado["email_contato"] = m_email.group(1).strip().lower()

    return resultado


def ler_texto_pdf(caminho_pdf: Path) -> str:
    """Le todo o texto de um arquivo PDF usando pypdf."""
    reader = PdfReader(str(caminho_pdf))
    partes = []
    for pagina in reader.pages:
        partes.append(pagina.extract_text() or "")
    texto = "\n".join(partes).strip()
    if not texto:
        raise ValueError("PDF sem texto extraivel")
    return texto


def carregar_cadastro_fornecedores(xlsx_path: Path) -> dict[str, dict[str, str]]:
    """Carrega fornecedores.xlsx indexado por documento (14 digitos CNPJ ou 9 NIF)."""
    fornecedores: dict[str, dict[str, str]] = {}
    wb = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb.active
        linhas = ws.iter_rows(values_only=True)
        cabecalho = next(linhas, None)
        if not cabecalho:
            return fornecedores
        cols = {str(c).strip().lower(): i for i, c in enumerate(cabecalho) if c}

        for row in linhas:
            if not row:
                continue
            doc_raw = str(row[cols["documento"]] or "").strip()
            chave = chave_documento(doc_raw)
            if not chave:
                continue
            fornecedores[chave] = {
                "documento": normalizar_documento_fatura(doc_raw) or doc_raw,
                "razao_social": str(row[cols["razao_social"]] or "").strip(),
                "categoria": str(row[cols["categoria"]] or "").strip(),
                "email": str(row[cols["email"]] or "").strip().lower(),
                "moeda": str(row[cols["moeda"]] or "BRL").strip().upper(),
            }
    finally:
        wb.close()
    return fornecedores


async def _buscar_cotacao_moeda(
    client: httpx.AsyncClient, base_url: str, moeda: str
) -> tuple[str, float]:
    url = f"{base_url}/{moeda}-BRL"
    resp = await client.get(url)
    resp.raise_for_status()
    dados = resp.json()
    chave = f"{moeda}BRL"
    if chave not in dados or "bid" not in dados[chave]:
        raise ValueError(f"Resposta inesperada da API de cotacao para {moeda}: {dados}")
    return moeda, float(dados[chave]["bid"])


async def buscar_cotacoes_async(
    base_url: str,
    moedas: list[str],
    timeout_segundos: float,
    logger: logging.Logger | None = None,
) -> dict[str, float]:
    """Busca cotacoes de moedas estrangeiras em paralelo com asyncio.gather."""
    cotacoes: dict[str, float] = {"BRL": 1.0}
    alvo = sorted({m.upper() for m in moedas if m.upper() != "BRL"})
    if not alvo:
        return cotacoes

    inicio = time.perf_counter()
    timeout = httpx.Timeout(timeout_segundos)
    async with httpx.AsyncClient(timeout=timeout) as client:
        tarefas = [_buscar_cotacao_moeda(client, base_url, m) for m in alvo]
        pares = await asyncio.gather(*tarefas)
    for moeda, bid in pares:
        cotacoes[moeda] = bid
    duracao = time.perf_counter() - inicio
    if logger:
        logger.info(
            "Cotacoes obtidas em paralelo (%s) em %.3fs: %s",
            ", ".join(alvo),
            duracao,
            {k: cotacoes[k] for k in alvo},
        )
    return cotacoes


def detectar_anomalias(
    faturas: list[dict[str, Any]], limite_alcada: float
) -> list[dict[str, str]]:
    """Detecta NUMERO_DUPLICADO, VENCIMENTO_ANTES_EMISSAO e VALOR_ACIMA_ALCADA."""
    anomalias: list[dict[str, str]] = []
    contagem_numeros = Counter(f["numero"] for f in faturas)
    arquivos_por_numero: dict[str, list[str]] = defaultdict(list)
    for f in faturas:
        arquivos_por_numero[f["numero"]].append(f["arquivo"])

    for f in faturas:
        arquivo = f["arquivo"]
        numero = f["numero"]

        if contagem_numeros[numero] > 1:
            outros = ", ".join(sorted(arquivos_por_numero[numero]))
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "NUMERO_DUPLICADO",
                    "detalhe": f"Numero {numero} aparece em multiplos arquivos ({outros})",
                }
            )

        dt_emissao = datetime.strptime(f["emissao"], "%d/%m/%Y")
        dt_vencimento = datetime.strptime(f["vencimento"], "%d/%m/%Y")
        if dt_vencimento < dt_emissao:
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "VENCIMENTO_ANTES_EMISSAO",
                    "detalhe": (
                        f"Vencimento {f['vencimento']} anterior a emissao {f['emissao']}"
                    ),
                }
            )

        if float(f["valor_brl"]) > limite_alcada:
            anomalias.append(
                {
                    "arquivo": arquivo,
                    "tipo": "VALOR_ACIMA_ALCADA",
                    "detalhe": (
                        f"Valor BRL {f['valor_brl']:.2f} supera o limite {limite_alcada:.2f}"
                    ),
                }
            )

    anomalias.sort(key=lambda item: (item["arquivo"], item["tipo"]))
    return anomalias


def gerar_resumo_fornecedor(faturas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Consolida quantidade de faturas e total em BRL por razao social."""
    agrupado: dict[str, dict[str, Any]] = {}
    for f in faturas:
        razao = f["razao_social"]
        if razao not in agrupado:
            agrupado[razao] = {"razao_social": razao, "qtd_faturas": 0, "total_brl": 0.0}
        agrupado[razao]["qtd_faturas"] += 1
        agrupado[razao]["total_brl"] = round(
            agrupado[razao]["total_brl"] + float(f["valor_brl"]), 2
        )

    resumo = list(agrupado.values())
    resumo.sort(key=lambda r: (-r["total_brl"], r["razao_social"]))
    return resumo


def salvar_relatorio_excel(
    destino: Path,
    faturas: list[dict[str, Any]],
    pendencias: list[dict[str, str]],
    resumo_fornecedor: list[dict[str, Any]],
    anomalias: list[dict[str, str]],
) -> None:
    """Grava relatorio_faturas.xlsx com as 4 abas e ordenacoes especificadas."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    df_faturas = pd.DataFrame(faturas, columns=COLUNAS_FATURAS)
    if not df_faturas.empty:
        df_faturas = df_faturas.sort_values(by=["numero", "arquivo"]).reset_index(drop=True)

    df_pendencias = pd.DataFrame(pendencias, columns=COLUNAS_PENDENCIAS)
    if not df_pendencias.empty:
        df_pendencias = df_pendencias.sort_values(by=["arquivo"]).reset_index(drop=True)

    df_resumo = pd.DataFrame(resumo_fornecedor, columns=COLUNAS_RESUMO)
    if not df_resumo.empty:
        df_resumo = df_resumo.sort_values(
            by=["total_brl", "razao_social"], ascending=[False, True]
        ).reset_index(drop=True)

    df_anomalias = pd.DataFrame(anomalias, columns=COLUNAS_ANOMALIAS)
    if not df_anomalias.empty:
        df_anomalias = df_anomalias.sort_values(by=["arquivo", "tipo"]).reset_index(
            drop=True
        )

    with pd.ExcelWriter(destino, engine="openpyxl") as writer:
        df_faturas.to_excel(writer, sheet_name="faturas", index=False)
        df_pendencias.to_excel(writer, sheet_name="pendencias", index=False)
        df_resumo.to_excel(writer, sheet_name="resumo_fornecedor", index=False)
        df_anomalias.to_excel(writer, sheet_name="anomalias", index=False)


def executar_faturas(settings: Settings, logger: logging.Logger) -> dict[str, Any]:
    """Processa PDFs de faturas, consulta cotacoes em paralelo e gera relatorio Excel."""
    fornecedores_xlsx = settings.DADOS_DIR / "fornecedores.xlsx"
    fornecedores = carregar_cadastro_fornecedores(fornecedores_xlsx)

    faturas_dir = settings.DADOS_DIR / "faturas"
    pdfs = sorted(faturas_dir.glob("*.pdf")) if faturas_dir.exists() else []
    if not pdfs:
        logger.warning("Nenhum PDF encontrado em %s.", faturas_dir)

    pre_validas: list[dict[str, Any]] = []
    pendencias: list[dict[str, str]] = []

    for pdf_path in pdfs:
        nome_arquivo = pdf_path.name
        try:
            texto = ler_texto_pdf(pdf_path)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Fatura %s ilegivel (%s) -> pendencias.", nome_arquivo, exc)
            pendencias.append({"arquivo": nome_arquivo, "motivo": "ARQUIVO_ILEGIVEL"})
            continue
        finally:
            logger.debug("Fim da leitura do arquivo PDF %s.", nome_arquivo)

        campos = extrair_campos_texto_fatura(texto)
        campo_faltante = next(
            (c for c in CAMPOS_OBRIGATORIOS if campos.get(c) in (None, "")), None
        )
        if campo_faltante is not None:
            motivo = f"CAMPO_AUSENTE:{campo_faltante}"
            logger.warning("Fatura %s com %s -> pendencias.", nome_arquivo, motivo)
            pendencias.append({"arquivo": nome_arquivo, "motivo": motivo})
            continue

        chave = chave_documento(campos["documento"])
        fornecedor = fornecedores.get(chave or "")
        if fornecedor is None:
            logger.warning(
                "Fatura %s documento %s nao cadastrado -> pendencias.",
                nome_arquivo,
                campos["documento"],
            )
            pendencias.append(
                {"arquivo": nome_arquivo, "motivo": "FORNECEDOR_NAO_CADASTRADO"}
            )
            continue

        pre_validas.append(
            {
                "arquivo": nome_arquivo,
                "numero": campos["numero"],
                "documento": campos["documento"],
                "razao_social": fornecedor["razao_social"],
                "categoria": fornecedor["categoria"],
                "emissao": campos["emissao"],
                "vencimento": campos["vencimento"],
                "moeda": fornecedor["moeda"],
                "valor_original": float(campos["valor_original"]),
                "email_contato": campos["email_contato"],
            }
        )

    # Busca USD e EUR em paralelo com asyncio.
    cotacoes = asyncio.run(
        buscar_cotacoes_async(
            base_url=settings.API_COTACAO_BASE_URL,
            moedas=["USD", "EUR"],
            timeout_segundos=settings.TIMEOUT_SEGUNDOS,
            logger=logger,
        )
    )

    faturas_finais: list[dict[str, Any]] = []
    for item in pre_validas:
        moeda = item["moeda"]
        if moeda not in cotacoes:
            extras = asyncio.run(
                buscar_cotacoes_async(
                    base_url=settings.API_COTACAO_BASE_URL,
                    moedas=[moeda],
                    timeout_segundos=settings.TIMEOUT_SEGUNDOS,
                    logger=logger,
                )
            )
            cotacoes.update(extras)
        cotacao = float(cotacoes[moeda])
        valor_brl = round(item["valor_original"] * cotacao, 2)
        registro = {
            **item,
            "cotacao": cotacao,
            "valor_brl": valor_brl,
        }
        faturas_finais.append(registro)
        logger.info(
            "Fatura processada | %s | %s | %s %.2f -> BRL %.2f | contato=%s",
            registro["arquivo"],
            registro["numero"],
            moeda,
            registro["valor_original"],
            valor_brl,
            mascarar_email(registro["email_contato"]),
        )

    faturas_finais.sort(key=lambda r: (r["numero"], r["arquivo"]))
    pendencias.sort(key=lambda r: r["arquivo"])
    resumo = gerar_resumo_fornecedor(faturas_finais)
    anomalias = detectar_anomalias(faturas_finais, settings.LIMITE_ALCADA)

    destino = settings.SAIDA_DIR / "relatorio_faturas.xlsx"
    salvar_relatorio_excel(
        destino=destino,
        faturas=faturas_finais,
        pendencias=pendencias,
        resumo_fornecedor=resumo,
        anomalias=anomalias,
    )
    logger.info(
        "Relatorio Excel salvo em %s (faturas=%d, pendencias=%d, anomalias=%d).",
        destino,
        len(faturas_finais),
        len(pendencias),
        len(anomalias),
    )
    return {
        "arquivo": str(destino),
        "faturas": len(faturas_finais),
        "pendencias": len(pendencias),
        "anomalias": len(anomalias),
    }
