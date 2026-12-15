# JobMatch

Aplicação local para importar um perfil profissional, encontrar oportunidades de trabalho em fontes autorizadas e comparar requisitos de vagas com evidências do currículo e do GitHub.

> A pontuação representa compatibilidade entre perfil e vaga. Não representa probabilidade de contratação.

## Status

**Fundação do MVP — em desenvolvimento.** Esta primeira base contém a aplicação web, o formulário de perfil, o armazenamento local e testes iniciais. A extração de currículo, a importação do GitHub e os coletores de vagas serão adicionados em etapas separadas, depois da validação das fontes e das regras de uso.

## Requisitos

- Python 3.12
- Git

## Executar localmente

```bash
git clone https://github.com/ricardodiass/JobMatch.git
cd JobMatch

python3.12 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip
pip install -e ".[dev]"

uvicorn jobmatch.main:app --reload
```

Abra http://127.0.0.1:8000.

## Testes e qualidade

```bash
pytest -q
ruff check .
```

## Privacidade

- Currículos, banco SQLite, perfil gerado e arquivos de configuração locais não devem ser enviados ao Git.
- O processamento de arquivos será local por padrão.
- Nenhum conteúdo do currículo será enviado a serviços externos sem autorização explícita.
- Fontes de vagas só serão ativadas após revisão de documentação oficial, termos de uso e `robots.txt`.
- O sistema não tentará contornar autenticação, CAPTCHA, bloqueios ou limites de acesso.

Consulte [docs/SECURITY.md](docs/SECURITY.md) e [docs/ROADMAP.md](docs/ROADMAP.md).

## Estrutura

```text
src/jobmatch/      aplicação Python
templates/         interface Jinja2
static/            CSS e recursos do frontend
tests/             testes automatizados
docs/              decisões, segurança e planejamento
data/private/      dados locais ignorados pelo Git
```

## Licença

Ainda não definida.
