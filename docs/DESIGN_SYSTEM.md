# Design system — JobMatch / Calm Precision

## Direção do produto

**Editorial Swiss-Tech / Calm Precision.** A interface combina ritmo editorial, hierarquia tipográfica clara e dados técnicos honestos. O princípio do produto é **Compatibilidade, não promessa.**

A aplicação permanece local-first: currículo e rascunhos são processados no ambiente local; a busca depende de aprovação explícita do perfil e da habilitação manual de cada fonte. O redesign não cria vagas de demonstração, resultados sintéticos, scores simulados nem aprova fontes automaticamente.

A implementação usa Jinja2, HTML semântico, CSS e JavaScript nativo. Não adiciona frameworks, fontes remotas, analytics ou rastreadores.

## Tokens

| Token | Light / principal | Dark |
|---|---|---|
| Canvas | #FAF9F6 | #111513 |
| Superfície | #FFFFFF | #1B211D |
| Recesso | #F3F2EE | #171D19 |
| Texto primário | #111214 | #F1F2ED |
| Texto secundário | #55585F | #B6BDB5 |
| Texto terciário | #8A8E96 | #89938A |
| Hairline | rgba(17,18,20,.08) | rgba(241,242,237,.10) |
| Acento | #0F766E | #6FC8B8 |
| Aprovado | #ECFDF5 / #065F46 | teal claro |
| Pendente | #FFFBEB / #92400E | âmbar claro |
| Bloqueado | #FEF2F2 / #991B1B | vermelho suave |

O acento Deep Signal Teal é reservado para ação primária, seleção ativa e match forte (85% ou mais). Compatibilidades intermediárias e baixas usam tons semânticos discretos e rótulos explícitos.

## Tipografia

- Display: Instrument Serif / Newsreader / Georgia (fallback local).
- Interface: Geist / Plus Jakarta Sans / Inter / system-ui.
- Telemetria, índices e percentuais: JetBrains Mono / Consolas, com numerais tabulares.
- Nenhuma fonte é carregada remotamente; a pilha usa fontes instaladas no dispositivo.

## Shell global

- Topbar compacta com três destinos: Workspace (01), Meu Perfil (02) e Fontes (03).
- Command Palette: clique no campo ou use atalho Meta+K / Ctrl+K; digite para filtrar ações, navegue com setas e feche com Escape.
- Local Vault: popover de privacidade e transparência das chamadas externas.
- Preferência de tema claro/escuro persistida no navegador.
- Rodapé: “JobMatch — Compatibilidade, não promessa.” com links de Privacidade, Sobre as fontes e Feedback.

## Workspace

- Cabeçalho editorial e trilho de prontidão para perfil, fontes, pesquisa manual e pesquisa automática.
- Faixa de telemetria compacta deriva de registros reais do banco, sem números de demonstração.
- Pesquisa manual Jobicy mantém os bloqueios e parâmetros reais já existentes: perfil aprovado e fonte habilitada.
- Pesquisa automática está planejada, mas ainda não está ativa.
- Estado vazio arquitetural não exibe empresas, vagas ou resultados fictícios.
- Matches persistidos mostram score calculado, requisitos atendidos e pontos a desenvolver.
- Faixa compacta de fontes mostra situação real de cada integração.

## Meu Perfil e revisão

- Split-canvas: formulário guiado à esquerda, dossiê local sticky à direita.
- Stepper clicável com validação progressiva; upload aceita PDF/DOCX até 10 MB.
- O dossiê acompanha em tempo real o arquivo selecionado, preferências e URL pública do GitHub.
- Bytes do currículo não são colocados em localStorage; apenas campos textuais do rascunho são preservados.
- A tela de revisão mantém edição YAML e aprovação explícita antes de qualquer matching.

## Fontes

- Métricas inline, filtros segmentados por situação e risco e busca local pelo nome.
- Linhas expansíveis abrem um drawer lateral com endpoint exato, robots.txt, notas, termos e ações contextuais.
- Escape ou o botão de fechar encerra o drawer; o foco permanece dentro do painel enquanto estiver aberto.
- Remotive permanece bloqueada conforme o estado de conformidade registrado. Nenhuma fonte é habilitada pelo redesign.
- Verificação do robots.txt não substitui leitura manual de documentação, termos, limites e atribuição.

## Acessibilidade e responsividade

- Landmarks semânticos, link para pular conteúdo, foco visível, aria-current, aria-pressed, diálogos rotulados e anúncios com aria-live.
- Navegação por teclado, Meta+K / Ctrl+K, Escape e prefers-reduced-motion.
- Layout fluido para desktop, tablet e mobile.
- Os pares de cores foram definidos para leitura de alto contraste; uma declaração formal WCAG 2.2 AA ainda exige auditoria de todos os estados em navegador e tecnologia assistiva.

## Contratos preservados

Nenhuma alteração em Python, modelos, banco, migrations, rotas, payloads POST, chamadas externas, critérios de matching ou política de conformidade. Os filtros são client-side. Não foram adicionados favoritos persistidos, candidatura interna, busca agendada nem integrações extras.
