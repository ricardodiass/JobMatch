# JobMatch

Aplicação local em Python para importar um perfil profissional, consultar fontes de vagas autorizadas e comparar requisitos com evidências do currículo e do GitHub.

> A pontuação representa compatibilidade entre perfil e vaga. Não representa probabilidade de contratação.

## Status

**MVP em evolução.** Cadastro e aprovação do perfil, importação local de currículo, consulta de dados públicos do GitHub, matching explicável v3, busca manual e pesquisa automática agendada pela Jobicy estão implementados. O matching considera cobertura dos dados, mantém histórico de mudanças relevantes nas notas e não pontua como atendidos critérios que a vaga não informou. Cada execução registra exatamente os anúncios encontrados; ausências só são sinalizadas em buscas completas com os mesmos filtros e nunca encerram vagas automaticamente. A paginação Jobicy continua entre ciclos agendados por cursor persistido. O painel oferece paginação, ordenação e sugestões locais de competências a desenvolver. O acompanhamento de candidaturas permite prioridade alta, normal ou baixa. A coleta continua bloqueada por padrão: cada fonte precisa passar pela checagem de documentação, Termos de Uso e robots.txt; somente fontes explicitamente autorizadas podem ser agendadas.

## Requisitos

- Python 3.12
- Git
- Alembic (instalado pelas dependências do projeto)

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

Abra http://127.0.0.1:8000. A interface usa uma navegação única para acessar o perfil, o painel de oportunidades e a gestão das fontes. Acesse http://127.0.0.1:8000/dashboard para o painel e http://127.0.0.1:8000/sources para revisar as integrações candidatas.

## Fluxo de perfil

1. Preencha o formulário e envie o currículo PDF ou DOCX.
2. Salve o cadastro.
3. Clique em **Analisar perfil agora**.
4. O currículo é extraído localmente.
5. O JobMatch consulta dados públicos do GitHub pela API REST oficial.
6. O sistema cria um rascunho YAML com origem das evidências.
7. Revise e edite o YAML na interface e clique em **Aprovar perfil**.

A importação pública do GitHub consulta até 100 repositórios e lê README de até oito repositórios próprios (não forks). Não é solicitado token GitHub no fluxo inicial.

## Compatibilidade

O motor independente calcula notas de 0–100 para tecnologias, atividades, nível, localização/modalidade e formação. Os pesos e fatores de evidência estão em `config/matching.yaml`. Competências identificadas como linguagem principal de repositório recebem peso maior que referências em README e competências somente declaradas no currículo.

O resultado apresenta notas por critério, tecnologias atendidas/faltantes e palavras-chave de atividades coincidentes. A porcentagem mede compatibilidade, não chance de contratação.

## Acompanhamento de candidaturas

Na visão geral, salve uma oportunidade em **Minha jornada**. Em `/applications`, atualize o estágio (interessado, preparando candidatura, candidatado, entrevista, oferta, não selecionado ou desistiu) e registre observações privadas. O sistema mantém a primeira data em que a candidatura é marcada como enviada e não rebaixa o estágio ao salvar novamente uma vaga já acompanhada.

## Painel

Acesse http://127.0.0.1:8000/dashboard para ver o painel de oportunidades. Quando existirem vagas armazenadas e classificadas, ele exibirá as melhores compatibilidades, requisitos faltantes, links de candidatura, fonte e sinais públicos documentados de recrutamento.

A ação de recálculo usa apenas o perfil aprovado em `data/private/profile.yaml` e as vagas existentes no SQLite. Ela não executa chamadas externas nem busca novas vagas.

As fontes candidatas são carregadas inicialmente como **desativadas**. A tela `/sources` permite verificar o robots.txt do endpoint exato no seu ambiente e exige confirmação manual da leitura da documentação e dos Termos de Uso antes de habilitar uma fonte. Depois de aprovar e habilitar a Jobicy, o dashboard permite buscas manuais e também a verificação manual de disponibilidade em lote por `/api/jobs/status`, após uma checagem independente de robots.txt para esse caminho.

A pesquisa automática é controlada no próprio dashboard e começa **desativada**. Depois de aprovar o perfil e habilitar a Jobicy, escolha de uma a seis palavras-chave e ative a automação. O APScheduler verifica a configuração a cada minuto, mas executa no máximo um ciclo automático por hora. Cada ciclo consulta os termos sequencialmente, até duas páginas por termo, registra cada execução como `scheduled` e mantém o histórico no SQLite. A automação só roda enquanto a aplicação estiver aberta; pode ser pausada a qualquer momento. Não há vagas fictícias ou resultados simulados.

A verificação automática de disponibilidade é independente e também começa **desativada**. Depois de habilitar a fonte Jobicy e aprovar em separado o caminho do endpoint de status no `robots.txt`, ative a verificação diária no mesmo painel. Ela roda no máximo uma vez a cada 24 horas; uma verificação manual bem-sucedida atualiza o mesmo horário e evita uma segunda chamada automática no mesmo período. Essa automação também só executa enquanto a aplicação estiver aberta.

## Fontes e conformidade

As fontes estão documentadas em [docs/SOURCES.md](docs/SOURCES.md) e em `config/sources.yaml`. Nenhum coletor é executado por padrão.

- Arbeitnow: API JSON pública, principalmente vagas europeias; uso pessoal não comercial e buscas manuais.
- Empregando Brasil: feed XML oficial, consulta manual, crédito e link original preservados.
- Himalayas: API JSON pública de vagas remotas; consulta manual, atribuição visível e sem redistribuição a outros agregadores.
- Huork: API JSON pública, vagas no Brasil e Portugal; consulta manual.
- Jobicy: API JSON pública, buscas manuais e automáticas; a automação respeita o limite de uma sincronização por hora.
- Remote OK: feed JSON público, consulta manual.
- We Work Remotely: RSS público da categoria DevOps/Sysadmin, consulta manual.
- CIEE: Vitrine Pública disponível em portal externo. A importação automatizada não está disponível sem uma API/feed e autorização próprios.

As sete fontes com adaptadores permanecem desativadas até a aprovação local da documentação, dos Termos de Uso e do caminho exato no `robots.txt`. O código usa uma política fail-closed e exige revisão recente, habilitação explícita e atribuição adequada. Somente a Jobicy está autorizada para pesquisa automática; as novas fontes são exclusivamente manuais.

## Sinais de recrutamento

O sistema separa disponibilidade da vaga e evidência pública ligada a recrutadores. Um anúncio recente não prova que alguém está acompanhando as candidaturas. O sistema não chamará um recrutador de "ativo" sem sinal público recente com evidência, URL e data de verificação. Mesmo esse estado é exibido como **sinal público recente**, não como confirmação de resposta.

O esquema do banco é versionado pelo Alembic. Na inicialização, o JobMatch aplica automaticamente as migrações pendentes antes de inserir fontes padrão. Bancos SQLite existentes são adotados sem apagar seus dados; não remova `data/jobmatch.db` durante a atualização.

## Docker e PostgreSQL

Para subir um ambiente local isolado com PostgreSQL e Docker, consulte [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). O Compose local mantém a aplicação em `127.0.0.1:8000`; ele cria volumes separados para o banco e os arquivos privados.

A execução Docker começa com um banco PostgreSQL vazio. Ela não importa automaticamente o SQLite nem os currículos da instalação local. Para transferir os dados com backup, plano de validação e preservação dos IDs, siga a seção **Migração da instalação SQLite para Docker/PostgreSQL** em [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md). Não apague `data/jobmatch.db`, `data/private/` ou os backups durante a transição.

## Testes e qualidade

```bash
pytest -q --cov=jobmatch --cov-report=term-missing
ruff check .
```

O CI aplica um limite mínimo de 75% de cobertura de linhas, executa `pip-audit` e recebe atualizações semanais de dependências via Dependabot. O relatório de cobertura também é gerado em XML para uso posterior em análise de tendências.

## Segurança de ambiente

O uso local padrão mantém `APP_ENV=development`. Para produção, defina `APP_ENV=production`, `AUTH_USERNAME`, `AUTH_PASSWORD`, `CSRF_SECRET_KEY` e `CSRF_COOKIE_SECURE=true`; a aplicação não inicia sem essas configurações. As rotas de alteração usam tokens CSRF assinados em todos os formulários. Não exponha Uvicorn diretamente à internet nem use HTTP Basic Auth sem TLS.

## Privacidade e limites

- Currículos, banco SQLite, YAML gerado e arquivos de configuração locais não devem ser enviados ao Git.
- O currículo é processado localmente; seu conteúdo não é enviado ao GitHub.
- A consulta do GitHub ocorre somente após ação explícita do usuário e usa endpoints públicos.
- PDFs digitalizados sem camada de texto são identificados; OCR ainda não está habilitado.
- Não contornar autenticação, CAPTCHA, bloqueios técnicos ou limites.
- A aplicação é local. Não a exponha na internet sem autenticação, proteção CSRF e revisão de segurança.

Consulte [docs/SECURITY.md](docs/SECURITY.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/MATCHING.md](docs/MATCHING.md) e [docs/ROADMAP.md](docs/ROADMAP.md).

## Estrutura

```text
config/            pesos do motor e fontes candidatas
src/jobmatch/      aplicação, importadores e serviços de domínio
templates/         interface Jinja2
static/            CSS e recursos do frontend
tests/             testes automatizados
docs/              arquitetura, segurança, fontes e regras de compatibilidade
data/private/      dados locais ignorados pelo Git
```

## Licença

Ainda não definida.
