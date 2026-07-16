"""BCP data platform — acquire, clean, and serve observed fixed-income source data.

A self-contained package: scrapers (``ingestion/``), storage (``db/``), data-quality
cleaning (``data_quality.py``), and a FastAPI serving API (``api/``). It serves the
observed source curves only; it does not derive or impute curves.
"""

__version__ = "0.1.0"
