"""Fixture comuni dei test."""

from __future__ import annotations

from pathlib import Path

import pytest

import custom_components

# La libreria di prova importa già la sua cartella custom_components: le si affianca quella del repo
custom_components.__path__.insert(0, str(Path(__file__).resolve().parent.parent / "custom_components"))


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Carica le integrazioni da custom_components."""
    yield
