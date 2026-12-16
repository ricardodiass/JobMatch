# Design system — JobMatch

## Direção do produto

**Modern high-craft SaaS** com uma composição em Bento Grid, sidebar enxuta, header contextual e cards de leitura rápida. A interface prioriza a informação sem criar ações fictícias: compatibilidade é calculada somente a partir dos dados armazenados, e a pesquisa segue explicitamente em desenvolvimento enquanto os conectores não existem.

A implementação utiliza Jinja2, HTML semântico, CSS e JavaScript nativo. Não adiciona frameworks, fontes remotas, analytics ou rastreadores.

## Tokens de tema

| Token | Dark | Light | Uso |
|---|---|---|---|
| Fundo | #0B0E14 | #F8FAFC | Fundo principal |
| Superfície | #121722 | #FFFFFF | Cards, sidebar e controles |
| Superfície elevada | #161C2A → #121722 | #FFFFFF → #FBFCFF | Cards e painéis |
| Hover | #1A2233 | #F4F6FF | Superfície interativa |
| Texto primário | #F8FAFC | #111827 | Títulos e conteúdo |
| Texto secundário | #94A3B8 | #475569 | Descrições e labels |
| Texto terciário | #64748B | #64748B | Metadados |
| Borda | rgba(255,255,255,.08) | #E2E8F0 | Hairline padrão |
| Borda hover | rgba(129,140,248,.35) | #C7D2FE | Realce |
| Indigo | #6366F1 | #6366F1 | Identidade e estados ativos |
| Violeta | #8B5CF6 | #8B5CF6 | Acento |
| Excelente (85%+) | #10B981 | #047857 em texto | Match alto |
| Bom (65–84%) | #3B82F6 | #1D4ED8 em texto | Match intermediário |
| Regular (<65%) | #F59E0B | #92400E em texto | Match abaixo do ideal |
| Skill faltante | #F43F5E suave | #BE123C em texto | Alertas de requisito |

A CTA combina indigo e violeta com tons ajustados para manter legibilidade do texto branco. A semântica do match usa cores, percentuais e rótulos — não somente cor.

## Tipografia

- Interface e títulos: Inter, com fallback Avenir Next, Avenir e Segoe UI.
- Acentos editoriais: Georgia em itálico, usada pontualmente.
- Porcentagens, contadores e números: font-variant-numeric: tabular-nums.
- Títulos com letter-spacing: -0.02em e pesos entre 600 e 750.
- Endpoints e dados técnicos: pilha monoespaçada do sistema.

## Escala e superfícies

- Espaçamento em múltiplos de 4 px, com passos recorrentes de 8 px.
- Cards principais com raio de 16 px; controles com 12 px; tags e badges em pill.
- Gaps de 14–24 px em grids e espaçamento interno de 16–24 px.
- Bordas hairline e sombras de baixa intensidade no tema claro.
- No tema escuro, superfícies elevadas usam gradientes discretos e linha interna sutil; o preto puro não é utilizado.
- Transições de 200 ms com curva cubic-bezier(0.16, 1, 0.3, 1); hover eleva cards interativos em 2 px.
- Breakpoints: 1240 px, 1020 px, 820 px, 640 px e 390 px.

## Componentes

### Shell
- Sidebar fixa no desktop com estado ativo em fundo suave e indicador lateral.
- No mobile, sidebar recolhível com backdrop.
- Header contextual com estado de perfil, tema e pesquisa local de matches.
- Atalho ⌘K / Ctrl+K direciona o foco ao campo de pesquisa.

### Métricas
- Quatro KPIs: vagas armazenadas, compatibilidades calculadas, matches de 85%+ e fontes aptas.
- Não exibe variações percentuais, porque ainda não existe uma série temporal comparável.

### Match cards
- Anel SVG com score real persistido.
- Excelente: 85% ou mais; bom: 65% a 84%; regular: abaixo de 65%.
- Exibe requisitos identificados e pontos a desenvolver vindos do resultado salvo.
- Metadados só aparecem quando há valor no registro.
- A ação principal usa o link de candidatura existente; não há botão de favorito porque o modelo ainda não possui persistência para isso.
- Busca e filtros por faixa atuam somente no conjunto já carregado no navegador; não fazem chamadas de API.

### Catálogo de fontes
- Acordeões nativos, filtros existentes, links oficiais, estado do robots.txt e ações de revisão.
- Nenhuma fonte é ativada pelo redesign. Regras de conformidade continuam no backend.

## Estados e acessibilidade

- Link para pular ao conteúdo, landmarks semânticos, aria-current, botões rotulados e foco visível.
- Menu móvel com aria-expanded; tema com nome acessível.
- Filtros com aria-pressed; resultados vazios e feedback anunciados por aria-live.
- Preferência prefers-reduced-motion respeitada.
- Estados de compatibilidade sempre possuem número e rótulo textual.
- O backend é server-rendered e não possui carregamento assíncrono das vagas; por isso, não há skeleton falso. Formulários com ações POST exibem feedback de submissão.

## Contratos preservados

O redesign não altera Python, modelos, banco, rotas, requisições, parâmetros de formulário, chamadas à API, critérios de matching ou decisões de conformidade. Não adiciona endpoints, favoritos persistidos, candidaturas ou coleta. Os filtros de matches são puramente client-side.

## Auditoria pendente

Os tokens e os pares de texto principais foram escolhidos para contraste acessível, mas uma declaração formal de WCAG 2.2 AA exige auditoria em navegador, validação de todos os estados e testes com leitores de tela e dispositivos reais. Esses testes ainda precisam ser executados.
