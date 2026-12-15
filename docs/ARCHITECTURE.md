# Arquitetura do MVP

## Fluxo de importação e aprovação do perfil

```text
Navegador local
    |
    v
FastAPI + Jinja2
    |
    +---- Cadastro e upload do currículo
    |          |
    |          v
    |      data/private/resumes/
    |          |
    |          v
    |      pdfplumber / python-docx
    |          |
    |          v
    |      Texto extraído localmente
    |
    +---- Perfil público do GitHub
    |          |
    |          v
    |      API REST oficial do GitHub
    |          |
    |          v
    |      Metadados, linguagens e até 8 READMEs
    |
    v
Normalização e evidências
    |
    v
Rascunho data/private/profile-draft.yaml
    |
    v
Revisão/edição na interface
    |
    v
Aprovação explícita
    |
    v
data/private/profile.yaml
    |
    v
Futuras fontes de vagas autorizadas
    |
    v
Normalização + deduplicação
    |
    v
Motor de compatibilidade
    |
    v
SQLite / painel de oportunidades
```

## Princípios

- Separar importadores, fontes de vagas e motor de compatibilidade.
- Processar o currículo localmente; não enviar seu conteúdo a serviços externos.
- Consultar somente dados públicos do GitHub pela API oficial, após ação explícita do usuário.
- Diferenciar competências declaradas no currículo, referenciadas em projetos e identificadas como linguagem principal em um repositório.
- Não considerar forks como evidência de autoria.
- Não inferir nome ou localização pessoal se não houver evidência clara.
- Manter o perfil em rascunho até a aprovação explícita.
- Manter regras de pontuação em configuração, desacopladas da interface.
- Cada fonte de vagas terá implementação e documentação próprias de conformidade.
- A camada de IA futura será opcional e substituível.

## Persistência

SQLite será usado no MVP. O acesso ao banco é isolado em `database.py` e `models.py` para permitir evolução para PostgreSQL. Migrações com Alembic serão introduzidas quando os modelos começarem a evoluir.
