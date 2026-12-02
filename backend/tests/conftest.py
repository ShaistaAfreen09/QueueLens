import os

os.environ["QUEUELENS_MODE"] = "DEMO"
os.environ["QUEUELENS_DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def api_client():
    from app.db import Base, engine
    from app.main import app

    Base.metadata.drop_all(bind=engine)
    with TestClient(app) as client:
        yield client
    Base.metadata.drop_all(bind=engine)
