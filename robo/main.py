"""Ponto de entrada CLI e menu interativo do robo ContaFacil BPO (Aula 03)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROBO_DIR = Path(__file__).resolve().parent
if str(ROBO_DIR) not in sys.path:
    sys.path.insert(0, str(ROBO_DIR))

from config.settings import carregar_configuracoes, imprimir_configuracoes
from modules.catalogo import executar_catalogo
from modules.desktop import executar_desktop
from modules.email_report import executar_email
from modules.erp import executar_erp
from modules.faturas import executar_faturas
from modules.logger import configurar_logger
from modules.lote import executar_lotes
from modules.portal import executar_portal
from modules.state import StateManager

COMANDOS_DISPONIVEIS = (
    "config",
    "lote",
    "desktop",
    "catalogo",
    "faturas",
    "erp",
    "portal",
    "email",
    "tudo",
)


def _executar_comando(comando: str, limpar_estado: bool = False) -> int:
    settings = carregar_configuracoes()
    logger = configurar_logger(settings.SAIDA_DIR, segredos=settings.segredos)
    state = StateManager(settings.ESTADO_ARQUIVO)

    if limpar_estado:
        state.limpar()
        logger.info("Estado limpo antes da execucao (--limpar-estado).")

    try:
        if comando == "config":
            imprimir_configuracoes(settings)
            return 0
        if comando == "lote":
            executar_lotes(settings, logger)
            return 0
        if comando == "desktop":
            executar_desktop(settings, state, logger)
            return 0
        if comando == "catalogo":
            executar_catalogo(settings, logger)
            return 0
        if comando == "faturas":
            executar_faturas(settings, logger)
            return 0
        if comando == "erp":
            executar_erp(settings, state, logger)
            return 0
        if comando == "portal":
            executar_portal(settings, state, logger)
            return 0
        if comando == "email":
            executar_email(settings, logger)
            return 0
        if comando == "tudo":
            logger.info("Iniciando fluxo completo 'tudo'...")
            executar_lotes(settings, logger)
            executar_catalogo(settings, logger)
            executar_faturas(settings, logger)
            executar_erp(settings, state, logger)
            executar_portal(settings, state, logger)
            executar_email(settings, logger)
            logger.info("Fluxo completo 'tudo' finalizado com sucesso.")
            return 0
        print(f"Comando desconhecido: {comando}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        logger.warning("Execucao interrompida pelo usuario (KeyboardInterrupt).")
        return 130
    except Exception as exc:  
        logger.error("Falha ao executar comando '%s': %s", comando, exc)
        return 1


def _menu_interativo() -> int:
    opcoes = [
        ("1", "config", "Exibir configuracao carregada"),
        ("2", "lote", "Processar lotes de pagamento"),
        ("3", "desktop", "Lancar pagamentos aprovados no ERP desktop"),
        ("4", "catalogo", "Raspar catalogo de precos"),
        ("5", "faturas", "Ler faturas PDF e gerar relatorio Excel"),
        ("6", "erp", "Lancar faturas na API do ERP"),
        ("7", "portal", "Extrair pendencias e aprovar faturas no portal"),
        ("8", "email", "Enviar resumo da execucao por e-mail"),
        ("9", "tudo", "Executar tudo (lote, catalogo, faturas, erp, portal, email)"),
    ]
    mapa = {num: cmd for num, cmd, _ in opcoes}

    while True:
        print("\n=== ContaFacil BPO - Robo Contas a Pagar ===")
        for num, cmd, desc in opcoes:
            print(f"{num} - {cmd:<9} ({desc})")
        print("0 - Sair")

        try:
            escolha = input("Escolha uma opcao: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando menu.")
            return 0

        if escolha == "0":
            print("Saindo.")
            return 0

        comando = mapa.get(escolha)
        if comando is None:
            print("Opcao invalida. Tente novamente.")
            continue

        limpar = False
        if comando == "tudo":
            resp = input("Limpar estado antes de executar? [s/N]: ").strip().lower()
            limpar = resp in {"s", "sim"}

        codigo = _executar_comando(comando, limpar_estado=limpar)
        print(f"[Resultado] Comando '{comando}' finalizado com codigo {codigo}.")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Robo de Contas a Pagar - ContaFacil BPO"
    )
    parser.add_argument(
        "comando",
        nargs="?",
        choices=COMANDOS_DISPONIVEIS,
        help="Comando a executar; se omitido, abre o menu interativo.",
    )
    parser.add_argument(
        "--limpar-estado",
        action="store_true",
        help="Apaga estado/estado.json antes de executar o comando.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.comando is None:
        return _menu_interativo()
    return _executar_comando(args.comando, limpar_estado=args.limpar_estado)


if __name__ == "__main__":
    sys.exit(main())
