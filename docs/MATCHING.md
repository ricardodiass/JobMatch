# Motor de compatibilidade

O motor recebe o perfil YAML aprovado e uma vaga normalizada. Ele é independente das fontes de coleta e pode ser testado sem rede.

## Pesos padrão

Os pesos ficam em `config/matching.yaml`:

| Critério | Peso |
|---|---:|
| Tecnologias | 35% |
| Atividades e responsabilidades | 25% |
| Nível de experiência | 15% |
| Localização e modalidade | 15% |
| Formação acadêmica | 10% |

A soma deve ser exatamente 100. Valores inválidos interrompem o cálculo para evitar pontuações inconsistentes.

## Evidências de tecnologia

Cada tecnologia exigida pela vaga é comparada com as competências do perfil:

- `comprovada`: 1,00 — linguagem principal identificada em repositório público próprio.
- `referenciada_em_projeto`: 0,85 — aparece em descrição, tópico ou README de projeto.
- `declarada`: 0,65 — aparece somente no currículo.
- Ausente: 0,00.

Esses fatores também ficam no arquivo de configuração. Sinônimos iniciais incluem `k8s`/Kubernetes, Postgres/PostgreSQL, NodeJS/Node.js e JS/JavaScript.

## Similaridade de atividades

O motor usa cobertura de palavras-chave normalizadas, com stopwords e sinônimos configuráveis. Experiência e atividades do perfil, além de metadados públicos dos repositórios, podem fornecer contexto. Objetivos profissionais e prioridades são interesses declarados e não contam como experiência demonstrada. O método não é análise semântica e pode deixar passar equivalências de contexto; por isso, palavras coincidentes e ausentes ficam no resultado.

## Cobertura de informações (matching v2)

A nota final é normalizada apenas pelos critérios que a descrição da vaga efetivamente informa. Critérios ausentes recebem `available: false` e não contribuem com 100 pontos artificiais.

A cobertura é a soma dos pesos dos critérios disponíveis, expressa de 0% a 100%. Exemplo: se a vaga informa tecnologias e modalidade/localidade, a cobertura é 50% com os pesos padrão. A nota representa compatibilidade considerando somente o conteúdo conhecido; a cobertura indica quanto do modelo pôde ser avaliado.

Quando nenhum critério estruturado está disponível, a nota fica em 0 e a explicação informa que os dados são insuficientes. Isso não significa incompatibilidade: significa ausência de dados para avaliar.

As evidências de tecnologia foram calibradas para evitar equivalência entre linguagem principal encontrada em repositório, referência em projeto e competência apenas declarada no currículo. Uma linguagem principal é uma evidência pública de uso no repositório, não uma certificação de domínio profissional.

## Recálculo local

O serviço `profile_matcher.py` carrega o YAML apenas quando ele contém `profile_status: approved` e o registro local de perfil também está aprovado. A ação do painel recalcula anúncios já presentes no SQLite, ignora anúncios marcados como duplicatas de outro anúncio e atualiza a nota e o detalhamento de critérios.

Esse fluxo não consulta fontes externas. A coleta de vagas é uma etapa separada e continuará bloqueada até uma fonte passar pela política de conformidade.

## Informações ausentes

Quando uma vaga não informa um critério, esse critério não reduz a nota. Quando o perfil não contém dados para um requisito informado, o cálculo usa uma pontuação parcial ou zero, conforme o critério. O sistema não inventa dados que não constam do perfil.

## Formato esperado da vaga

```python
job = {
    "title": "Analista de Infraestrutura Júnior",
    "technologies": ["Linux", "Docker", "Kubernetes"],
    "activities": ["monitoramento", "automação", "suporte"],
    "level": "junior",
    "work_mode": "hibrido",
    "locations": ["Brasília - DF"],
    "education_requirements": ["Tecnologia da Informação"],
}
```

A nota resultante mede compatibilidade entre o perfil e a descrição da vaga, não a chance de contratação.


## Filtros de oportunidades

Os filtros de nível, modalidade, cidade/região e compatibilidade são aplicados localmente no navegador sobre os resultados já carregados. A faixa salarial só é aplicada quando o usuário informa um limite; nesse caso, o anúncio precisa informar salário e a mesma moeda selecionada. O JobMatch não converte moedas nem presume valores para vagas sem salário publicado. Os filtros não fazem novas consultas às fontes.
