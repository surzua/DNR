"""Indicadores económicos vigentes de Chile vía API pública mindicador.cl."""

import logging
from pathlib import Path
from typing import Any, Dict, Optional

import requests
import yaml

from src.ingestion.http_client import DEFAULT_HEADERS

logger = logging.getLogger("dnr.market_indicators")
MINDICADOR_API_URL = "https://mindicador.cl/api"


def _format_number(value: Any, decimals: int = 2) -> Optional[str]:
    if not isinstance(value, (int, float)):
        return None
    if decimals == 0:
        return f"{value:,.0f}".replace(",", ".")
    formatted = f"{value:,.{decimals}f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def fetch_market_indicators(
    config_path: str = "config/sources.yaml",
    timeout: int = 8,
) -> Optional[str]:
    """Obtiene un resumen factual de indicadores económicos chilenos (UF, Dólar, UTM, TPM, IPC).

    Degrada suavemente retornando ``None`` si está desactivado o si la API no responde.
    """
    try:
        raw_config: Dict[str, Any] = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        raw_config = {}

    cfg = raw_config.get("market_indicators", {})
    if isinstance(cfg, dict) and cfg.get("enabled", True) is False:
        return None

    try:
        response = requests.get(MINDICADOR_API_URL, headers=DEFAULT_HEADERS, timeout=timeout)
        if response.status_code != 200:
            logger.warning("mindicador.cl retornó HTTP %s; se continúa sin indicadores.", response.status_code)
            return None
        data = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("No se pudo consultar mindicador.cl (%s); se continúa sin indicadores.", exc)
        return None

    if not isinstance(data, dict):
        return None

    specs = [
        ("uf", "UF", "$", "", 2),
        ("dolar", "Dólar observado", "$", "", 2),
        ("utm", "UTM", "$", "", 0),
        ("tpm", "TPM", "", "%", 2),
        ("ipc", "IPC mensual", "", "%", 2),
        ("euro", "Euro", "$", "", 2),
        ("bitcoin", "Bitcoin", "US$", "", 0),
    ]
    parts = []
    for key, label, prefix, suffix, decimals in specs:
        entry = data.get(key)
        if isinstance(entry, dict) and "valor" in entry:
            val_str = _format_number(entry.get("valor"), decimals=decimals)
            if val_str:
                parts.append(f"{label}: {prefix}{val_str}{suffix}")

    if not parts:
        return None

    fecha = str(data.get("fecha", ""))[:10]
    date_note = f", fecha: {fecha}" if fecha else ""
    summary = " | ".join(parts) + f" (fuente: mindicador.cl{date_note})"
    logger.info("Indicadores económicos vigentes obtenidos: %s", summary)
    return summary
