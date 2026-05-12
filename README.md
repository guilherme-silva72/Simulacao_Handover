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
python3 main.py --modo gui --mobilidade rwp_codigo
python3 main.py --modo gui --mobilidade rwp_linear
python3 main.py --modo console --mobilidade manual
python3 main.py --modo console --mobilidade rwp_codigo
python3 main.py --modo console --mobilidade rwp_linear
python3 main.py --modo console --mobilidade rwp_linear --limite-duplas-destino 10
```

- `--modo gui`: abre a interface grafica.
- `--modo console`: roda sem GUI.
- `--mobilidade manual`: usa destinos informados manualmente.
- `--mobilidade rwp_codigo`: usa o modelo RWP atual do codigo.
- `--mobilidade rwp_linear`: usa o RWP com waypoints restritos a reta entre as duas torres.
- `--limite-duplas-destino N`: encerra a simulacao ao atingir `N` duplas de destinos, em vez de usar o tempo como criterio principal.

No modo console com `--mobilidade rwp_linear` e `--limite-duplas-destino N`,
o projeto usa a classe `MonteCarlo`, que sorteia dois pontos na reta do
`rwp_linear` e decide se houve handover sem simular o deslocamento.

Nesse modo, sao executadas 10 rodadas independentes com `N` duplas em cada
rodada, sempre usando os parametros de `config_geral_torres` e das
torres/usuarios definidos em `config.json`. Ao final, salva um arquivo `.txt`
com os handovers de cada rodada, media e desvio padrao.
