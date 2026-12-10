from fastapi.testclient import TestClient

from apps.api.main import app


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers.get("X-Request-ID")


def test_readiness_and_lifespan_state() -> None:
    with TestClient(app) as client:
        assert hasattr(app.state, "settings")
        assert hasattr(app.state, "engine")

        response = client.get("/api/ready", headers={"X-Request-ID": "req-probe-1"})

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}
    assert response.headers.get("X-Request-ID") == "req-probe-1"
