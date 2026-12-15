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
- [ ] Seleção e aprovação de 1–2 fontes de vagas
- [ ] Modelo de vagas, coleta e deduplicação inicial
- [ ] Motor de compatibilidade com pesos configuráveis
- [ ] Painel de resultados ordenado por compatibilidade

## Fase 2 — Automação

- [ ] Busca manual e agendamento automático
- [ ] Histórico das execuções
- [ ] Detecção de vagas duplicadas
- [ ] Filtros por nível, modalidade, cidade e salário

## Fase 3 — Acompanhamento

- [ ] Mais fontes de vagas autorizadas
- [ ] Priorização de candidaturas
- [ ] Status: interessado, candidatado e descartado
- [ ] Alertas por e-mail ou Telegram, mediante autorização

## Fase 4 — Inteligência e entrega

- [ ] Camada semântica modular (embeddings/LLM)
- [ ] Plano de evolução profissional
- [ ] Sugestões de ajustes de currículo por vaga
- [ ] Docker e preparação para deploy seguro
