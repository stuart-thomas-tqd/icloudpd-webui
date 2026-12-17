from pathlib import Path
import tempfile

import pytest

from app.config_store import ConfigStore


@pytest.fixture
def config_store(tmp_path: Path) -> ConfigStore:
    return ConfigStore(
        path=tmp_path / "settings.json",
        key_path=tmp_path / ".secret.key",
    )
