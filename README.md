# Painel de Preços CEASA/PE para a feira de Carpina

Referência diária de preços de atacado para feirantes e quitandeiros de
**Carpina — Pernambuco**, a partir da cotação pública da CEASA/PE.

**[→ Abrir o painel](https://moronytorgano.github.io/ceasa-carpina/)**

Projeto de extensão universitária — Atividade Extensionista,
CST em Ciência de Dados, UNINTER.

---

## O problema

Os feirantes de Carpina vão à CEASA de Recife de madrugada, quase todos os
dias. São mais de 80 km de ida e volta, em veículos a diesel, com mão de obra
de carga. A decisão de ir — ou de pedir a um colega que traga — é tomada sem
saber o preço do dia.

O preço existe: a CEASA/PE publica a cotação no seu site. Mas é uma tabela
larga, pensada para quem está no computador, com 144 produtos e sete
categorias. Ninguém abre aquilo no celular às quatro da manhã.

Em entrevistas com dez feirantes e quitandeiros, nenhum conhecia a cotação
publicada. Todos disseram que consultá-la antes de sair pouparia uma ligação
para um colega no meio da negociação.

## O que este projeto faz

**1. Coleta** a cotação diária da CEASA/PE e guarda em CSV
(`coleta_ceasa_pe.py`).

**2. Publica um painel web** com os produtos do dia, busca por nome e aviso
quando a cotação exibida não é a de hoje (`gerar_painel.py` → `docs/`).

**3. Gera imagens para o WhatsApp** — cinco cartazes com 33 produtos
selecionados pelos próprios feirantes, com foto do produto e os três preços
(`gerar_imagens_zap.py`).

O painel é para quem vai consultar. A imagem é para quem recebe sem pedir,
no grupo, antes de sair de casa. Foram os feirantes que pediram a imagem com
foto — disseram que identificam o produto pela foto, não pelo nome técnico da
cotação.

## O que descobrimos sobre a fonte

Processar a série de 2026 inteira revelou três coisas que não estão
documentadas em lugar nenhum e que qualquer um que use esses dados precisa
saber:

### O "preço mais comum" é a moda, não a média

A coluna `prmcom` da CEASA é o **preço mais praticado** — o valor que mais se
repetiu nas negociações do dia. Não é a média entre mínimo e máximo.

Medido sobre os **47.507 registros válidos** da série de 2026: `prmcom`
coincide com o **mínimo em 53%** dos casos e com o **máximo em 52%**; fica
estritamente entre os dois em apenas **24%**. Uma média se distribuiria pelo
meio. Essa gruda nos extremos.

Isso importa: calcular `(mínimo + máximo) ÷ 2` e chamar de "preço médio"
produz um número que a fonte não publica e que não corresponde a negociação
nenhuma.

### O calendário de publicação não é uniforme

| Categoria | Dias |
|---|---|
| Hortaliças, frutas, carnes, cereais, aves, pescados | segunda a sexta |
| Flores | terça, quinta e sábado |
| Qualquer categoria | nada aos domingos |

As únicas ausências em dia útil ao longo do ano foram feriados.

O fim de semana é o detalhe que mais pesa: **sábado e domingo são os dias de
feira**. Quem consulta no sábado está vendo o preço de sexta. Por isso o
painel avisa, em vez de deixar o usuário supor que o número é de hoje.

### 14% das linhas são R$ 0,00

A CEASA publica a linha do produto mesmo quando não houve negócio naquele
dia — e aí os três preços saem zerados. São **5.257 de 37.648 linhas de
hortifrúti, 14%**. Quem lê o CSV sem tratar isso mostra preço zero ao usuário.

Pelo mesmo motivo, o mesmo produto aparece várias vezes no mesmo dia, uma
por **procedência**. Em 15/12/2026, a cebola pera tinha três linhas: Argentina
e Rio Grande do Sul zeradas, e PE-BA-RN a R$ 140. Só a regional estava sendo
negociada. Os geradores deste projeto preferem a procedência regional e
mostram qual é.

## Como rodar

Requer Python 3.10 ou mais novo.

```bash
pip install -r requirements.txt
```

**Coletar a cotação** (o cache de HTML evita recoletar o que já se tem):

```bash
python coleta_ceasa_pe.py --inicio 01/01/2026 --fim 17/12/2026
python coleta_ceasa_pe.py --listar-categorias
python coleta_ceasa_pe.py --inicio 01/01/2026 --fim 17/12/2026 --so-parsear
```

**Gerar o painel web:**

```bash
python gerar_painel.py                 # cotação de hoje, sai em docs/
python gerar_painel.py --data 15/12/2026
```

**Gerar as imagens do WhatsApp:**

```bash
python gerar_imagens_zap.py --csv dados/cotacoes_ceasa_pe.csv
python gerar_imagens_zap.py --csv dados/cotacoes_ceasa_pe.csv --data 15/12/2026
```

As fotos dos produtos ficam em `fotos/`, nomeadas pelo apelido que aparece na
lista `GRUPOS` dentro do script. Produto sem foto sai com um ícone neutro — o
preço continua correto.

## Estrutura

```
coleta_ceasa_pe.py      coletor, com cache de HTML e retomada
gerar_painel.py         painel web  → docs/
gerar_imagens_zap.py    cinco imagens para WhatsApp
dados/                  a série coletada, em CSV
fotos/                  fotos dos produtos, tiradas na feira
docs/                   o que o GitHub Pages publica
```

## Dados e licença

A cotação é **dado público da CEASA/PE**, obtido de
<https://www.ceasape.org.br/cotacao/>. Este projeto não é afiliado à CEASA/PE.

Os preços são de **atacado**, por embalagem fechada ou por quilo conforme o
produto. O valor efetivo de compra sai da negociação e varia com quantidade e
qualidade.

O código está sob licença MIT (ver `LICENSE`). As fotos dos produtos foram
tiradas por Morony Ciríaco nas bancas de Carpina.

## Autoria

Morony Torgano Andrade Ciriaco — RU 4573243
CST em Ciência de Dados, UNINTER
Carpina — Pernambuco, 2026
