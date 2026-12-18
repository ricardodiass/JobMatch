# Segurança e privacidade

## Migração e backups locais

A ferramenta `scripts/migrate_sqlite_to_postgres.py` cria backups locais do SQLite e dos arquivos privados antes de importar. Os diretórios `migration-input/` e `migration-backups/` são ignorados pelo Git e pelo Docker build context, mas continuam contendo dados pessoais no host; mantenha permissões restritas (`0700` em diretórios e `0600` em arquivos) e armazene cópias adicionais em local criptografado. Não envie esses diretórios para repositórios, serviços de compartilhamento ou imagens de container.

## Dados pessoais

O currículo, o banco SQLite e os arquivos YAML derivados são dados pessoais. Por padrão, permanecem no dispositivo do usuário.

- Currículos enviados pelo formulário são armazenados em `data/private/resumes/`.
- O diretório `data/private/`, arquivos `.env`, bancos locais e `profile.yaml` estão no `.gitignore`.
- O nome original do currículo não é usado como nome físico; um identificador aleatório é gerado.
- O tamanho máximo do currículo é limitado por configuração.
- O formulário aceita apenas PDF e DOCX e valida assinatura/estrutura básica.
- O conteúdo do currículo é extraído localmente e não é enviado à API do GitHub.
- O YAML gerado pode conter dados de contato extraídos do currículo; não compartilhe nem versione esse arquivo.

## GitHub

- A integração consulta somente endpoints públicos da API REST oficial do GitHub.
- A consulta é iniciada somente após o usuário clicar em "Analisar perfil".
- Não é solicitado token para leitura de recursos públicos.
- O importador limita a listagem a 100 repositórios e a leitura de README a oito repositórios.
- Repositórios privados e forks são ignorados.
- O cabeçalho User-Agent identifica o JobMatch.
- O sistema trata a resposta de limite da API e interrompe a coleta quando o limite é atingido.
- Documentação: https://docs.github.com/en/rest/repos/contents e https://docs.github.com/en/rest/users/users

## Fontes de vagas

Antes de ativar qualquer coletor, documentar para cada fonte:
1. API, RSS ou HTML utilizado;
2. documentação oficial e termos de uso;
3. regras de `robots.txt`, quando aplicável;
4. limites, cache, intervalo e identificação por User-Agent;
5. atribuição e condições de exibição dos anúncios.

Não contornar login, CAPTCHA, bloqueios técnicos, paywalls ou limites de requisição.

## Agendamento automático

- A pesquisa automática começa desativada e exige ativação explícita no dashboard.
- Cada ciclo revalida aprovação do perfil, habilitação da fonte, Termos de Uso e robots.txt.
- A frequência de coleta automática da Jobicy nunca é inferior a uma hora; as palavras-chave são consultadas sequencialmente, com pausa entre consultas.
- O horário do último ciclo é persistido antes das chamadas externas para evitar repetição após reinício ou execução concorrente.
- O APScheduler roda dentro do processo FastAPI; a aplicação precisa permanecer aberta para executar ciclos.
- Pausar a automação impede novos ciclos. Uma consulta já iniciada pode terminar.
- A verificação automática de disponibilidade Jobicy é separada da pesquisa automática de anúncios, começa desativada e respeita um intervalo mínimo de 24 horas. Ela só consulta o endpoint de status depois de validar novamente a aprovação da fonte e a revisão de robots.txt para o caminho exato desse endpoint. A consulta manual bem-sucedida também reinicia esse intervalo.

## Proteção CSRF e autenticação de produção

- Todas as rotas de alteração (POST, PUT, PATCH e DELETE) exigem um token CSRF de dupla submissão: cookie `jobmatch_csrf` e campo oculto `csrf_token` no formulário. Clientes não baseados em formulário podem enviar `X-CSRF-Token`.
- O cookie usa `SameSite=Strict`, não define domínio e recebe o atributo `Secure` quando `CSRF_COOKIE_SECURE=true`. O valor é assinado com HMAC; em produção, `CSRF_SECRET_KEY` também é obrigatório.
- Quando o navegador envia o cabeçalho `Origin`, o host deve corresponder ao host da aplicação. Requisições sem Origin ainda exigem o token CSRF.
- O middleware limita o corpo que precisa inspecionar a 16 MiB e reproduz o corpo original para o FastAPI; isso inclui formulários multipart de currículo.
- Com `APP_ENV=production`, páginas e rotas privadas exigem HTTP Basic Auth. Somente `/health` e recursos estáticos ficam públicos. A inicialização falha se `AUTH_USERNAME`, `AUTH_PASSWORD` ou `CSRF_SECRET_KEY` estiverem vazios, ou se `CSRF_COOKIE_SECURE` não estiver ativo.
- Defina `AUTH_USERNAME`, `AUTH_PASSWORD` e `CSRF_SECRET_KEY` em variáveis de ambiente/segredos, nunca no Git. Use senha longa e exclusiva.
- Em publicação atrás de HTTPS, defina `CSRF_COOKIE_SECURE=true` e termine TLS em um proxy confiável. Não exponha o servidor Uvicorn diretamente à internet.
- HTTP Basic Auth não substitui HTTPS: sem TLS, credenciais e conteúdo trafegam sem criptografia.

Exemplo de configuração segura para ambiente HTTPS:

```dotenv
APP_ENV=production
AUTH_USERNAME=jobmatch-admin
AUTH_PASSWORD=<senha-longa-e-exclusiva>
CSRF_COOKIE_SECURE=true
CSRF_SECRET_KEY=<chave-aleatoria-exclusiva>
```

## Containers e PostgreSQL

O projeto inclui uma imagem Docker executada como usuário não-root e um Compose local com PostgreSQL. O perfil local publica a interface somente em `127.0.0.1:8000` e usa `APP_ENV=development`; não deve ser exposto na internet. O override `compose.production.yaml` ativa autenticação obrigatória e cookies Secure, pressupondo um proxy HTTPS confiável à frente do container. O app não publica a porta do PostgreSQL.

Os arquivos `.env.docker.example` e `.env.production.example` contêm apenas placeholders. Nunca versione `.env.docker` ou `.env.production`. Use senhas aleatórias hexadecimais para evitar caracteres que precisariam de codificação na URL de conexão.

## Escopo de execução

Esta versão é destinada a uso local, acessível por `127.0.0.1`. Não publicar ou expor a aplicação na internet sem implementar autenticação, proteção CSRF, gestão segura de segredos, controles de acesso e revisão de segurança.


## Revisão de fontes

- A inspeção de robots.txt utiliza URLs HTTPS do catálogo e exige mesma origem entre robots.txt e endpoint de coleta.
- Redirecionamentos, HTTP diferente de 200, timeout, erro de rede ou arquivo acima de 512 KB bloqueiam a fonte.
- A permissão é avaliada para o User-Agent configurado e para o caminho exato em `robots_target_url`, não apenas para a raiz do domínio.
- A ativação exige duas confirmações na interface: documentação oficial e Termos de Uso.
- A aprovação é vinculada ao caminho verificado e vence após 30 dias.
- Inspecionar novamente uma fonte a desabilita até uma nova aprovação.
- A verificação automatizada não substitui a revisão humana das condições legais, limites e exigências de atribuição.
