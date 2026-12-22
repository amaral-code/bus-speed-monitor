# Bus speed monitor: which stretches of Rio's bus corridors to fix first

**The operator of a bus corridor has money to fix a few stretches. Which ones?** The metric that moves is the speed of the bus, and with it how many buses are needed for the same timetable.

[**Open the dashboard**](https://amaral-code.github.io/bus-speed-monitor/) · [Decisions](docs/decisions.md) · [Data dictionary](docs/data-dictionary.md) · [Resumo em português](#resumo-em-português)

[![CI](https://github.com/amaral-code/bus-speed-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/bus-speed-monitor/actions/workflows/ci.yml)

![Dashboard: speed of each stretch on the map, by hour and against the timetable](docs/images/dashboard.png)

## Executive summary

First results: 16 thousand km of trips measured on the morning of Tuesday, 22 December 2026, from 7:36 to 9:00. **The afternoon peak is not in this study yet**; the collector is still running.

1. **The bus runs at 30 km/h, and the corridor makes the difference.** TransBrasil runs at 39 km/h and TransCarioca at 24, stops included.
2. **Five stretches, 7 km in total, hold 26 of the 355 buses that are running.** The worst is Bosque da Barra to Terminal Alvorada, at 12 km/h against 29 in the whole TransOeste. At the usual speed of their corridors, 15 of those buses would be free to run more trips.
3. **The timetable is right for most lines.** Only 3 of 29 are more than 10% slower than planned. Line 67 is the worst, 21% slower.

**Recommendation:** start with the access to Terminal Alvorada, where two of the five worst stretches meet. Then correct the timetable of lines 67, 68 and 42 instead of asking drivers for a time that the road does not allow.

## How it works

```mermaid
flowchart LR
  A[Open feed of the city<br/>one request a minute] --> B[Positions<br/>Parquet]
  G[GTFS: paths, stations<br/>and timetable] --> C
  B --> C[Speed by stretch,<br/>hour and direction]
  C --> D[Study with tests] --> E[Dashboard]
  C -. every working day, GitHub Actions .-> E
```

Each position is placed on the path of its corridor. The distance between two positions of the same bus is divided among the stretches it crossed. Speed is total distance over total time, so a stop at a station counts, as it does for the passenger.

The collector waits longer after each failure, skips repeated positions and writes down every request. It runs on GitHub in both peaks of every working day, and the dashboard updates by itself.

## Run it

Python 3.13. No account or key is needed for Rio.

```
pip install -r requirements.txt
python run.py --minutes 30     # collects, measures, writes the study and the dashboard
python run.py --minutes 0      # rebuilds everything from the stored speeds
pytest                         # invented buses with a known speed, no network
```

**São Paulo.** The network of São Paulo and the reader of its feed (SPTrans, Olho Vivo) are ready, but the feed needs a personal token. Put it in `SPTRANS_TOKEN` and run `python -m collect.run sao_paulo`. That reader has been tested only with stored answers, not with the live feed.

## Limits

- **One morning, three days before Christmas and in the school holidays.** Traffic is probably lighter than usual. Compare with the days added to the dashboard before spending money.
- Only BRT corridors, which have their own lanes. Buses in mixed traffic are slower.
- The last 300 m of each corridor and buses that stay parked are left out. Time lost inside a terminal does not appear.
- The study shows where the bus is slow, not why. A stretch can be slow because of traffic lights, crowded stations or a turn.
- Freed buses assume that a stretch reaches the usual speed of its corridor. It is a ceiling, not a forecast.

## Data

Positions: open feed of the BRT, City of Rio de Janeiro ([data.rio](https://www.data.rio/)). Paths, stations and timetable: the city's GTFS. Extracted on 2026-12-22. The positions identify vehicles, never people. Only speeds by stretch and hour are stored here.

## Resumo em português

**Pergunta:** quais trechos dos corredores de ônibus do Rio devem ser arrumados primeiro?

- Primeiros resultados, na manhã de 22/12/2026, das 7h36 às 9h: o ônibus anda a 30 km/h. A TransBrasil faz 39 e a TransCarioca, 24.
- Cinco trechos, 7 km no total, seguram 26 dos 355 ônibus em circulação. O pior é Bosque da Barra – Terminal Alvorada, a 12 km/h.
- Só 3 de 29 linhas andam mais de 10% abaixo do horário planejado.

**Recomendação:** começar pelo acesso ao Terminal Alvorada e corrigir o horário das linhas 67, 68 e 42.

O pico da tarde ainda não entrou: a coleta está em andamento. São Paulo está preparada, mas a fonte pede um token pessoal.
