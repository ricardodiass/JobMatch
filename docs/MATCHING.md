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

O MVP usa cobertura de palavras-chave normalizadas, com uma lista de stopwords e sinônimos configuráveis. Não é análise semântica e pode deixar passar equivalências de contexto; por isso, a explicação e as palavras coincidentes ficam no resultado.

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
