# Painel APS — demonstração (Gerentivo)

Painel web de demonstração com **dados públicos** da Atenção Primária à Saúde, parametrizado por código IBGE.

- Página: https://gerentivo-ui.github.io/painel-aps/?ibge=310620
- Coleta: `python coletar.py 310620 --ano 2026` (gera `dados/{ibge6}/dados.json`)
- Conferência de BH: `python testar.py`
- Atualização: workflow **Coletar dados** (dia 6 de cada mês ou manual, informando os códigos IBGE)

Fontes: CNES, SIAPS (painéis públicos), Relatório APS e Fundo Nacional de Saúde. As telas 4 (ranking) e 5 (busca ativa) usam **dados fictícios** marcados como exemplo. Nenhum dado pessoal real é publicado.

A API do CNES recusa conexões de fora do Brasil; quando ela não responde, o script usa a cópia em `cache_cnes/{ibge6}.json`.

Não é publicação oficial de prefeitura. Responsável: Gilmar Sousa — Gerentivo Tecnologia.
