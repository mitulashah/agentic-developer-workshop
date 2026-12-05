import pytest

from workshop_lab.engine import Lab
from workshop_lab.store import Store
from workshop_lab.telemetry import Telemetry


@pytest.fixture
def lab(tmp_path):
    store = Store(tmp_path / "lab.sqlite")
    telemetry = Telemetry(tmp_path / "traces.jsonl")
    try:
        yield Lab(store, telemetry)
    finally:
        try:
            store.close()
        finally:
            telemetry.close()
