"""Configuracao de logs corporativos com rotacao e mascaramento LGPD."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Iterable

_EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-]{1,64})@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")


def mascarar_email(email: str) -> str:
    """Mascara um endereco de e-mail para conformidade LGPD em logs."""
    texto = (email or "").strip()
    if "@" not in texto:
        return texto
    usuario, dominio = texto.split("@", 1)
    if len(usuario) <= 2:
        prefixo = usuario[:1] + "***"
    else:
        prefixo = usuario[:2] + "***"
    return f"{prefixo}@{dominio}"


class LGPDMaskFilter(logging.Filter):
    """Filtro que oculta segredos e mascara e-mails nos registros de log."""

    def __init__(self, segredos: Iterable[str] = ()) -> None:
        super().__init__()
        self._segredos = tuple(s for s in segredos if s)

    def _higienizar(self, texto: str) -> str:
        resultado = texto
        for segredo in self._segredos:
            if segredo in resultado:
                resultado = resultado.replace(segredo, "****")
        return _EMAIL_RE.sub(lambda m: mascarar_email(m.group(0)), resultado)

    def filter(self, record: logging.LogRecord) -> bool:
        mensagem = record.getMessage()
        higienizada = self._higienizar(mensagem)
        if higienizada != mensagem:
            record.msg = higienizada
            record.args = ()
        return True


def configurar_logger(
    saida_dir: Path,
    segredos: Iterable[str] = (),
    nome: str = "robo",
    nivel: int = logging.INFO,
) -> logging.Logger:
    """Configura RotatingFileHandler (1 MB, 3 backups) e console para o robo."""
    logs_dir = saida_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    arquivo_log = logs_dir / "robo.log"

    logger = logging.getLogger(nome)
    logger.setLevel(nivel)
    logger.propagate = False

    # Evita duplicar handlers em chamadas repetidas no mesmo processo.
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    formato = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(threadName)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    filtro_lgpd = LGPDMaskFilter(segredos=segredos)

    file_handler = RotatingFileHandler(
        filename=arquivo_log,
        maxBytes=1_048_576,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(nivel)
    file_handler.setFormatter(formato)
    file_handler.addFilter(filtro_lgpd)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(nivel)
    console_handler.setFormatter(formato)
    console_handler.addFilter(filtro_lgpd)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    return logger
