import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def mod():
    """Os scripts começam com número, então são importados pelo nome do arquivo."""
    return lambda nome: importlib.import_module(nome)
