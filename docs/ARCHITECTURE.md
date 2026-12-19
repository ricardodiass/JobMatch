# Arquitetura do MVP

## Importação e aprovação do perfil

```text
Navegador local
    |
    v
FastAPI + Jinja2
    |
    +---- Currículo PDF/DOCX ----> extração local
    |
    +---- GitHub público --------> API REST oficial
    |
    v
Normalização e evidências
    |
    v
data/private/profile-draft.yaml
    |
    v
Revisão/edição na interface
    |
    v
Aprovação explícita
    |
    v
data/private/profile.yaml
```

## Fluxo futuro de vagas

```text
Perfil aprovado
    |
    +---- Busca manual (palavra-chave, nível e tipo)
    |
    +---- APScheduler (ciclo automático, desativado por padrão)
               |
               +---- Preferências persistidas (1–6 termos)
               +---- Reivindicação atômica: mínimo de 1 hora entre ciclos
               +---- Consultas sequenciais (até 2 páginas por termo)
    |
    v
Policy gate da fonte (docs + termos + robots + limites)
    |
    v
Adaptador Jobicy (API pública /api/jobs)
    |
    v
Normalização de vagas + preservação do payload/URL original
    |
    v
Identidade/deduplicação
    |
    v
Motor de compatibilidade
    |
    v
SQLite: vagas + execuções + resultados
    |
    v
Painel ordenado por compatibilidade
```

## Busca unificada por lote

Uma busca unificada cria um registro `SearchBatch` e executa, sequencialmente, uma busca individual por cada fonte que esteja habilitada, aprovada e com revisão de conformidade válida. Cada fonte mantém seu próprio `SearchRun`. O lote agrega fontes tentadas, fontes concluídas, identificadores das execuções, falhas e contagens.

Uma falha de provedor não cancela resultados bem-sucedidos das demais fontes. O status do lote é `completed`, `partial` ou `failed`. Ao abrir o lote, o dashboard restringe as oportunidades às janelas e fontes de suas execuções concluídas; resultados antigos não são apresentados como pertencentes a uma busca que falhou.

## Recálculo local

A ação `POST /dashboard/recalculate` usa apenas:
- `data/private/profile.yaml`, com `profile_status: approved`;
- anúncios já persistidos no SQLite;
- `config/matching.yaml`.

Não faz chamadas à internet. Recusa perfil ausente ou não aprovado, calcula apenas anúncios principais (não duplicatas vinculadas) e atualiza os resultados por perfil/vaga.

## Modelos de domínio

- `Profile`: perfil local e estado de revisão/aprovação.
- `JobSource`: método, URLs de documentação/termos/robots, risco, revisão e habilitação.
- `JobPosting`: anúncio normalizado, data de publicação, links, status e metadados públicos.
- `SearchRun`: origem manual/agendada, contagens, estado, erros, IDs exatos dos anúncios recebidos, completude da coleta e IDs não reencontrados em uma execução completa com os mesmos filtros.
- A ausência é exibida apenas como “não reencontrada nesta busca”; coletas parciais não geram ausência e nenhum anúncio é encerrado automaticamente.
- O cursor opaco da paginação Jobicy é persistido por execução agendada e termo; a próxima hora continua do cursor quando a coleta anterior foi parcial. Uma coleta completa reinicia o ciclo na primeira página.
- `AutomationSettings`: ativação, termos de busca, horário do último ciclo e resumo de resultado.
- `JobMatchResult`: nota, critérios, requisitos atendidos/faltantes e explicação atual.
- `JobMatchSnapshot`: histórico imutável de alterações relevantes na compatibilidade, com versão do algoritmo e fingerprints do perfil/configuração; recalcular sem mudanças não cria snapshots repetidos.
- `JobApplication`: acompanhamento privado de uma oportunidade por perfil, com status, data da candidatura e observações locais.

## Princípios

- Separar importadores, fontes de vagas, normalização, motor de compatibilidade e interface.
- Processar o currículo localmente; não enviar seu conteúdo a serviços externos.
- Consultar somente dados públicos do GitHub pela API oficial, após ação explícita do usuário.
- Diferenciar competências declaradas no currículo, referenciadas em projetos e comprovadas por evidência de linguagem em repositório.
- Não considerar forks como evidência de autoria.
- Manter o perfil em rascunho até aprovação explícita.
- Nenhuma fonte pode coletar sem aprovação explícita e recente da sua revisão de conformidade.
- A aplicação deve falhar de forma fechada se houver incerteza de permissão, robots.txt ou limites.
- Um nome de recrutador ou anúncio recente não comprova que a pessoa está ativa no processo.

## Identidade e deduplicação entre fontes

A deduplicação usa duas camadas:
- URL original normalizada, removendo parâmetros de rastreamento e preservando identificadores de vaga;
- comparação conservadora de anúncios de fontes diferentes quando as URLs divergem, exigindo empresa e título fortemente compatíveis, localidade não conflitante e datas de publicação próximas quando ambas existem.

A comparação sem URL idêntica considera até 500 anúncios canônicos recentes por inserção. Títulos, empresas ou localidades ambíguos não são unidos automaticamente. Os anúncios de origem permanecem armazenados e apontam para o registro canônico por `duplicate_of_id`.

## Persistência

SQLite continua sendo o banco padrão da execução Python local. O projeto também oferece runtime PostgreSQL por `DATABASE_URL` com o driver Psycopg no Compose. O esquema é gerenciado por Alembic, aplicado automaticamente em `init_db()` antes do seed do catálogo. A revisão `0001_baseline` adota bancos SQLite anteriores sem apagar perfis, vagas ou buscas e acrescenta os campos históricos de revisão de fontes quando faltarem. Novas alterações estruturais devem ser feitas em revisões incrementais; `Base.metadata.create_all` fica restrito à migração de adoção inicial.

## Migração entre bancos

A ferramenta `scripts/migrate_sqlite_to_postgres.py` migra a instalação SQLite e `data/private/` para PostgreSQL/volume Docker. Primeiro cria um snapshot consistente do SQLite e aplica as revisões Alembic somente nessa cópia. O modo padrão é somente leitura e mostra as contagens e os pré-requisitos. `--apply` cria backup local do SQLite e dos arquivos privados antes de gravar.

O destino precisa estar sem dados de usuário; apenas fontes padrão e a configuração singleton de automação podem existir previamente. As fontes são conciliadas pelo nome e os respectivos IDs estrangeiros são remapeados; os IDs das demais tabelas são preservados. As referências autorrelacionadas de duplicatas são inseridas em duas fases. A importação dos registros é transacional; a instalação dos arquivos privados é preparada em staging e ocorre dentro da operação de importação. O SQLite de origem nunca é alterado. Não interrompa o comando durante a importação; os backups permanecem disponíveis para recuperação.

## Containers

O Dockerfile executa o FastAPI como usuário não-root. O Compose local usa PostgreSQL e volumes persistentes para banco e arquivos privados, sem publicar o serviço do banco e vinculando o app ao loopback do host. O override de produção liga Basic Auth e exige cookie Secure; o TLS é responsabilidade de um proxy reverso confiável no host.

## Catálogo e painel

- O catálogo em `config/sources.yaml` registra fontes candidatas e seus links oficiais.
- Na inicialização, fontes ausentes são inseridas como desativadas; o seeding não sobrescreve a revisão local existente.
- O painel `/dashboard` mostra resultados persistidos, estado das fontes, disponibilidade e sinais públicos de recrutadores, com ordenação e paginação no servidor.
- `/health` verifica a vida do processo; `/ready` verifica conectividade PostgreSQL e a revisão Alembic aplicada. O healthcheck do Compose usa readiness.
- A busca manual Jobicy exige perfil aprovado, fonte habilitada e revisão de conformidade aprovada.
- O APScheduler é iniciado e encerrado no lifespan do FastAPI. Ele verifica a configuração a cada minuto, mas a reivindicação atômica persistida permite no máximo um ciclo automático por hora, mesmo após reinícios ou tentativas concorrentes.
- A automação começa desativada, exige perfil aprovado e fonte Jobicy coletável e pesquisa os termos configurados sequencialmente. Ela só executa enquanto o processo da aplicação está ativo.
- O painel exibe as oito execuções automáticas mais recentes; todos os registros permanecem no SQLite.
- A revalidação automática da disponibilidade Jobicy é uma configuração separada, desativada por padrão, com no máximo uma execução a cada 24 horas. O scheduler verifica a elegibilidade uma vez por hora e usa uma reivindicação atômica persistida. A coleta exige a aprovação da fonte e a revisão independente do caminho exato do endpoint de status em robots.txt. Uma verificação manual bem-sucedida também atualiza o horário da última consulta, evitando repetição automática desnecessária.
- A verificação periódica de disponibilidade via `/api/jobs/status` continua manual e exige revisão independente do robots.txt desse endpoint.


## Revisão e habilitação de fontes

A interface `/sources` apresenta o catálogo local e executa a verificação do endpoint exato em `robots_target_url`. O serviço `robots_inspector.py` exige HTTPS e mesma origem, não segue redirecionamentos e falha de forma fechada. A aprovação exige uma verificação permitida com até 30 dias e confirmações manuais distintas para documentação e Termos de Uso. O caminho verificado fica registrado no banco e deve continuar igual ao caminho configurado para que a política de coleta aceite a fonte.

A interface de aprovação não inicia uma coleta por si só. A busca manual chama o adaptador Jobicy somente após passar novamente pelo policy gate. A disponibilidade da vaga permanece `unknown` até que o endpoint de status seja avaliado e aprovado separadamente.
