# Roadmap

## Fase 1 — MVP

- [x] Repositório e estrutura inicial
- [x] Aplicação FastAPI e interface Jinja2
- [x] Formulário de currículo, GitHub e preferências
- [x] Persistência local com SQLite
- [x] Validação inicial de PDF/DOCX e URL do GitHub
- [x] Extração de texto de PDF/DOCX
- [x] Importação de repositórios públicos pela API do GitHub
- [x] Cruzamento currículo x GitHub com evidências e origem
- [x] Geração de rascunho profile.yaml e tela de revisão/aprovação
- [x] Motor de compatibilidade explicável com pesos configuráveis
- [x] Histórico imutável de alterações relevantes na compatibilidade, com versão do algoritmo e fingerprints do perfil/configuração
- [x] Matching v2 com cobertura de informações e ausência de pontuação artificial para requisitos não informados
- [x] Separação entre objetivos profissionais e evidências de experiência no critério de atividades
- [x] Recálculo local de notas a partir do perfil aprovado
- [x] Normalização de identidade de vaga e sinais documentados de recrutador
- [x] Modelos para fontes, vagas, execuções de busca e resultados de compatibilidade
- [x] Matriz de conformidade, retirada de fontes sem uso e bloqueio fail-closed de coleta
- [x] Catálogo inicial de fontes desativadas e painel de oportunidades
- [x] Tela de revisão de fontes, inspeção do robots.txt por endpoint e aprovação manual
- [x] Adaptador da API pública Jobicy com filtros, paginação e tratamento de limites
- [x] Adaptadores manuais para Remote OK e We Work Remotely (RSS)
- [x] Adaptador XML nacional do Empregando Brasil, com crédito e link original
- [x] Busca manual, persistência de execução, deduplicação e cálculo de compatibilidade
- [ ] Verificação final de conformidade e habilitação manual da Jobicy
- [ ] Primeira coleta real após aprovação da fonte
- [x] Verificação manual de disponibilidade das vagas pela API de status em lote da Jobicy
- [x] Revisão independente de robots.txt para o endpoint de status

## Fase 2 — Automação

- [x] Busca manual no painel com filtros de palavra-chave, nível e tipo de contratação
- [x] Filtros locais na busca manual por cidade/região e modalidade, sem enviar parâmetros não suportados aos provedores
- [x] Busca manual unificada em todas as fontes aprovadas, com execução sequencial, falhas parciais e histórico agregado por lote
- [x] Agendamento automático com APScheduler, respeitando no máximo uma sincronização horária na Jobicy
- [x] Persistência do cursor opaco Jobicy por termo para continuar paginação entre ciclos automáticos
- [x] Ativação, pausa e palavras-chave da automação configuráveis no dashboard
- [x] Histórico persistido de buscas automáticas, com resumo das últimas oito execuções no painel
- [x] Detecção conservadora de duplicatas entre fontes mesmo com URLs diferentes, preservando anúncios originais
- [x] Filtros locais por nível, modalidade, cidade e faixa salarial (com comparação por moeda)
- [x] Verificação manual de disponibilidade das vagas em lotes de até 100 IDs
- [x] Revalidação diária opcional de disponibilidade Jobicy, desativada por padrão e com aprovação independente do endpoint de status
- [ ] Revalidação periódica de links originais das demais fontes (não há verificação automática para elas)

## Fase 3 — Acompanhamento

- [x] Priorização manual de candidaturas (alta, normal e baixa), com ordenação automática no painel privado
- [x] Pipeline privado de candidaturas com interessado, preparando candidatura, candidatado, entrevista, oferta, não selecionado e desistiu
- [x] Observações privadas, data da primeira candidatura e histórico local por oportunidade
- [ ] Alertas por e-mail ou Telegram, mediante autorização
- [ ] Indicadores de sinais públicos de recrutamento sem afirmar atividade não comprovada

## Fase 4 — Inteligência e entrega

- [ ] Camada semântica modular (embeddings/LLM)
- [x] Plano de evolução profissional baseado nas competências ausentes nas vagas-alvo com maior compatibilidade
- [ ] Sugestões de ajustes de currículo por vaga
- [x] Alembic com migração de adoção para bancos SQLite existentes
- [x] Imagem Docker não-root e Compose local com PostgreSQL, volumes e healthchecks
- [x] Driver Psycopg e runtime PostgreSQL compatível com as migrações Alembic
- [x] Override de produção com autenticação obrigatória e cookie CSRF Secure
- [x] Ferramenta backup-first para migrar SQLite e arquivos privados para PostgreSQL/volume Docker, com plano dry-run e validação do destino
- [ ] Executar a migração da instalação local e validar os dados reais no PostgreSQL
- [x] Proteção CSRF em rotas de alteração e HTTP Basic Auth obrigatório em APP_ENV=production
- [x] Endpoint de readiness com conectividade do banco e revisão Alembic; pool de conexões com pre-ping e recycle no PostgreSQL
- [ ] Preparação para deploy seguro (HTTPS, proxy confiável, backups e monitoramento)
- [x] CI com gate de cobertura mínima, auditoria de dependências e Dependabot semanal
