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

## Backups

Exportar o banco:

```bash
docker compose --env-file .env.production exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > jobmatch-postgres.sql
```

Copiar os arquivos privados para uma pasta local protegida (contém currículos e dados pessoais):

```bash
docker compose --env-file .env.production cp app:/app/data/private ./jobmatch-private-backup
```

Armazene os backups em local criptografado e com acesso restrito. Teste a restauração periodicamente; um arquivo de backup que nunca foi restaurado não comprova recuperabilidade.

## Verificação de saúde

- `GET /health` retorna o estado básico da aplicação e permanece sem Basic Auth para healthchecks.
- O healthcheck do Docker consulta a aplicação dentro do container.
- O healthcheck PostgreSQL usa `pg_isready`; o app só inicia após o banco ficar saudável.
- Logs de app e banco vão para stdout/stderr e podem ser consultados com `docker compose logs`.
