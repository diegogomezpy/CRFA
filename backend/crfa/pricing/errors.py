"""Shared bilingual pricing errors.

Every pricing failure carries English and Spanish messages so the API can return
the ``{"error_en", "error_es"}`` contract (api/endpoints.md) unchanged.
"""

from __future__ import annotations


class PricingError(Exception):
    """Base pricing error with English/Spanish messages and a machine code."""

    def __init__(self, error_en: str, error_es: str, code: str):
        super().__init__(error_en)
        self.error_en = error_en
        self.error_es = error_es
        self.code = code
