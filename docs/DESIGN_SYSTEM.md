# Sistema visual do JobMatch

## Direção

Interface editorial e objetiva. O percurso é Perfil → Revisão e aprovação → Fontes → Oportunidades. Estados de funcionalidades não implementadas permanecem informativos, sem simular ações.

Implementação com HTML semântico, Jinja2, CSS moderno e JavaScript leve, sem fontes remotas, bibliotecas pesadas, imagens de terceiros, analytics ou rastreadores.

## Tokens

| Token | Claro | Escuro | Uso |
|---|---|---|---|
| Fundo | #F7F7F2 | #111B16 | Fundo geral |
| Superfície | #FFFFFF | #1B2922 | Formulários e painéis |
| Texto primário | #17251F | #F2F4ED | Títulos e conteúdo |
| Texto secundário | #526157 | #C0CBC1 | Ajuda e descrições |
| Texto terciário | #59685D | #AAB8AC | Rótulos |
| Borda | #C5CEC5 | #405047 | Divisores e controles |
| Azul | #2946B8 | #AAB9FF | Ações e links |
| Verde-oliva | #536A16 | #D9FF43 | Acento editorial |
| Sucesso | #17643A | #8BD4A5 | Aprovação |
| Aviso | #805000 | #F3CB79 | Pendências |
| Erro | #963B32 | #FF9D87 | Erros |
| Informação | #244D85 | #A6C9FF | Orientações |
| Bloqueado | #8B2F2A | #FF9D87 | Fonte desautorizada |

### Contraste de texto sobre branco

Razões de contraste calculadas para os tokens do tema claro, arredondadas a duas casas. Todos os pares abaixo passam o mínimo WCAG AA de 4,5:1 para texto normal.

| Primeiro plano | Contraste |
|---|---:|
| Texto primário #17251F | 15,90:1 |
| Texto secundário #526157 | 6,55:1 |
| Texto terciário #59685D | 5,89:1 |
| Azul #2946B8 | 7,89:1 |
| Sucesso #17643A | 7,19:1 |
| Aviso #805000 | 6,85:1 |
| Erro #963B32 | 7,07:1 |
| Informação #244D85 | 8,48:1 |
| Bloqueado #8B2F2A | 8,27:1 |

Estados usam rótulos e símbolos além da cor. Contrastes de componentes e todos os pares do tema escuro ainda precisam de auditoria completa em navegador.

## Tipografia

- Corpo: Inter, com fallbacks Avenir Next, Avenir, Segoe UI e sans-serif.
- Destaques: Georgia / Times New Roman em itálico.
- Endpoints e detalhes técnicos: fonte monoespaçada do sistema.
- Escala fluida via clamp(), títulos com text-wrap: balance e parágrafos com text-wrap: pretty.
- Letter-spacing de títulos limitado a -0.02em.

## Espaçamento e layout

- Unidade base de 4 px; passos recorrentes de 8 px.
- Container principal máximo de 1240 px.
- Breakpoints: 1024 px, 760 px e 420 px, com composição fluida para 360, 390, 768, 1024 e 1440 px.
- Alvos de botões com altura mínima de 44 px; foco visível e estado desabilitado perceptível.

## Acessibilidade implementada

- Link para pular ao conteúdo, landmarks header/nav/main/footer e aria-current na navegação.
- Menu móvel com aria-expanded; alternância de tema com nome acessível.
- Stepper visual, etapas anunciadas pelo foco na legenda e validação inline.
- Erros com role=alert; estado de mensagens/toasts com aria-live.
- Upload associado a label, acessível por teclado e por arrastar/soltar.
- Filtros e accordions nativos de teclado; retorno anunciado ao copiar endpoint.
- Foco visível, informação de status com texto e símbolo, tema do sistema e alternância manual.
- Respeito a prefers-reduced-motion.

## Limites e pendências do MVP

- O rascunho usa localStorage para campos textuais; o arquivo de currículo nunca entra nesse armazenamento.
- O formulário continua enviando todos os campos em uma requisição para manter o contrato do backend.
- Pesquisa manual e automática continuam sem conectores de coleta implementados.
- A fonte só pode ser aprovada com robots.txt permitido no endpoint exato e confirmações manuais existentes no backend.
- O MVP salva uma confirmação conjunta de documentação e Termos; não registra provas independentes por subitem.
- Não há formulário de credenciais no catálogo. Segredos não devem ser armazenados em campos improvisados.
- Auditoria com leitores de tela, Lighthouse e testes reais em dispositivos continua pendente; não declarar conformidade integral WCAG 2.2 AA antes desses testes.
