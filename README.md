# Simulacao_Handover

## Execucao

O ponto de entrada da simulacao e `main.py`.

Por padrao, a execucao inicia em modo GUI com mobilidade manual:

```bash
python3 main.py
```

Opcoes disponiveis:

```bash
python3 main.py --modo gui --mobilidade manual
python3 main.py --modo gui --mobilidade rwp_2d
python3 main.py --modo gui --mobilidade rwp_codigo
python3 main.py --modo gui --mobilidade rwp_linear
python3 main.py --modo gui --mobilidade estatico --fading-sigma-db 4
python3 main.py --modo console --mobilidade manual
python3 main.py --modo console --mobilidade rwp_2d
python3 main.py --modo console --mobilidade rwp_codigo
python3 main.py --modo console --mobilidade rwp_linear
python3 main.py --modo console --mobilidade estatico --fading-sigma-db 4 --duracao-segundos 60
python3 main.py --modo console --mobilidade estatico --posicao-estatica 1000,5000 --fading-sigma-db 4 --fading-tau-s 1 --duracao-segundos 60
python3 main.py --modo console --mobilidade rwp_2d --limite-duplas-destino 10
python3 main.py --modo console --mobilidade rwp_linear --limite-duplas-destino 10
python3 main.py --modo console --matriz-monte-carlo --limite-duplas-destino 10
python3 main.py --modo console --matriz-monte-carlo --limite-duplas-destino 10 --fading-sigma-db 4
python3 main.py --modo console --varredura-sigma-fading-2d --limite-duplas-destino 10
python3 main.py --modo console --temporal-fading --temporal-trajetoria 2d_config --fading-sigma-db 4
python3 main.py --modo console --varredura-sigma-temporal --temporal-trajetoria 2d_config
python3 main.py --modo console --varredura-sigma-borda-estatica --duracao-segundos 60
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_2d --fading-sigma-db 4 --duracao-segundos 60
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_2d --fading-sigma-db 4 --tradicional-rodadas 100000
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_linear --fading-sigma-db 4 --duracao-segundos 60
python3 main.py --modo console --linear-parado-fading --fading-sigma-db 4 --duracao-segundos 60
python3 main.py --modo console --linear-parado-fading --posicao-estatica 1000,5000 --fading-sigma-db 4 --duracao-segundos 60
```

- `--modo gui`: abre a interface grafica.
- `--modo console`: roda sem GUI.
- `--mobilidade manual`: usa destinos informados manualmente.
- `--mobilidade rwp_2d`: usa o RWP em toda a BoundingBox e tambem identifica explicitamente o Monte Carlo 2D.
- `--mobilidade rwp_codigo`: alias compativel do mesmo modo `rwp_2d`.
- `--mobilidade rwp_linear`: usa o RWP com waypoints restritos a reta entre as duas torres.
- `--mobilidade estatico`: mantem a UE parada durante toda a simulacao. Na GUI, clique no mapa para reposicionar a UE; no console, use `--posicao-estatica`.
- `--posicao-estatica x,y`: define a posicao inicial da UE no modo estatico. Sem esse argumento, a UE fica no centro da BoundingBox; no modo `--linear-parado-fading`, fica no meio das duas primeiras torres.
- `--fading-sigma-db S`: ativa fading gaussiano simples com desvio padrao `S` dB, somado ao RSRP de cada medicao.
- `--fading-tau-s T`: define o tempo de correlacao do fading em segundos. Use `0` para fading independente a cada medicao.
- `--fading-seed SEED`: fixa a seed do fading para repetir a mesma sequencia de amostras.
- `--sem-fading`: desativa o fading mesmo que ele esteja habilitado em `config.json`.
- `--duracao-segundos T`: sobrescreve a duracao total da simulacao para a execucao atual.
- `--limite-duplas-destino N`: encerra a simulacao ao atingir `N` duplas de destinos, em vez de usar o tempo como criterio principal.
- `--matriz-monte-carlo`: executa as combinacoes do estudo 2x2x2, isto e, modelo linear/2D x com/sem fading x com/sem histerese+TTT, sempre usando a mesma quantidade de duplas por rodada dada em `--limite-duplas-destino`.
- `--varredura-sigma-fading-2d`: executa somente cenarios 2D com fading para cada valor de `fading.sigmas_db` no `config.json`, comparando com histerese+TTT e sem histerese+sem TTT.
- `--temporal-fading`: executa o simulador temporal barato, com estado de celula, fading AR(1), TTT acumulado no tempo e deteccao temporal de ping-pong.
- `--varredura-sigma-temporal`: executa o simulador temporal barato para cada valor de `fading.sigmas_db`, comparando com histerese+TTT e sem histerese+sem TTT.
- `--varredura-sigma-borda-estatica`: executa a UE parada perto da borda A3 entre as duas primeiras torres, variando somente `fading.sigmas_db`.
- `--borda-offset-db X`: define quantos dB antes da borda A3 a UE fica no modo `--varredura-sigma-borda-estatica`. Padrao: `1.0`.
- `--temporal-trajetoria M`: escolhe a trajetoria do simulador temporal barato: `estatico`, `linear` ou `2d_config`.
- `--temporal-repeticoes N`: repete os modos temporais com seeds diferentes. Padrao: `1`.
- `--simulacao-tradicional`: executa o simulador completo passo a passo no console, usando `SimulationEngine.step()`, sem Monte Carlo e sem mapeamento probabilistico.
- `--tradicional-repeticoes N`: repete a simulacao tradicional. Padrao: `1`.
- `--tradicional-rodadas N`: no modo tradicional, para quando o modelo de mobilidade tiver escolhido `N` posições de destino. Quando usado, substitui `--duracao-segundos` apenas nesse modo.
- `--tradicional-log-intervalo N`: imprime somente o progresso de destinos a cada `N` passos no modo tradicional por destinos. Padrao: `10000`; use `0` para desativar.
- `--linear-parado-fading`: executa a UE parada no modelo linear e compara duas configuracoes: com histerese+TTT e sem histerese+sem TTT.

No modo console com `--mobilidade rwp_2d` e `--limite-duplas-destino N`,
o projeto usa a classe `MonteCarlo`, que sorteia pontos uniformemente em toda a
BoundingBox do RWP 2D e decide se houve ping-pong sem simular o deslocamento.

No modo console com `--mobilidade rwp_linear` e `--limite-duplas-destino N`,
o projeto tambem usa a classe `MonteCarlo`, mas restrita a reta do
`rwp_linear`.

Nesse modo, sao executadas 10 rodadas independentes com `N` duplas em cada
rodada, sempre usando os parametros de `config_geral_torres` e das
torres/usuarios definidos em `config.json`. Ao final, salva um arquivo `.txt`
com os handovers de cada rodada, media e desvio padrao.

Quando `--fading-sigma-db S` e usado junto com `--matriz-monte-carlo`, a matriz
inclui cenarios com fading habilitado usando esse sigma e cenarios sem fading
com `sigma=0`.
Nos cenarios Monte Carlo com fading, os pontos candidatos continuam seguindo a
geometria do modelo, mas a confirmacao de handover e ponderada por uma
probabilidade `P_HO` calculada a partir de `sigma`, `A3_margem` e TTT.

Para estudar a sensibilidade do 2D ao sigma do fading, configure a lista
`fading.sigmas_db` no `config.json` e rode:

```bash
python3 main.py --modo console --varredura-sigma-fading-2d --limite-duplas-destino 100000
```

Esse modo gera uma tabela `.csv` em `resultados/varredura_sigma_2d/`
com duas configuracoes para cada sigma: com histerese+TTT e sem
histerese+sem TTT.

Quando o objetivo for medir handovers temporais reais sob fading, use o modo
temporal barato:

```bash
python3 main.py --modo console --temporal-fading --temporal-trajetoria 2d_config --fading-sigma-db 4 --fading-tau-s 1
```

Ele precomputa o RSRP base da trajetoria e, no loop temporal, atualiza apenas o
fading, o estado da celula, o TTT acumulado e a deteccao de ping-pong. Para
comparar varios sigmas com estado temporal:

```bash
python3 main.py --modo console --varredura-sigma-temporal --temporal-trajetoria 2d_config --temporal-repeticoes 3
```

Quando o objetivo for rodar a simulacao tradicional completa, passo a passo,
sem a aproximacao por rodadas do Monte Carlo, use:

```bash
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_2d --fading-sigma-db 4 --fading-tau-s 1 --duracao-segundos 1000
```

Tambem e possivel parar por quantidade de destinos escolhidos pelo modelo de
mobilidade:

```bash
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_2d --fading-sigma-db 4 --fading-tau-s 1 --tradicional-rodadas 100000
```

Para acompanhar execucoes longas, ajuste o intervalo de log:

```bash
python3 main.py --modo console --simulacao-tradicional --mobilidade rwp_2d --fading-sigma-db 4 --fading-tau-s 1 --tradicional-rodadas 100000 --tradicional-log-intervalo 5000
```

Para estudar especificamente o efeito de sigma perto da borda de handover:

```bash
python3 main.py --modo console --varredura-sigma-borda-estatica --fading-tau-s 1 --duracao-segundos 1000
```

Esse modo move a UE, mede o sinal, atualiza o fading, processa A2/A3/A5,
acumula TTT e executa handovers a cada chamada de `SimulationEngine.step()`.
Ao final, gera uma tabela `.csv` em `resultados/tradicional/`.

As execucoes que produzem resultados em arquivo usam a estrutura:

```text
resultados/
  monte_carlo/
  matriz_monte_carlo/
  varredura_sigma_2d/
  temporal_fading/
  varredura_sigma_temporal/
  tradicional/
  borda_estatica_sigma/
  linear_parado_fading/
  tabela_cenarios/
  json_cenarios/
```

Cada execucao salva uma tabela CSV na pasta correspondente ao tipo de execucao.

## Cenarios por JSON

Para configurar matrizes de cenarios, prefira JSON:

```bash
python3 main.py --modo console --json-cenarios cenarios/cenarios_exemplo.json
```

Para estudos controlados de uma variavel por vez, ha dois arquivos padrao:

```text
cenarios/cenario_padrao_base.json
cenarios/cenario_padrao_variaveis_isoladas.json
```

O primeiro roda apenas o cenario base. O segundo parte desse mesmo cenario e
altera, em blocos separados, apenas uma variavel por vez: `sigma_db`,
`histerese`, `ttt`, `delta_t_s`, `tempo_estabilidade_s` e
`velocidade_ue_ms`.

Exemplo:

```json
{
  "cenarios": [
    {
      "cenario": "temporal_json_exemplo",
      "modo_execucao": "temporal",
      "mobilidade": "2d_config",
      "sigma_db": [4, 50],
      "histerese": ["padrao", false, 1.0],
      "ttt": ["padrao", false, 0.16],
      "duracao_s": 10,
      "repeticoes": 1
    }
  ]
}
```

Arrays sao expandidos em multiplas execucoes. `histerese` e `ttt` aceitam:

```text
"padrao" ou true: usa o valor do config.json
false: usa 0
numero inteiro ou float: usa esse valor diretamente
```

Campos comuns:

```text
cenario, modo_execucao, mobilidade, sigma_db, histerese, ttt,
duracao_s, rodadas, repeticoes, tau_s, desvanecimento,
delta_t_s, tempo_estabilidade_s, velocidade_ue_ms, seed_base, torres_aleatorias,
reposicionar_torres_a_cada_rodadas, distancia_min_torres_m,
distancia_max_torres_m, a3_margem_db, ttt_s
```

`delta_t_s` define a granularidade temporal da simulacao. Tambem pode ser
escrito como `granularidade_tempo_s`, `granularidade_s` ou `passo_tempo_s`.

`tempo_estabilidade_s` define por quanto tempo um valor de fading fica congelado
antes de ser sorteado/atualizado novamente. Tambem pode ser escrito como
`estabilidade_s`, `fading_estabilidade_s`, `hold_s` ou `sample_hold_s`.
Esse parametro e diferente de `tau_s`: `tau_s` controla a memoria AR(1) entre
um valor de fading e o proximo; `tempo_estabilidade_s` controla de quanto em
quanto tempo essa atualizacao acontece.

`velocidade_ue_ms` sobrescreve a velocidade do UE em metros por segundo para
a linha do cenario. Tambem pode ser escrito como `velocidade_ue`,
`ue_velocidade`, `ue_velocidade_ms` ou `velocidade`. Como os outros campos do
JSON, aceita lista para varredura, por exemplo `"velocidade_ue_ms": [5, 20, 40]`.

`seed_base` fixa a aleatoriedade do experimento. Em execucoes com
`repeticoes > 1`, a repeticao 1 usa `seed_base`, a repeticao 2 usa
`seed_base + 1`, e assim por diante. Todos os cenarios expandidos pelo mesmo
JSON usam a mesma sequencia de seeds, o que permite comparar parametros como
TTT e histerese sobre trajetorias pareadas.

`torres_aleatorias: true` sorteia novas posicoes para as torres antes de cada
execucao/repeticao do cenario. Por padrao, o sorteio acontece em torno do
centro das torres configuradas e usa:

```text
distancia_min_torres_m = 600
distancia_max_torres_m = 1100
```

No contexto de handover, `600 m` evita torres quase coincidentes, onde uma
geometria domina demais e a fronteira de handover fica pouco informativa.
`1100 m` evita torres longe demais para a configuracao atual: a `BoundingBox`
do RWP depende da intersecao entre os circulos de cobertura das duas primeiras
torres; se a distancia passa muito do raio de intersecao, o estudo deixa de
medir handover em zona de competicao e passa a quebrar por falta de overlap.

`reposicionar_torres_a_cada_rodadas` controla por quantas repeticoes a mesma
topologia e reutilizada. Com `1`, cada repeticao sorteia uma nova topologia.
Com `3`, as repeticoes 1-3 usam a mesma topologia, as repeticoes 4-6 usam outra,
e assim por diante. O CSV detalhado registra `posicoes_torres` e
`distancias_torres_m` para auditar cada sorteio.

Quando `repeticoes > 1`, alem da tabela detalhada, o modo JSON tambem salva
um arquivo `resumo_json_cenarios_*.csv` com medias e desvios padrao por
combinacao de parametros.

O JSON tambem aceita `workers_json` no topo do arquivo para executar cenarios
independentes em paralelo. Exemplo:

```json
{
  "workers_json": 4,
  "cenarios": []
}
```

Durante a execucao, os resultados sao escritos incrementalmente em um arquivo
`checkpoint_*.csv` na pasta de resultados. Se a execucao for interrompida, o
mesmo comando reaproveita esse checkpoint e pula os cenarios ja concluidos.

`modo_execucao` aceita `temporal`, `tradicional`, `monte_carlo` e
`borda_estatica`. O resultado final fica em `resultados/json_cenarios/` e
gera uma tabela enxuta com parametros do experimento, totais e taxas principais:

```text
ping_pongs_por_rodada
ping_pongs_por_handover
percentual_ping_pongs_por_handover
```

CSV tambem continua disponivel:

```bash
python3 main.py --modo console --tabela-cenarios cenarios_exemplo.csv
```

## Fading e UE parada

O fading gaussiano simples adiciona um ruido em dB ao sinal medido:

```text
RSRP_medido = RSRP_base + Normal(0, sigma)
```

Ele pode ser configurado no `config.json`:

```json
"fading": {
  "habilitado": false,
  "sigma_db": 0.0,
  "sigmas_db": [0.0, 2.0, 4.0, 6.0, 8.0],
  "tempo_correlacao_s": 0.0,
  "tempo_estabilidade_s": 0.0,
  "seed": null
}
```

ou diretamente pela linha de comando com `--fading-sigma-db`.

Para estudar handovers causados apenas pela variacao do sinal, use a mobilidade
estatica:

```bash
python3 main.py --modo console --mobilidade estatico --posicao-estatica 1000,5000 --fading-sigma-db 4 --fading-tau-s 1 --duracao-segundos 60
```

Na GUI:

```bash
python3 main.py --modo gui --mobilidade estatico --fading-sigma-db 4
```

Nesse modo, a UE nao se desloca. Na GUI, o clique no mapa reposiciona a UE.
No console, `--posicao-estatica x,y` define a posicao; se omitido, a UE inicia
no centro da BoundingBox.

Para comparar diretamente o caso linear parado com e sem histerese/TTT:

```bash
python3 main.py --modo console --linear-parado-fading --fading-sigma-db 4 --fading-tau-s 1 --duracao-segundos 60
```

Essa execucao roda dois cenarios no mesmo ponto:

- `linear_parado_com_histerese_ttt`: usa `A3_margem` e `ttt_padrao_segundos` do `config.json`.
- `linear_parado_sem_histerese_ttt`: usa `A3_margem=0` e `ttt_padrao_segundos=0`.

Tambem e possivel fixar o ponto:

```bash
python3 main.py --modo console --linear-parado-fading --posicao-estatica 1000,5000 --fading-sigma-db 4 --duracao-segundos 60
```
