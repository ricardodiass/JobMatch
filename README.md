# JobMatch

Aplicação local em Python para importar um perfil profissional, encontrar oportunidades em fontes autorizadas e comparar os requisitos de cada vaga com evidências do currículo e do GitHub.

> A pontuação representa compatibilidade entre perfil e vaga. Não representa probabilidade de contratação.

## Status

**MVP em desenvolvimento.** O fluxo inicial de cadastro, extração local de currículo, importação de dados públicos do GitHub e revisão do perfil já está implementado. A coleta de vagas e o motor de compatibilidade ainda serão desenvolvidos após a validação das fontes.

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
cp .env.example .env

uvicorn jobmatch.main:app --reload
```

Abra http://127.0.0.1:8000.

## Fluxo atual

1. Preencha o formulário e envie o currículo PDF ou DOCX.
2. Salve o cadastro.
3. Clique em **Analisar perfil agora**.
4. O texto do currículo é extraído localmente.
5. O JobMatch consulta dados públicos do GitHub pela API REST oficial.
6. O sistema cria um rascunho YAML com origem das evidências.
7. Revise e edite o YAML na interface e clique em **Aprovar perfil**.

A importação pública do GitHub consulta até 100 repositórios do usuário e lê README de até oito repositórios próprios (não forks). O projeto não solicita token GitHub no fluxo público inicial.

## Testes e qualidade

```bash
pytest -q
ruff check .
```

## Privacidade e limites

- Currículos, banco SQLite, YAML gerado e arquivos de configuração locais não devem ser enviados ao Git.
- O currículo é processado localmente; seu conteúdo não é enviado ao GitHub.
- A consulta do GitHub ocorre somente quando o usuário aciona a análise e usa endpoints de dados públicos.
- PDFs digitalizados sem camada de texto são identificados; OCR ainda não está habilitado.
- Nenhum coletor de vagas será ativado antes de revisar documentação oficial, termos de uso e `robots.txt` da fonte.
- O sistema não tentará contornar autenticação, CAPTCHA, bloqueios técnicos ou limites de requisição.

Consulte [docs/SECURITY.md](docs/SECURITY.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) e [docs/ROADMAP.md](docs/ROADMAP.md).

## Estrutura

```text
src/jobmatch/      aplicação Python e serviços
templates/         interface Jinja2
static/            CSS e recursos do frontend
tests/             testes automatizados
docs/              arquitetura, segurança e roadmap
data/private/      dados locais ignorados pelo Git
```

## Licença

Ainda não definida.
