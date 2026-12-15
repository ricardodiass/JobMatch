# Avaliação de fontes de vagas

Esta matriz separa disponibilidade técnica de autorização de coleta. Nenhuma candidata é ativada por padrão.

| Fonte | Método | Avaliação atual | Risco |
|---|---|---|---|
| Adzuna | API REST oficial | Uso para busca pessoal aparece como permitido nos termos; exige chave, plano/limites e atribuição. robots.txt do host da API ainda não verificado. | Médio |
| Remotive | API/RSS | O robots.txt atual desautoriza rotas de API e feeds. Não coletar nessas rotas, mesmo que a documentação da API descreva uso por desenvolvedores. | Alto |
| Greenhouse | API pública por empresa | GET público de vagas documentado, mas precisa de token/slug de cada quadro. robots.txt do host e termos aplicáveis ainda precisam de revisão manual. | Médio |

## Adzuna

- Documentação: https://developer.adzuna.com/overview
- Termos da API: https://developer.adzuna.com/docs/terms_of_service
- Método: API REST, JSON, autenticação por `app_id` e `app_key`.
- Os termos publicados incluem busca pessoal de emprego como uso permitido. O nível gratuito é descrito como avaliação; limites e planos são os exibidos na conta.
- Anúncios apresentados precisam de atribuição visual proeminente à Adzuna, com link para o domínio local apropriado.
- Decisão: candidata, desativada até verificar o `robots.txt` do host `api.adzuna.com`, obter credenciais e validar os limites do plano.

## Remotive

- Documentação: https://remotive.com/remote-jobs/api
- Termos: https://remotive.com/terms-of-use
- Método anunciado: API REST e RSS.
- A documentação exige crédito e link de retorno para Remotive quando os anúncios são compartilhados.
- O `robots.txt` consultado desautoriza `/api/*`, `/v2/feed` e endpoints de feed. Os termos também proíbem scraping/crawling automatizado sem permissão escrita.
- Decisão: não implementar coletor para as rotas bloqueadas e não tentar contornar a restrição.

## Greenhouse Job Board API

- Documentação: https://docs.greenhouse.io/job-board
- Método: API REST pública, GET JSON.
- Endpoint documentado: `GET /v1/boards/{board_token}/jobs`; pode retornar o conteúdo completo da vaga quando solicitado.
- Limitação: requer o identificador do quadro de cada empresa; não é um mecanismo global de descoberta.
- Decisão: candidata para uma fase posterior, após revisar `robots.txt` e os termos aplicáveis ao host da API.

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
