"""Opt-in hosted LangSmith tracing, configured from the project's .env file."""

import os

from dotenv import load_dotenv

from forge.desk import ROOT


def load_env(path=ROOT / ".env"):
    """Read .env without replacing variables already set in the shell."""
    load_dotenv(path, override=False)


def enabled():
    """Tracing needs both an explicit switch and a key."""
    switch = os.getenv("FORGEFLOW_TRACING", "").strip().lower() == "true"
    return switch and bool(os.getenv("LANGSMITH_API_KEY"))
