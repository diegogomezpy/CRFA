"""FastAPI application layer for the BCP data platform.

Serves the cleaned observed curve data (list / latest / history / metadata, JSON
and CSV) and exposes the ingestion trigger. No pricing or analytics — those live
in the consuming application.
"""
