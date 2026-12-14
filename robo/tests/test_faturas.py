"""Testes unitarios offline para extracao Regex, parsing e anomalias de faturas."""

from __future__ import annotations

from modules.faturas import (
    detectar_anomalias,
    extrair_campos_texto_fatura,
    parse_valor_fatura,
)


def test_parse_valor_fatura_formatos_br_e_estrangeiro() -> None:
    assert parse_valor_fatura("1.500,00") == 1500.00
    assert parse_valor_fatura("2380.75") == 2380.75
    assert parse_valor_fatura("1,200.00") == 1200.00
    assert parse_valor_fatura("850.50") == 850.50
    assert parse_valor_fatura("abc") is None


def test_extrair_campos_tres_leiautes() -> None:
    leiaute_1 = (
        "CONTAFACIL BPO - FATURA DE SERVICOS\n"
        "Numero: NF-2026-0101\n"
        "Emissao: 03/11/2026        Vencimento: 03/12/2026\n"
        "CNPJ: 11.222.333/0001-81\n"
        "Contato: faturamento@alfatec.com.br\n"
        "VALOR TOTAL: R$ 1.500,00\n"
    )
    c1 = extrair_campos_texto_fatura(leiaute_1)
    assert c1["numero"] == "NF-2026-0101"
    assert c1["documento"] == "11.222.333/0001-81"
    assert c1["emissao"] == "03/11/2026"
    assert c1["vencimento"] == "03/12/2026"
    assert c1["valor_original"] == 1500.00
    assert c1["email_contato"] == "faturamento@alfatec.com.br"

    leiaute_2 = (
        "FATURA / INVOICE\n"
        "Doc No. NF-2026-0102\n"
        "Supplier ID 22333444000181\n"
        "Issue date 2026-11-04\n"
        "Due 2026-12-04\n"
        "E-mail para duvidas: contas@brilholimpeza.com.br\n"
        "Total: 2380.75\n"
    )
    c2 = extrair_campos_texto_fatura(leiaute_2)
    assert c2["numero"] == "NF-2026-0102"
    assert c2["documento"] == "22.333.444/0001-81"
    assert c2["emissao"] == "04/11/2026"
    assert c2["vencimento"] == "04/12/2026"
    assert c2["valor_original"] == 2380.75

    leiaute_3 = (
        "INVOICE\n"
        "Invoice number: NF-2026-0109\n"
        "Tax ID: 512345678\n"
        "Date: 2026-11-11   Due date: 2026-12-11\n"
        "Billing contact: billing@cloudnorth.io\n"
        "Total: USD 1,200.00\n"
    )
    c3 = extrair_campos_texto_fatura(leiaute_3)
    assert c3["numero"] == "NF-2026-0109"
    assert c3["documento"] == "512345678"
    assert c3["emissao"] == "11/11/2026"
    assert c3["vencimento"] == "11/12/2026"
    assert c3["valor_original"] == 1200.00
    assert c3["email_contato"] == "billing@cloudnorth.io"


def test_detectar_anomalias_todos_os_tipos() -> None:
    faturas = [
        {
            "arquivo": "a.pdf",
            "numero": "NF-2026-0001",
            "emissao": "10/11/2026",
            "vencimento": "05/11/2026",  # antes da emissao + duplicado + acima alcada
            "valor_brl": 12000.00,
        },
        {
            "arquivo": "b.pdf",
            "numero": "NF-2026-0001",  # duplicado
            "emissao": "10/11/2026",
            "vencimento": "20/11/2026",
            "valor_brl": 500.00,
        },
    ]
    anomalias = detectar_anomalias(faturas, limite_alcada=10000.00)
    pares = [(a["arquivo"], a["tipo"]) for a in anomalias]
    assert pares == [
        ("a.pdf", "NUMERO_DUPLICADO"),
        ("a.pdf", "VALOR_ACIMA_ALCADA"),
        ("a.pdf", "VENCIMENTO_ANTES_EMISSAO"),
        ("b.pdf", "NUMERO_DUPLICADO"),
    ]
