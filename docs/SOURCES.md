# Avaliação de fontes de vagas

Esta matriz separa disponibilidade técnica de autorização de coleta. Nenhuma candidata é ativada por padrão.

| Fonte | Método | Avaliação atual | Risco |
|---|---|---|---|
| Jobicy | API REST oficial | Adaptador, busca manual e pesquisa automática implementados. API pública sem chave; exige atribuição, link Jobicy, cache e no máximo uma sincronização automática por hora. `robots.txt` ainda requer verificação no ambiente do usuário. | Médio |
| Adzuna | API REST oficial | Adaptador e busca manual implementados. Busca pessoal aparece como uso permitido; exige `app_id`, `app_key`, respeito ao plano/limites e atribuição visível. `robots.txt` do endpoint brasileiro ainda precisa ser revisado no ambiente do usuário. | Médio |
| Greenhouse | API pública por empresa | Adaptador e busca manual implementados. Consulta somente quadros públicos informados por token; não é uma busca global. `robots.txt` do endpoint e os termos aplicáveis ainda precisam de revisão manual. | Médio |
| Remote OK | API JSON | Adaptador e busca manual implementados. Feed público sem chave; exige link para o anúncio original e crédito visível. O endpoint exato ainda precisa de revisão local de robots.txt. | Médio |
| We Work Remotely | RSS público | Adaptador e busca manual implementados para a categoria DevOps e Sysadmin. A documentação oficial permite uso do feed com atribuição dos links à WWR; consulta limitada ao RSS e resumo curto, sem buscar páginas de anúncios. Revisão local do endpoint e dos termos pendente. | Médio |
| Remotive | API/RSS | O robots.txt atual desautoriza rotas de API e feeds. Não coletar nessas rotas, mesmo que a documentação da API descreva uso por desenvolvedores. | Alto |

## Jobicy

- Documentação e regras de API/Fair Use: https://jobicy.com/jobs-rss-feed
- Método: API REST pública JSON, `GET https://jobicy.com/api/jobs`, sem chave para o endpoint público.
- A API oferece até 100 vagas por página, cursor de paginação e filtros `geo`, `industry`, `tag`, `level`, `type`, `employer` e `order`. O adaptador implementa os filtros documentados e limita a busca manual a três páginas por execução.
- A janela pública contém anúncios publicados nos últimos sete dias, com atraso de publicação de três horas. A ausência da vaga em uma execução posterior não prova encerramento.
- O uso em aplicativos e experiências próprias é permitido sem acordo separado para integrações normais. É obrigatório creditar Jobicy, preservar o link da vaga no Jobicy e não apresentar anúncios como se fossem próprios.
- O serviço permite armazenar e processar os dados, recomenda cache e limita novas sincronizações automáticas a uma por hora. O limite da API é 30 requisições por segundo por IP; seguir `Retry-After` em 429 e aguardar ao menos um segundo entre páginas do cursor.
- O endpoint público retorna link de anúncio Jobicy. O link ATS direto é fornecido pelo endpoint comercial opcional e pode custar USD 0,01 por vaga com link disponível.
- A documentação também oferece endpoints de consulta de disponibilidade (por lote de IDs) e taxonomias. Eles não fazem parte da coleta implementada nem da URL atualmente aprovada no `robots_target_url`.
- Decisão: adaptador e busca manual prontos, mas a fonte continua desativada até verificar diretamente o `robots.txt` de `jobicy.com` e registrar a revisão.

## Implementação das integrações

Os adaptadores de Adzuna, Greenhouse, Remote OK e We Work Remotely estão disponíveis para **busca manual**. A fonte só aparece no seletor da busca depois de passar pela revisão de `robots.txt` e pela confirmação manual dos Termos de Uso na tela `/sources`. A existência do adaptador não habilita a coleta.

A pesquisa automática continua restrita à Jobicy. Não foram adicionadas buscas agendadas para Adzuna, Greenhouse ou Remote OK.

### Configuração local

Adicione ao arquivo `.env` (não compartilhe as chaves no chat nem as versione):

```dotenv
ADZUNA_APP_ID=
ADZUNA_APP_KEY=
ADZUNA_COUNTRY=br
GREENHOUSE_BOARD_TOKENS=
```

`ADZUNA_APP_ID` e `ADZUNA_APP_KEY` são credenciais emitidas pela Adzuna. O padrão de mercado é `br`; `ADZUNA_COUNTRY` permite selecionar outro código de país suportado pela conta/API. A busca usa Brasil como localidade padrão e mantém o link de anúncio da Adzuna.

`GREENHOUSE_BOARD_TOKENS` recebe os tokens dos quadros públicos, separados por vírgula (por exemplo, `gitlab:GitLab`). Configure um único quadro por vez; cada busca manual consulta esse quadro. O token normalmente é o identificador usado na URL pública de carreiras da empresa. O endpoint verificado em `/sources` é ajustado ao token configurado após a reinicialização da aplicação. Use `token:Nome da empresa` para exibir um nome legível; sem o rótulo, o painel exibirá o próprio token. Greenhouse não fornece uma pesquisa global de vagas por meio desse endpoint.

As integrações mantêm a disponibilidade da vaga como `unknown` até existir evidência própria; a data `updated_at` do Greenhouse não é tratada como data de publicação.

## Adzuna

- Documentação: https://developer.adzuna.com/overview
- Termos da API: https://developer.adzuna.com/docs/terms_of_service
- Método: API REST, JSON, autenticação por `app_id` e `app_key`.
- Os termos publicados incluem busca pessoal de emprego como uso permitido. O nível gratuito é descrito como avaliação; limites e planos são os exibidos na conta.
- Anúncios apresentados precisam de atribuição visual proeminente à Adzuna, com link para o domínio local apropriado.
- Implementação: o adaptador usa `GET /v1/api/jobs/{country}/search/1`, consulta uma página do endpoint revisado, mantém credenciais somente no servidor, normaliza os campos e preserva links HTTPS do domínio oficial.
- Decisão: adaptador pronto, mas a fonte permanece desativada até verificar o `robots.txt` do endpoint brasileiro `/v1/api/jobs/br/search/1`, revisar os termos e configurar credenciais válidas. A ativação exige a aprovação local em `/sources`.

## Greenhouse Job Board API

- Documentação: https://docs.greenhouse.io/job-board
- Método: API REST pública, GET JSON.
- Endpoint documentado: `GET /v1/boards/{board_token}/jobs`; pode retornar o conteúdo completo da vaga quando solicitado.
- Limitação: requer o identificador do quadro de cada empresa; não é um mecanismo global de descoberta.
- Implementação: o adaptador usa somente `GET /v1/boards/{board_token}/jobs?content=true`, consulta um único quadro público por busca, filtra localmente e preserva o link HTTPS publicado pelo quadro.
- Decisão: adaptador pronto para busca manual, mas a fonte permanece desativada até revisar o `robots.txt` do endpoint `/v1/boards/example/jobs` e os termos aplicáveis. Configure os tokens no `.env` e conclua a aprovação local em `/sources`.

## Remote OK

- Documentação/FAQ oficial: https://remoteok.com/faq
- Termos: https://remoteok.com/legal
- Método: feed JSON público, `GET https://remoteok.com/api`, sem autenticação.
- A FAQ permite o uso dos feeds em aplicações e agregadores, desde que Remote OK receba crédito e cada anúncio mantenha um link para a publicação original.
- O `robots.txt` permite a rota `/api`, mas desautoriza determinados caminhos com parâmetros de consulta. Por isso, o adaptador consulta somente `/api` e filtros com tag documentada; a revisão exata continua obrigatória.
- Implementação: uma requisição por busca manual; filtros de nível e tipo são locais; links HTTPS originais e URLs de candidatura são armazenados separadamente. A disponibilidade permanece `unknown` até haver evidência própria.
- A interface exibe a fonte e um link direto ao anúncio original. A API não é usada na pesquisa automática.
- Decisão: adaptador pronto para busca manual, mas a fonte permanece desativada até revisar o `robots.txt` do endpoint `/api` e confirmar manualmente os Termos de Uso em `/sources`.

## Himalayas — não integrado

- API e termos: https://himalayas.app/api e https://himalayas.app/docs/remote-jobs-api
- A API pública não exige chave, mas os Termos de Uso proíbem repassar anúncios a outros sites de vagas ou agregadores.
- Como o JobMatch reúne anúncios de várias plataformas, não foi implementado adaptador nem consulta alternativa sem autorização específica do Himalayas.

## Remotive

- Documentação: https://remotive.com/remote-jobs/api
- Termos: https://remotive.com/terms-of-use
- Método anunciado: API REST e RSS.
- A documentação exige crédito e link de retorno para Remotive quando os anúncios são compartilhados.
- O `robots.txt` consultado desautoriza `/api/*`, `/v2/feed` e endpoints de feed. Os termos também proíbem scraping/crawling automatizado sem permissão escrita.
- Decisão: não implementar coletor para as rotas bloqueadas e não tentar contornar a restrição.

## Estado da implementação Jobicy

A implementação atual consulta somente `GET /api/jobs`, sem chave comercial. A busca manual envia palavra-chave, nível, tipo e ordenação `match`, quando há palavra-chave. A persistência mantém o URL de anúncio Jobicy, o payload público e o status de disponibilidade como `unknown`; não presume que a vaga continua aberta apenas por aparecer no feed.

A interface credita a fonte e o cartão mantém o link Jobicy para acesso à candidatura. A consulta opcional de status por lote ainda não está conectada e deve passar por revisão do `robots.txt` para o endpoint exato antes de ser utilizada.

## Regra de ativação

Uma fonte só poderá ser coletada quando:
1. A documentação oficial do método estiver registrada.
2. Os Termos de Uso permitirem o uso planejado.
3. O `robots.txt` do host e caminho tiver sido verificado e não desautorizar a coleta.
4. Os limites, cache, intervalo e User-Agent estiverem definidos.
5. A atribuição exigida puder ser exibida.
6. O registro da fonte estiver explicitamente aprovado e habilitado na configuração local.

Falha ou incerteza em qualquer etapa mantém `enabled: false`. A aplicação deve falhar de forma fechada, nunca tentar outro caminho de acesso para contornar uma restrição.

## Recrutador e atividade da vaga

Uma vaga recente não prova que um recrutador está acompanhando o processo. O JobMatch separará:
- disponibilidade da vaga: ativa, encerrada ou desconhecida, baseada em evidência do anúncio ou verificação do link;
- recrutador identificado: nome e perfil público fornecidos pela fonte;
- sinal público recente: evidência pública, URL e data de verificação dentro da janela configurada.

O status `recent_public_signal` é um sinal documentado, não uma confirmação de que a pessoa está respondendo ou analisando candidaturas. Nunca rotular um recrutador como "ativo" apenas porque a vaga existe.


## Revisão de fontes pela interface

A rota local `/sources` apresenta a documentação, os Termos de Uso e o `robots.txt` de cada candidata. O botão de verificação consulta o endpoint exato definido em `robots_target_url`, usando o User-Agent da aplicação.

A verificação falha de forma fechada em caso de URL fora da mesma origem HTTPS, redirecionamento, resposta diferente de HTTP 200, erro de rede, arquivo maior que 512 KB ou bloqueio do endpoint pelo parser.

Depois de um resultado permitido, a interface exige que o usuário confirme separadamente a leitura da documentação e dos Termos de Uso. A aprovação é vinculada ao mesmo endpoint verificado e expira após 30 dias. Verificar novamente uma fonte desabilita-a enquanto a nova revisão está pendente.

A verificação automática de robots.txt não é uma análise jurídica dos Termos de Uso. A confirmação manual é uma declaração do usuário; em caso de dúvida, a fonte deve permanecer desativada.


## We Work Remotely

- Feed público e categorias: https://weworkremotely.com/remote-job-rss-feed
- Termos de Uso: https://weworkremotely.com/terms-and-conditions
- Método: RSS público, sem autenticação ou chave de API.
- A documentação oficial informa que qualquer pessoa pode usar os feeds; a condição publicada é atribuir os links de volta à We Work Remotely.
- Implementação: consulta somente https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss, uma vez por busca manual. Palavra-chave, nível e tipo são filtrados localmente.
- Persistência: mantém título, empresa, localização, categoria, competências, data e um resumo de até 500 caracteres. Não armazena o texto integral do anúncio nem consulta a página da vaga.
- A candidatura e o conteúdo integral permanecem no link HTTPS original da We Work Remotely, exibido no cartão como anúncio original.
- Decisão: adaptador pronto, mas a fonte fica desativada até a verificação local do endpoint RSS exato e a confirmação manual dos Termos de Uso na tela /sources. A pesquisa automática não consulta esta fonte.
