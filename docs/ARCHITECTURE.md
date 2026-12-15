# Arquitetura inicial

## Fluxo do MVP

Navegador local
    |
    v
FastAPI + Jinja2/HTMX
    |
    +---- Importação do currículo (PDF/DOCX)
    |          |
    |          v
    |      Extração local de texto
    |
    +---- Importação GitHub (API pública)
    |          |
    |          v
    |      Evidências de projetos e linguagens
    |
    v
Normalização e revisão do perfil
    |
    v
profile.yaml aprovado
    |
    v
Coletores de vagas autorizados
    |
    v
Normalização + deduplicação
    |
    v
Motor de compatibilidade (regras e palavras-chave)
    |
    v
SQLite / painel de oportunidades

## Princípios

- Separar importadores, fontes de vagas e motor de compatibilidade.
- Manter regras de pontuação em configuração, sem acoplar a interface.
- Registrar evidências e explicar cada nota.
- Tratar dados do currículo e do perfil como locais e privados.
- Cada fonte externa deve ter sua própria implementação e documentação de conformidade.
- A camada de IA futura será opcional e substituível.

## Persistência

SQLite será usado no MVP. O acesso ao banco é isolado em database.py e models.py para permitir evolução para PostgreSQL. Migrações com Alembic serão introduzidas quando o modelo de dados começar a evoluir.
