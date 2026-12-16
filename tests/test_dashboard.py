from fastapi.testclient import TestClient

from jobmatch.main import app


def test_dashboard_page_renders() -> None:
    with TestClient(app) as client:
        response = client.get("/dashboard")

    assert response.status_code == 200
    assert "PAINEL DE OPORTUNIDADES" in response.text
    assert "DISPONIBILIDADE DA BUSCA" in response.text
    assert "Pesquisa manual" in response.text
    assert "Pesquisa automática" in response.text
    assert "Navegação principal" in response.text
    assert "Fontes de oportunidades" in response.text
    assert "AMBIENTE LOCAL" in response.text
    assert "O próximo passo" in response.text
    assert "radar está sendo preparado" in response.text
