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
- [x] Recálculo local de notas a partir do perfil aprovado
- [x] Normalização de identidade de vaga e sinais documentados de recrutador
- [x] Modelos para fontes, vagas, execuções de busca e resultados de compatibilidade
- [x] Matriz de conformidade e bloqueio fail-closed de fontes
- [x] Catálogo inicial de fontes desativadas e painel de oportunidades
- [x] Tela de revisão de fontes, inspeção do robots.txt por endpoint e aprovação manual
- [ ] Verificação final de conformidade e ativação de 1–2 fontes
- [ ] Adaptadores de fontes e primeira coleta autorizada
- [ ] Persistência/deduplicação integrada ao fluxo real de coleta

## Fase 2 — Automação

- [ ] Busca manual e agendamento automático com APScheduler
- [ ] Histórico de execuções no painel
- [ ] Detecção e agrupamento de vagas repetidas entre fontes
- [ ] Filtros por nível, modalidade, cidade e salário
- [ ] Revalidação periódica de links e disponibilidade das vagas

## Fase 3 — Acompanhamento

- [ ] Priorização de candidaturas
- [ ] Status: interessado, candidatado e descartado
- [ ] Alertas por e-mail ou Telegram, mediante autorização
- [ ] Indicadores de sinais públicos de recrutamento sem afirmar atividade não comprovada

## Fase 4 — Inteligência e entrega

- [ ] Camada semântica modular (embeddings/LLM)
- [ ] Plano de evolução profissional
- [ ] Sugestões de ajustes de currículo por vaga
- [ ] PostgreSQL, Alembic e Docker completo
- [ ] Preparação para deploy seguro
