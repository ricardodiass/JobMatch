# Fontes de vagas

O catálogo reúne fontes integradas e candidatas. Uma fonte só pode ser coletada quando houver adaptador implementado, autorização para o uso, endpoint exato revisado em `robots.txt` e confirmação manual da documentação e dos Termos de Uso em `/sources`.

| Fonte | Cobertura | Método | Uso no JobMatch |
|---|---|---|---|
| CIEE | Brasil; principalmente estágio e aprendizagem | Vitrine pública (link externo); API institucional para IES | Consulta externa; importação automática indisponível |
| Empregando Brasil | Vagas no Brasil, com cidade e UF | Feed XML oficial | Busca manual, uma requisição por execução |
| Jobicy | Vagas remotas | API JSON pública | Busca manual e pesquisa automática |
| Remote OK | Vagas remotas | API JSON pública | Busca manual, uma requisição por execução |
| We Work Remotely | Vagas remotas de DevOps e Sysadmin | RSS público | Busca manual, uma requisição por execução |

## Joonow (candidata; não integrada)

- Documentação oficial: https://www.joonow.com/pt-br/desenvolvedores
- Termos da API: https://www.joonow.com/pt-br/termos-da-api
- Contato oficial: https://www.joonow.com/pt-br/contato (alternativamente, contato@joonow.com).
- A documentação descreve `GET /api/v1/jobs` com respostas JSON, filtros de palavra-chave, localidade, modalidade, tipo e nível, além de paginação por cursor. O acesso sem chave é limitado a 10 chamadas por minuto por IP; chave gratuita aumenta os limites.
- A API exige o crédito "Vagas via Joonow" junto às vagas, preservação dos links `url` e `applyUrl`, e atualização dos registros armazenados em até 24 horas.
- Os Termos da API, atualizados em 3 de novembro de 2026, proíbem montar uma cópia da base ou um serviço concorrente de busca de vagas usando a API. O JobMatch agrega oportunidades e compara requisitos com currículos, portanto o escopo pretendido pode se enquadrar nessa restrição.
- Decisão: não implementar nem consultar a API até receber resposta escrita da Joonow esclarecendo se o uso pelo JobMatch é permitido e sob quais condições. A existência de endpoint público e de chave grátis não equivale a autorização para qualquer finalidade.
- Não criar chave de API nem armazená-la no repositório enquanto a autorização estiver pendente.

## CIEE

- Integração institucional: https://portal.ciee.org.br/ciee-conecta-2026/
- Vitrine pública de vagas: https://portal.ciee.org.br/vem/
- Ajuda oficial para buscar e se candidatar: https://ciee-est.zendesk.com/hc/pt-br/articles/26390366214157-Como-buscar-vagas-na-Vitrine-CIEE
- Política de privacidade pública: https://portal.ciee.org.br/politica-de-privacidade/
- O CIEE informa que pode conectar sua API de Vitrine de Vagas ao portal de uma Instituição de Ensino Superior ou oferecer uma landing page personalizada. Essa oferta é direcionada às instituições; não foi encontrada documentação pública para uma integração independente.
- A API, o endpoint, o método de autenticação, o schema dos resultados, os limites, a atribuição e as condições de uso não estão documentados publicamente na página de integração.
- Sem parceria institucional, o uso que permanece disponível é o acesso externo à Vitrine Pública em https://portal.ciee.org.br/vem/. A página apresenta filtros para tipo de vaga, nível de ensino, área profissional, cidade e código da vaga.
- O CIEE orienta o estudante a entrar na própria conta para demonstrar interesse e continuar a candidatura. O JobMatch não coleta credenciais nem intermedeia o envio da candidatura.
- Não existe adaptador de coleta, URL de API configurada ou importação automática para esta fonte.
- Uma futura integração automatizada dependerá de API/feed público documentado e autorizado, ou de acesso institucional formal com documentação técnica e credenciais próprias para integração.
- A política de privacidade pública é apresentada apenas como referência de privacidade; ela não substitui os termos, contrato ou autorização específicos da integração.
- Decisão: permanece desativada e sem endpoint. Não inspecionar um caminho presumido, consultar APIs internas observadas no navegador, usar sessão de estudante ou tentar contornar autenticação.

## Empregando Brasil

- Documentação do feed e parceria: https://empregandobrasil.com.br/parceiros/
- Termos de Serviço: https://empregandobrasil.com.br/termos/
- Endpoint: `GET https://empregandobrasil.com.br/feeds/partners/jobs.xml`
- Método: XML, sem chave de API.
- A documentação oficial informa atualização a cada 12 horas, janela de vagas ativas dos últimos 30 dias e campos de identificação, cargo, empresa, cidade, UF, publicação, descrição e URL original.
- O adaptador lê somente o feed oficial. Não consulta páginas HTML de vagas, não tenta acessar áreas autenticadas e não coleta dados de candidatos.
- A leitura é feita em fluxo, processando e descartando cada registro XML após a normalização; somente anúncios que correspondem aos filtros locais são mantidos em memória.
- O feed tem limite rígido de 128 MiB por execução. Respostas maiores são interrompidas; declarações DTD/ENTITY são rejeitadas.
- O JobMatch armazena os campos necessários para comparação, mantém o link original, limita a descrição e credita Empregando Brasil no cartão da vaga.
- A disponibilidade permanece desconhecida até haver evidência específica; a vaga estar presente no feed não é tratada como confirmação individual de candidatura aberta.
- A pesquisa é manual. Não há agendamento do feed.
- Decisão: adaptador pronto, mas a fonte permanece desativada até verificar localmente o endpoint XML exato em `robots.txt` e revisar os Termos de Serviço na tela `/sources`.

Os Termos do portal vedam coleta automatizada de dados de usuários e criam restrições ao uso de dados de candidatos. Por isso, a integração foi limitada ao feed de vagas disponibilizado expressamente para coletores e não coleta nem armazena informações de candidatos.

## Jobicy

- Documentação e regras de API/Fair Use: https://jobicy.com/jobs-rss-feed
- Método: API REST pública JSON, `GET https://jobicy.com/api/jobs`, sem chave para o endpoint público.
- A API pública oferece vagas remotas publicadas nos últimos sete dias. O adaptador mantém o link da publicação no Jobicy, credita a fonte e aplica filtros localmente.
- As regras de uso justo exigem atribuição, cache e no máximo uma sincronização automática por hora.
- A pesquisa automática continua restrita à Jobicy. O endpoint de disponibilidade por lote é uma verificação separada e só pode ser usado depois de aprovação do caminho exato em `robots.txt`.
- Decisão: busca manual e pesquisa automática implementadas; a coleta depende da revisão de conformidade registrada em `/sources`.

## Remote OK

- FAQ: https://remoteok.com/faq
- Termos: https://remoteok.com/legal
- Método: feed JSON público, `GET https://remoteok.com/api`, sem autenticação.
- A FAQ permite o uso do feed em aplicações quando Remote OK recebe crédito e cada anúncio mantém link para a publicação original.
- O adaptador consulta somente `/api`, uma vez por busca manual; os filtros são aplicados localmente. Não há coleta agendada nem scraping HTML.
- Decisão: busca manual implementada; o endpoint exato e os Termos de Uso precisam estar aprovados em `/sources`.

## We Work Remotely

- Feed público e categorias: https://weworkremotely.com/remote-job-rss-feed
- Termos de Uso: https://weworkremotely.com/terms-and-conditions
- Método: RSS público, sem autenticação ou chave de API.
- A documentação oficial permite usar os feeds desde que os links sejam atribuídos de volta à We Work Remotely.
- O adaptador consulta somente a categoria DevOps e Sysadmin, uma vez por busca manual. Armazena um resumo curto e mantém o link para o anúncio original; não consulta a página da vaga.
- A resposta RSS é lida em fluxo, com limite máximo de 10 MiB. Respostas maiores são interrompidas para manter o uso de memória limitado.
- Decisão: busca manual implementada; o endpoint RSS exato e os Termos de Uso precisam estar aprovados em `/sources`.

## Fontes retiradas do catálogo

Adzuna, Greenhouse Job Board API e Remotive foram retiradas da lista de fontes disponíveis:

- Adzuna não estava configurada com credenciais e permanecia sem aprovação do endpoint.
- Greenhouse dependia de tokens de quadros de empresas e não oferecia busca global; não havia quadro configurado.
- Remotive tinha rotas da API/feed desautorizadas pelo `robots.txt`.

Na próxima inicialização, essas fontes são desabilitadas e marcadas como retiradas. Seus registros históricos de vagas e buscas são preservados por integridade referencial, mas deixam de aparecer no catálogo e não podem iniciar novas coletas.

## Regra de ativação

Uma fonte só poderá ser coletada quando:
1. A documentação oficial do método estiver registrada.
2. Os Termos de Uso permitirem o uso planejado.
3. O `robots.txt` do host e caminho tiver sido verificado e não desautorizar a coleta.
4. Os limites, cache, intervalo e User-Agent estiverem definidos.
5. A atribuição exigida puder ser exibida.
6. O registro estiver explicitamente aprovado e habilitado na configuração local.

Falha ou incerteza em qualquer etapa mantém `enabled: false`. A aplicação falha de forma fechada, sem tentar outro caminho de acesso para contornar uma restrição.

A tela `/sources` verifica o caminho exato configurado. A revisão expira após 30 dias. A confirmação automática de `robots.txt` não substitui a leitura humana dos Termos de Uso.

## Recrutador e atividade da vaga

Uma vaga recente não prova que um recrutador está acompanhando o processo. O JobMatch separa:
- disponibilidade da vaga: ativa, encerrada ou desconhecida, baseada em evidência própria;
- recrutador identificado: nome e perfil público fornecidos pela fonte;
- sinal público recente: evidência pública, URL e data de verificação dentro da janela configurada.

O status `recent_public_signal` é um sinal documentado, não uma confirmação de que a pessoa está respondendo ou analisando candidaturas. Nunca rotular um recrutador como "ativo" apenas porque a vaga existe.
