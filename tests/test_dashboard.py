from fastapi.testclient import TestClient

from jobmatch.main import app


def test_dashboard_page_renders() -> None:
    with TestClient(app) as client:
        response = client.get("/dashboard")

    assert response.status_code == 200
    assert "PAINEL DE OPORTUNIDADES" in response.text
    assert "Pesquisa manual e automática" in response.text
    assert "Estado de conformidade" in response.text
    assert "Navegação principal" in response.text
    assert "Fontes de oportunidades" in response.text
    assert "Aplicação local" in response.text
