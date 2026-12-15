# Segurança e privacidade

## Dados pessoais

O currículo, o banco SQLite e outros dados derivados são dados pessoais. Por padrão, devem permanecer no dispositivo do usuário.

- Arquivos enviados pelo formulário são armazenados em data/private/resumes/.
- O diretório data/private/, arquivos .env, bancos locais e profile.yaml estão no .gitignore.
- O nome original do currículo não é usado como nome físico do arquivo; um identificador aleatório é gerado.
- O tamanho máximo do currículo é limitado por configuração.
- O formulário aceita apenas PDF e DOCX e verifica a assinatura/estrutura básica do arquivo.
- Nesta etapa, o conteúdo do currículo não é enviado a APIs ou serviços externos.

## GitHub

A futura importação consultará somente dados públicos via API oficial do GitHub. Não será solicitado token para repositórios públicos no fluxo inicial. Nunca armazenar tokens no código ou no repositório.

## Fontes de vagas

Antes de ativar qualquer coletor, documentar para cada fonte:
1. API, RSS ou HTML utilizado;
2. documentação oficial e termos de uso;
3. regras de robots.txt, quando aplicável;
4. limites, cache, intervalo e identificação por User-Agent;
5. atribuição e condições de exibição dos anúncios.

Não contornar login, CAPTCHA, bloqueios técnicos, paywalls ou limites de requisição.

## Escopo de execução

Esta versão é destinada a uso local, acessível por 127.0.0.1. Não publicar ou expor a aplicação na internet sem implementar autenticação, proteção CSRF, gestão segura de segredos, controles de acesso e revisão de segurança.
