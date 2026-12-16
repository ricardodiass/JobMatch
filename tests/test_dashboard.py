from fastapi.testclient import TestClient

from jobmatch.main import app


def test_dashboard_page_renders() -> None:
    with TestClient(app) as client:
        response = client.get("/dashboard")

    assert response.status_code == 200
    assert "Encontre o que combina" in response.text
    assert "Oportunidades compatíveis" in response.text
    assert "Pesquisa manual" in response.text
    assert "Pesquisa automática" in response.text
    assert "Navegação principal" in response.text
    assert "De onde vêm" in response.text
    assert "AMBIENTE LOCAL" in response.text
    assert 'id="app-sidebar"' in response.text
    assert "data-match-search" in response.text
    assert 'id="match-search"' in response.text
    assert "⌘" in response.text
    assert "Ainda não há oportunidades para comparar" in response.text
