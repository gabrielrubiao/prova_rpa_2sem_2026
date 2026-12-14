"""Carregamento tipado de configuracoes a partir de variaveis de ambiente e .env."""

from __future__ import annotations

import os
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

ROBO_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = ROBO_DIR.parent
SENSITIVE_FIELDS = frozenset({"PORTAL_SENHA", "API_ERP_TOKEN", "SMTP_SENHA"})


def _parse_bool(valor: str | bool, nome: str) -> bool:
    """Converte representacoes textuais de booleano para bool."""
    if isinstance(valor, bool):
        return valor
    normalizado = valor.strip().lower()
    if normalizado in {"true", "1", "sim", "s", "yes", "y", "on"}:
        return True
    if normalizado in {"false", "0", "nao", "não", "n", "no", "off", ""}:
        return False
    raise ValueError(f"Valor booleano invalido para {nome}: {valor!r}")


def _parse_int(valor: str | int, nome: str) -> int:
    """Converte texto para int com mensagem descritiva em erro."""
    try:
        return int(str(valor).strip())
    except ValueError as exc:
        raise ValueError(f"Valor inteiro invalido para {nome}: {valor!r}") from exc


def _parse_float(valor: str | float, nome: str) -> float:
    """Converte texto para float aceitando virgula ou ponto decimal."""
    texto = str(valor).strip().replace(",", ".")
    try:
        return float(texto)
    except ValueError as exc:
        raise ValueError(f"Valor decimal invalido para {nome}: {valor!r}") from exc


def _resolve_path(valor: str | Path, base: Path) -> Path:
    """Resolve um caminho relativo a partir da pasta base do robo."""
    caminho = Path(valor)
    if caminho.is_absolute():
        return caminho
    return (base / caminho).resolve()


@dataclass(frozen=True)
class Settings:
    """Configuracoes tipadas do robo de Contas a Pagar."""

    BOT_NAME: str
    SEU_RA: str
    MODO_PRODUCAO: bool
    MAX_RETRIES: int
    TIMEOUT_SEGUNDOS: float
    ERP_WORKERS: int
    PYAUTOGUI_PAUSE: float
    SELENIUM_HEADLESS: bool
    LIMITE_ALCADA: float
    LIMITE_MARKETING: float
    PORTAL_URL: str
    PORTAL_USUARIO: str
    PORTAL_SENHA: str
    CATALOGO_URL: str
    API_COTACAO_BASE_URL: str
    API_ERP_URL: str
    API_ERP_TOKEN: str
    SMTP_HOST: str
    SMTP_PORT: int
    SMTP_USAR_TLS: bool
    SMTP_USUARIO: str
    SMTP_SENHA: str
    EMAIL_REMETENTE: str
    EMAIL_DESTINATARIO: str
    DADOS_DIR: Path
    SAIDA_DIR: Path
    ESTADO_ARQUIVO: Path

    @property
    def segredos(self) -> tuple[str, ...]:
        """Retorna valores nao vazios que devem ser ocultados em logs."""
        valores = [getattr(self, campo) for campo in SENSITIVE_FIELDS]
        return tuple(str(v) for v in valores if v)

    @property
    def user_agent(self) -> str:
        """User-Agent identificador do robo para requisicoes HTTP."""
        return f"ContaFacilBot/1.0 (RA {self.SEU_RA})"


def _env_or_default(nome: str, padrao: str) -> str:
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    return valor


def carregar_configuracoes(env_path: Path | None = None) -> Settings:
    """Carrega .env (sem sobrescrever envvars ja definidas) e devolve Settings tipado."""
    caminho_env = env_path or (ROBO_DIR / ".env")
    if caminho_env.exists():
        load_dotenv(dotenv_path=caminho_env, override=False)

    max_retries = max(1, _parse_int(_env_or_default("MAX_RETRIES", "5"), "MAX_RETRIES"))
    erp_workers = max(2, _parse_int(_env_or_default("ERP_WORKERS", "3"), "ERP_WORKERS"))

    return Settings(
        BOT_NAME=_env_or_default("BOT_NAME", "RoboContasAPagar").strip(),
        SEU_RA=_env_or_default("SEU_RA", "2026001").strip(),
        MODO_PRODUCAO=_parse_bool(_env_or_default("MODO_PRODUCAO", "false"), "MODO_PRODUCAO"),
        MAX_RETRIES=max_retries,
        TIMEOUT_SEGUNDOS=_parse_float(
            _env_or_default("TIMEOUT_SEGUNDOS", "10.0"), "TIMEOUT_SEGUNDOS"
        ),
        ERP_WORKERS=erp_workers,
        PYAUTOGUI_PAUSE=_parse_float(
            _env_or_default("PYAUTOGUI_PAUSE", "0.15"), "PYAUTOGUI_PAUSE"
        ),
        SELENIUM_HEADLESS=_parse_bool(
            _env_or_default("SELENIUM_HEADLESS", "true"), "SELENIUM_HEADLESS"
        ),
        LIMITE_ALCADA=_parse_float(
            _env_or_default("LIMITE_ALCADA", "10000.00"), "LIMITE_ALCADA"
        ),
        LIMITE_MARKETING=_parse_float(
            _env_or_default("LIMITE_MARKETING", "5000.00"), "LIMITE_MARKETING"
        ),
        PORTAL_URL=_env_or_default(
            "PORTAL_URL", "http://localhost:8000/portal/login.html"
        ).strip(),
        PORTAL_USUARIO=_env_or_default("PORTAL_USUARIO", "").strip(),
        PORTAL_SENHA=_env_or_default("PORTAL_SENHA", "").strip(),
        CATALOGO_URL=_env_or_default(
            "CATALOGO_URL", "http://localhost:8000/catalogo/"
        ).strip(),
        API_COTACAO_BASE_URL=_env_or_default(
            "API_COTACAO_BASE_URL", "http://localhost:8000/api/cotacao"
        )
        .strip()
        .rstrip("/"),
        API_ERP_URL=_env_or_default(
            "API_ERP_URL", "http://localhost:8000/api/erp/lancamentos"
        ).strip(),
        API_ERP_TOKEN=_env_or_default("API_ERP_TOKEN", "").strip(),
        SMTP_HOST=_env_or_default("SMTP_HOST", "localhost").strip(),
        SMTP_PORT=_parse_int(_env_or_default("SMTP_PORT", "1025"), "SMTP_PORT"),
        SMTP_USAR_TLS=_parse_bool(_env_or_default("SMTP_USAR_TLS", "false"), "SMTP_USAR_TLS"),
        SMTP_USUARIO=_env_or_default("SMTP_USUARIO", "").strip(),
        SMTP_SENHA=_env_or_default("SMTP_SENHA", "").strip(),
        EMAIL_REMETENTE=_env_or_default(
            "EMAIL_REMETENTE", "robo.contas@contafacil.local"
        ).strip(),
        EMAIL_DESTINATARIO=_env_or_default(
            "EMAIL_DESTINATARIO", "gestor.financeiro@contafacil.local"
        ).strip(),
        DADOS_DIR=_resolve_path(_env_or_default("DADOS_DIR", "../dados"), ROBO_DIR),
        SAIDA_DIR=_resolve_path(_env_or_default("SAIDA_DIR", "saida"), ROBO_DIR),
        ESTADO_ARQUIVO=_resolve_path(
            _env_or_default("ESTADO_ARQUIVO", "estado/estado.json"), ROBO_DIR
        ),
    )


def formatar_valor_config(nome: str, valor: Any) -> str:
    """Formata um item de configuracao mascarando senhas e tokens."""
    if nome in SENSITIVE_FIELDS:
        return "****"
    return repr(valor)


def imprimir_configuracoes(settings: Settings) -> list[str]:
    """Gera e imprime as configuracoes com respectivos type() e segredos mascarados."""
    linhas: list[str] = ["=== Configuracoes Carregadas ==="]
    for campo in fields(settings):
        valor = getattr(settings, campo.name)
        exibicao = formatar_valor_config(campo.name, valor)
        linha = f"{campo.name} = {exibicao} | {type(valor)}"
        linhas.append(linha)
        print(linha)
    return linhas
