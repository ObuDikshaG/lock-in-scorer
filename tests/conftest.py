import pytest

from lockin import create_app


@pytest.fixture()
def client():
    app = create_app({"TESTING": True})
    return app.test_client()
