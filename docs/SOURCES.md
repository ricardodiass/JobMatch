# Avaliação de fontes de vagas

Esta matriz separa disponibilidade técnica de autorização de coleta. Nenhuma candidata é ativada por padrão.

| Fonte | Método | Avaliação atual | Risco |
|---|---|---|---|
| Jobicy | API REST oficial | Adaptador e busca manual implementados. API pública sem chave; exige atribuição, link Jobicy, cache e no máximo uma sincronização automática por hora. `robots.txt` ainda requer verificação no ambiente do usuário. | Médio |
| Adzuna | API REST oficial | Uso para busca pessoal aparece como permitido nos termos; exige chave, plano/limites e atribuição. robots.txt do host da API ainda não verificado. | Médio |
| Greenhouse | API pública por empresa | GET público de vagas documentado, mas precisa de token/slug de cada quadro. robots.txt do host e termos aplicáveis ainda precisam de revisão manual. | Médio |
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

## Adzuna

- Documentação: https://developer.adzuna.com/overview
- Termos da API: https://developer.adzuna.com/docs/terms_of_service
- Método: API REST, JSON, autenticação por `app_id` e `app_key`.
- Os termos publicados incluem busca pessoal de emprego como uso permitido. O nível gratuito é descrito como avaliação; limites e planos são os exibidos na conta.
- Anúncios apresentados precisam de atribuição visual proeminente à Adzuna, com link para o domínio local apropriado.
- Decisão: candidata, desativada até verificar o `robots.txt` do host `api.adzuna.com`, obter credenciais e validar os limites do plano.

## Greenhouse Job Board API

- Documentação: https://docs.greenhouse.io/job-board
- Método: API REST pública, GET JSON.
- Endpoint documentado: `GET /v1/boards/{board_token}/jobs`; pode retornar o conteúdo completo da vaga quando solicitado.
- Limitação: requer o identificador do quadro de cada empresa; não é um mecanismo global de descoberta.
- Decisão: candidata para uma fase posterior, após revisar `robots.txt` e os termos aplicáveis ao host da API.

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
