def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_ready_returns_components(client):
    """Readiness returns 200 or 503 with a components dict.
    In test env Redis is unavailable so 503 is expected; verify the response
    shape and that DB + storage checks ran."""
    resp = client.get("/ready")
    assert resp.status_code in (200, 503)
    if resp.status_code == 200:
        body = resp.json()
        assert body["status"] == "ok"
        assert body["components"]["database"] == "ok"
        assert body["components"]["storage"] == "ok"
    else:
        detail = resp.json()["detail"]
        assert detail["components"]["database"] == "ok"
        assert detail["components"]["storage"] == "ok"
        assert detail["components"]["redis"] == "error"
