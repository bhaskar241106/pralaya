"""Outgoing HTTP connections."""

import ssl
from functools import lru_cache
from typing import Any

import httpx


@lru_cache(maxsize=1)
def _certificates() -> ssl.SSLContext:
    return httpx.create_ssl_context()


def http_client(**options: Any) -> httpx.AsyncClient:
    """An httpx client that reuses the loaded certificates.

    Loading them takes about 0.2 s on Windows and holds up every other request meanwhile.
    """
    return httpx.AsyncClient(verify=_certificates(), **options)
