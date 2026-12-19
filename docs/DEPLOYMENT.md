# Docker, PostgreSQL e operação

## Ambiente local com Docker

O Compose local é para desenvolvimento/testes locais. A aplicação fica ligada somente em `127.0.0.1:8000`, usa `APP_ENV=development` e não exige Basic Auth. Não remova ou sobrescreva os diretórios de dados da instalação Python existente.

1. Instale Docker Engine e o plugin Docker Compose no Ubuntu.
2. Crie seu arquivo de ambiente local:

```bash
cd ~/projetos/JobMatch
cp .env.docker.example .env.docker
```

3. Edite `.env.docker` e defina um valor aleatório para `POSTGRES_PASSWORD`. Uma senha hexadecimal gerada localmente evita caracteres especiais na URL de conexão:

```bash
openssl rand -hex 32
```

4. Construa e inicie os serviços:

```bash
docker compose --env-file .env.docker up --build -d
docker compose --env-file .env.docker ps
docker compose --env-file .env.docker logs -f app
```

Acesse http://127.0.0.1:8000. O serviço PostgreSQL não publica uma porta no host; somente o container JobMatch consegue acessá-lo pela rede interna do Compose.

Para parar sem apagar volumes:

```bash
docker compose --env-file .env.docker down
```

**Não use `docker compose down -v` sem antes exportar e conferir os backups**: essa opção remove os volumes nomeados do banco e dos arquivos privados.

## Produção atrás de HTTPS

O arquivo `compose.production.yaml` é um override de segurança. Ele exige Basic Auth e `CSRF_COOKIE_SECURE=true`. Ele não cria certificados TLS nem um proxy reverso.

1. Copie o modelo de produção:

```bash
cp .env.production.example .env.production
```

2. Gere valores independentes para `POSTGRES_PASSWORD`, `AUTH_PASSWORD` e `CSRF_SECRET_KEY`. Não reutilize senhas nem coloque os valores reais no Git.
3. Configure um proxy reverso confiável (por exemplo, Nginx ou Caddy) para terminar TLS e encaminhar requisições HTTPS para `http://127.0.0.1:8000`. Preserve o cabeçalho `Host` original. Não exponha a porta 8000 diretamente à internet.
4. Inicie os serviços:

```bash
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml up --build -d
docker compose --env-file .env.production -f compose.yaml -f compose.production.yaml ps
```

O Compose mantém a porta do app ligada ao loopback, para que apenas um proxy no mesmo host possa alcançá-la. A autenticação Basic do JobMatch é uma camada adicional, não substitui TLS.

## Dados e migração

- Os volumes `jobmatch_postgres` e `jobmatch_private` mantêm o banco e os arquivos privados entre recriações de containers.
- Alembic aplica as revisões pendentes ao iniciar o app.
- O Compose cria um PostgreSQL novo. **Ele não importa automaticamente o SQLite nem os currículos da instalação local Python.** A migração assistida de registros SQLite e arquivos privados para volumes Docker é uma tarefa separada.
- Não exclua `data/jobmatch.db`, `data/private/` ou volumes Docker durante a atualização da instalação existente.

## Migração da instalação SQLite para Docker/PostgreSQL

A ferramenta `scripts/migrate_sqlite_to_postgres.py` transfere perfis, fontes e suas revisões, vagas, duplicatas, buscas, lotes, resultados de compatibilidade, verificações de disponibilidade, candidaturas, preferências de automação e arquivos de `data/private/`.

A ferramenta tem dois modos:

- Sem `--apply`: cria um snapshot temporário do SQLite, aplica Alembic somente nessa cópia, valida as relações, conta os registros e verifica se o destino aceita a migração. Não grava no PostgreSQL nem no volume privado.
- Com `--apply`: cria backups locais do SQLite e de todo o diretório privado, migra o schema do PostgreSQL com Alembic se necessário e transfere os registros dentro de uma transação. Os IDs dos registros são mantidos; referências para fontes já semeadas no PostgreSQL são remapeadas por nome. Os arquivos privados são instalados somente se o volume estiver vazio.

O PostgreSQL pode conter apenas o catálogo padrão de fontes e o registro singleton de configurações criado pelo primeiro start do container. Qualquer perfil, vaga, busca, candidatura ou outro dado de usuário já presente no destino faz a ferramenta interromper a operação. O volume privado também precisa estar vazio. O SQLite original nunca é alterado e os backups não são apagados automaticamente.

### Preparar uma cópia consistente da instalação local

1. Pare o Uvicorn local com `Ctrl+C`, para não receber novas alterações durante a preparação.
2. Crie uma pasta nova, que está ignorada pelo Git e pelo Docker:

```bash
cd ~/projetos/JobMatch
mkdir -m 700 migration-input migration-backups
mkdir -m 700 migration-input/private
```

3. Use o backup API do próprio SQLite para obter uma cópia consistente (também considera transações em WAL):

```bash
python -c 'import sqlite3; source=sqlite3.connect("file:data/jobmatch.db?mode=ro", uri=True); target=sqlite3.connect("migration-input/jobmatch.db"); source.backup(target); target.close(); source.close()'
```

4. Copie os arquivos privados e restrinja as permissões:

```bash
cp -a data/private/. migration-input/private/
chmod -R go-rwx migration-input migration-backups
```

A ferramenta preserva também os arquivos de currículo e YAML existentes em `data/private/`. Não use apenas `cp data/jobmatch.db` em uma aplicação ativa; faça primeiro a cópia consistente indicada acima.

### Preparar PostgreSQL e executar o plano

Crie `.env.docker` a partir de `.env.docker.example` e defina a senha PostgreSQL. Suba o banco, construa a imagem que contém a ferramenta e pare o serviço web:

```bash
docker compose --env-file .env.docker up -d db
docker compose --env-file .env.docker build app
docker compose --env-file .env.docker stop app
```

Execute primeiro o plano de validação. O comando abaixo usa a conexão PostgreSQL do Compose e monta a origem como somente leitura:

```bash
docker compose --env-file .env.docker run --rm --no-deps \
  -v "$PWD/migration-input:/migration-input:ro" \
  -v "$PWD/migration-backups:/migration-backups" \
  --entrypoint python app scripts/migrate_sqlite_to_postgres.py \
  --sqlite /migration-input/jobmatch.db \
  --private-dir /migration-input/private \
  --target-private-dir /app/data/private \
  --backup-dir /migration-backups
```

Leia os totais e confirme que o banco de destino e o volume privado são os corretos. Se o plano for aprovado, repita o mesmo comando acrescentando `--apply` no final. A migração cria um subdiretório exclusivo em `migration-backups/` contendo o SQLite original e uma cópia de `data/private/`.

Não interrompa o comando durante a importação. Em caso de erro, mantenha os backups, o SQLite original e o volume de destino para diagnóstico; não tente apagar arquivos parcialmente instalados sem antes verificar o relatório.

### Iniciar e conferir

Depois de uma conclusão bem-sucedida:

```bash
docker compose --env-file .env.docker up -d app
docker compose --env-file .env.docker logs -f app
```

Abra http://127.0.0.1:8000 e confira o perfil, vagas, candidaturas, histórico de buscas, fontes e currículos antes de considerar a mudança concluída.

**Não apague** `data/jobmatch.db`, `data/private/`, `migration-input/` nem `migration-backups/` após a primeira inicialização. Mantenha pelo menos o SQLite e o backup local até validar que o PostgreSQL está completo e que os currículos abrem corretamente. A execução Python local continua apontando para SQLite por padrão; depois de adotar Docker/PostgreSQL, use o app do Compose como ambiente principal para não criar dois históricos divergentes.

## Backups

Para criar uma cópia consistente do PostgreSQL e dos arquivos privados em um único diretório com permissões restritas, use o script:

```bash
sudo bash scripts/backup_docker.sh ./backups
```

O script usa o arquivo `.env.docker` por padrão; para produção, execute `sudo env JOBMATCH_ENV_FILE=.env.production bash scripts/backup_docker.sh ./backups`. Ele cria dumps independentes do banco e do volume privado, gera checksums SHA-256 e não apaga backups antigos. Os arquivos incluem currículos e dados pessoais: armazene-os em local criptografado e com acesso restrito. Teste a restauração periodicamente.

Exportar o banco manualmente:

```bash
docker compose --env-file .env.production exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > jobmatch-postgres.sql
```

Copiar os arquivos privados para uma pasta local protegida (contém currículos e dados pessoais):

```bash
docker compose --env-file .env.production cp app:/app/data/private ./jobmatch-private-backup
```

Armazene os backups em local criptografado e com acesso restrito. Teste a restauração periodicamente; um arquivo de backup que nunca foi restaurado não comprova recuperabilidade.

## Verificação de saúde

- `GET /health` verifica a vida do processo.
- `GET /ready` verifica a conexão com o banco e a revisão Alembic aplicada; é usado pelo healthcheck do Docker e não exige Basic Auth.
- Respostas incluem `nosniff`, proteção contra framing, política de referência e restrições de permissões; HSTS é enviado em produção HTTPS.
- O healthcheck PostgreSQL usa `pg_isready`; o app só inicia após o banco ficar saudável.
- Logs de app e banco vão para stdout/stderr e podem ser consultados com `docker compose logs`.
