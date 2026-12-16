# Segurança e privacidade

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
