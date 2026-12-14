"""Testes unitarios offline para regras puras do modulo de lotes."""

from __future__ import annotations

import logging
from pathlib import Path

from modules.lote import (
    classificar_linhas_lote,
    formatar_cnpj,
    normalizar_data,
    normalizar_valor,
    processar_arquivo_lote,
    validar_cnpj,
)


def test_validar_cnpj_casos_validos_e_invalidos() -> None:
    assert validar_cnpj("11.222.333/0001-81") is True
    assert validar_cnpj("22333444000181") is True
    assert validar_cnpj("88.999.000/0001-98") is True

    # Digitos verificadores invalidos, tamanho incorreto, repetidos ou texto
    assert validar_cnpj("11.222.333/0001-00") is False
    assert validar_cnpj("12.345.678/0001") is False
    assert validar_cnpj("00.000.000/0000-00") is False
    assert validar_cnpj("11.222.333/0001-8A") is False
    assert validar_cnpj("") is False
    assert formatar_cnpj("22333444000181") == "22.333.444/0001-81"


def test_normalizar_valor_varios_formatos() -> None:
    assert normalizar_valor("1.250,00") == 1250.00
    assert normalizar_valor("R$ 12.500,00") == 12500.00
    assert normalizar_valor("  830.40 ") == 830.40
    assert normalizar_valor("450,9") == 450.90
    assert normalizar_valor("-50,00") == -50.00
    assert normalizar_valor("0,00") == 0.00

    assert normalizar_valor("") is None
    assert normalizar_valor("   ") is None
    assert normalizar_valor("abc") is None
    assert normalizar_valor("R$ ") is None


def test_normalizar_data_formatos_validos_e_invalidos() -> None:
    assert normalizar_data("05/12/2026") == "05/12/2026"
    assert normalizar_data("2026-12-06") == "06/12/2026"
    assert normalizar_data(" 2026-12-21 ") == "21/12/2026"

    assert normalizar_data("31/02/2026") is None
    assert normalizar_data("data-invalida") is None
    assert normalizar_data("") is None


def test_classificar_linhas_break_erro_critico_e_demais_regras() -> None:
    categorias = {
        "55666777000181": "Marketing",
        "11222333000181": "Tecnologia",
    }
    linhas = [
        {
            "id_pagamento": "PG-0001",
            "cnpj_fornecedor": "11222333000181",
            "valor": "R$ 1.500,00",
            "vencimento": "2026-12-10",
        },
        {
            "id_pagamento": "PG-0002",
            "cnpj_fornecedor": "11.222.333/0001-00",  # CNPJ invalido
            "valor": "300,00",
            "vencimento": "11/12/2026",
        },
        {
            "id_pagamento": "PG-0003",
            "cnpj_fornecedor": "55.666.777/0001-81",  # Marketing > 5000
            "valor": "5000.01",
            "vencimento": "12/12/2026",
        },
        {
            "id_pagamento": "PG-0004",
            "cnpj_fornecedor": "11.222.333/0001-81",  # > limite alcada
            "valor": "10000.01",
            "vencimento": "13/12/2026",
        },
        {
            "id_pagamento": "PG-0005",
            "cnpj_fornecedor": "11.222.333/0001-81",
            "valor": "0,00",  # ERRO_CRITICO -> break
            "vencimento": "14/12/2026",
        },
        {
            "id_pagamento": "PG-0006",
            "cnpj_fornecedor": "11.222.333/0001-81",
            "valor": "250,00",
            "vencimento": "15/12/2026",
        },
    ]

    resultado = classificar_linhas_lote(
        nome_lote="lote_teste",
        linhas=linhas,
        categorias_por_cnpj=categorias,
        limite_alcada=10000.00,
        limite_marketing=5000.00,
    )

    assert [r["status"] for r in resultado] == [
        "APROVADO",
        "REJEITADO_CADASTRO",
        "AUDITORIA",
        "AUDITORIA",
        "ERRO_CRITICO",
        "NAO_PROCESSADO",
    ]
    assert resultado[0]["cnpj"] == "11.222.333/0001-81"
    assert resultado[0]["valor"] == "1500.00"
    assert resultado[0]["vencimento"] == "10/12/2026"
    assert resultado[1]["cnpj"] == "11.222.333/0001-00"
    assert resultado[4]["valor"] == ""
    assert resultado[5]["cnpj"] == ""


def test_variacao_limite_alcada_e_fornecedor_nao_cadastrado() -> None:
    linhas = [
        {
            "id_pagamento": "PG-0010",
            "cnpj_fornecedor": "66.777.888/0001-81",  # CNPJ valido fora do cadastro
            "valor": "6000,00",
            "vencimento": "20/12/2026",
        },
        {
            "id_pagamento": "PG-0011",
            "cnpj_fornecedor": "55.666.777/0001-81",  # Marketing <= 5000
            "valor": "5000,00",
            "vencimento": "20/12/2026",
        },
    ]
    res_padrao = classificar_linhas_lote(
        nome_lote="lote_a",
        linhas=linhas,
        categorias_por_cnpj={"55666777000181": "Marketing"},
        limite_alcada=10000.00,
        limite_marketing=5000.00,
    )
    assert [r["status"] for r in res_padrao] == ["APROVADO", "APROVADO"]

    res_alcada_menor = classificar_linhas_lote(
        nome_lote="lote_a",
        linhas=linhas,
        categorias_por_cnpj={"55666777000181": "Marketing"},
        limite_alcada=5500.00,
        limite_marketing=5000.00,
    )
    assert [r["status"] for r in res_alcada_menor] == ["AUDITORIA", "APROVADO"]


def test_arquivo_lote_ausente_nao_derruba(tmp_path: Path) -> None:
    logger = logging.getLogger("test_lote_ausente")
    inexistente = tmp_path / "lote_inexistente.csv"
    res = processar_arquivo_lote(
        arquivo_csv=inexistente,
        categorias_por_cnpj={},
        limite_alcada=10000.00,
        limite_marketing=5000.00,
        logger=logger,
    )
    assert res == []
