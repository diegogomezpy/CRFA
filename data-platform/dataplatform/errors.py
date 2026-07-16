"""Bilingual platform errors.

Every failure carries English and Spanish messages so the serving API returns
the ``{"error_en", "error_es"}`` contract with the right HTTP status. This is a
neutral, self-contained error type (the data platform has no pricing layer).
"""

from __future__ import annotations


class DataError(Exception):
    """Serving/validation error with English/Spanish messages and a machine code."""

    def __init__(self, error_en: str, error_es: str, code: str):
        super().__init__(error_en)
        self.error_en = error_en
        self.error_es = error_es
        self.code = code
