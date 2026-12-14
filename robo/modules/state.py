"""Persistencia incremental de estado para idempotencia e retomada."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any


def _estado_vazio() -> dict[str, dict[str, Any]]:
    return {"erp": {}, "portal": {}, "desktop": {}}


class StateManager:
    """Gerencia leitura e gravacao atomica e thread-safe de estado.json."""

    def __init__(self, arquivo: Path) -> None:
        self.arquivo = arquivo
        self._lock = threading.Lock()
        self._dados: dict[str, dict[str, Any]] = self._carregar()

    def _carregar(self) -> dict[str, dict[str, Any]]:
        if not self.arquivo.exists():
            return _estado_vazio()
        try:
            with open(self.arquivo, "r", encoding="utf-8") as fh:
                bruto = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return _estado_vazio()
        if not isinstance(bruto, dict):
            return _estado_vazio()
        estado = _estado_vazio()
        for chave in estado:
            if isinstance(bruto.get(chave), dict):
                estado[chave] = dict(bruto[chave])
        return estado

    def _persistir_bloqueado(self) -> None:
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.arquivo.with_suffix(".json.tmp")
        with open(temporario, "w", encoding="utf-8") as fh:
            json.dump(self._dados, fh, ensure_ascii=False, indent=2)
        os.replace(temporario, self.arquivo)

    def limpar(self) -> None:
        """Apaga o estado persistido em disco e reinicia em memoria."""
        with self._lock:
            self._dados = _estado_vazio()
            if self.arquivo.exists():
                self.arquivo.unlink()

    def obter_erp(self, numero: str) -> dict[str, Any] | None:
        """Retorna registro salvo de lancamento no ERP, se ja concluido."""
        with self._lock:
            item = self._dados["erp"].get(numero)
            return dict(item) if isinstance(item, dict) else None

    def registrar_erp(self, numero: str, status: str, id_erp: str) -> None:
        """Grava imediatamente no estado um lancamento concluido na API do ERP."""
        with self._lock:
            self._dados["erp"][numero] = {"status": status, "id_erp": id_erp}
            self._persistir_bloqueado()

    def obter_portal(self, numero: str) -> dict[str, Any] | None:
        """Retorna aprovacao ja realizada no portal, se existir."""
        with self._lock:
            item = self._dados["portal"].get(numero)
            return dict(item) if isinstance(item, dict) else None

    def registrar_portal(
        self, numero: str, centro_custo: str, status: str, protocolo: str
    ) -> None:
        """Grava imediatamente no estado uma fatura processada no portal."""
        with self._lock:
            self._dados["portal"][numero] = {
                "centro_custo": centro_custo,
                "status": status,
                "protocolo": protocolo,
            }
            self._persistir_bloqueado()

    def desktop_ja_lancado(self, id_pagamento: str) -> bool:
        """Indica se um pagamento ja foi lancado no ERP desktop nesta base de estado."""
        with self._lock:
            return id_pagamento in self._dados["desktop"]

    def registrar_desktop(self, id_pagamento: str) -> None:
        """Grava imediatamente no estado um lancamento efetuado no ERP desktop."""
        with self._lock:
            self._dados["desktop"][id_pagamento] = {"status": "LANCADO"}
            self._persistir_bloqueado()
