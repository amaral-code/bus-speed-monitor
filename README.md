# Bus speed monitor: which stretches of Rio's bus corridors to fix first

**The operator of a bus corridor has money to fix a few stretches. Which ones?** The metric that moves is the speed of the bus, and with it how many buses are needed for the same timetable.

[**Open the dashboard**](https://amaral-code.github.io/bus-speed-monitor/) · [Decisions](docs/decisions.md) · [Data dictionary](docs/data-dictionary.md) · [Resumo em português](#resumo-em-português)

[![CI](https://github.com/amaral-code/bus-speed-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/bus-speed-monitor/actions/workflows/ci.yml)

![Dashboard: speed of each stretch on the map, by hour and against the timetable](docs/images/dashboard.png)

## Executive summary

91 thousand km of trips measured on Tuesday, 22 December 2026, from 7:36 to 19:08, with one request a minute.

1. **The problem is the place, not the hour.** Buses run at 30 km/h in the morning peak, 28 at midday and 29 in the afternoon peak, stops included. The mix of lines changes during the day, and that hides part of the effect. With each line compared only with itself, the afternoon peak is 3% slower than midday and the morning peak is 2% faster.
2. **Five stretches hold 26 of the 362 buses that run in the afternoon peak**, and 27 of 363 in the morning. At the usual speed of their corridors, 14 of the 26 would be free to run more trips. Two stretches are among the five worst in the morning, at midday and in the afternoon, and both touch Terminal Alvorada. The worst is Bosque da Barra to Terminal Alvorada, at 11 km/h against 28 in the whole TransOeste.
3. **The timetable is wrong for the same three lines all day.** Lines 42, 67 and 68 are more than 10% slower than planned in the three periods. The other 28 lines of the afternoon peak are not.

**Recommendation:** start with the access to Terminal Alvorada, on both sides. The gain is there all day, so a fix that works only in peak hours, such as a reversible lane or extra agents, would leave part of it behind. Then correct the timetable of lines 42, 67 and 68 instead of asking drivers for a time that the road does not allow.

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

- **One day, three days before Christmas and in the school holidays.** Traffic is probably lighter than usual, and the peak may be worse in a normal week. Compare with the days added to the dashboard before spending money.
- Only BRT corridors, which have their own lanes. Buses in mixed traffic are slower.
- The last 300 m of each corridor and buses that stay parked are left out. Time lost inside a terminal does not appear.
- The comparison of each line with itself covers 84% of the bus-hours of the afternoon peak, and it has no interval. By corridor and direction, with intervals, 2 of 8 are slower in the afternoon peak than at midday and none in the morning.
- The study shows where the bus is slow, not why. A stretch can be slow because of traffic lights, crowded stations or a turn.
- Freed buses assume that a stretch reaches the usual speed of its corridor. It is a ceiling, not a forecast.

## Data

Positions: open feed of the BRT, City of Rio de Janeiro ([data.rio](https://www.data.rio/)). Paths, stations and timetable: the city's GTFS. Extracted on 2026-12-22. The positions identify vehicles, never people. Only speeds by stretch and hour are stored here.

## Resumo em português

**Pergunta:** quais trechos dos corredores de ônibus do Rio devem ser arrumados primeiro?

- Foram 91 mil km de viagens medidos em 22/12/2026, das 7h36 às 19h08.
- O problema é o lugar, não a hora: 30 km/h no pico da manhã, 28 ao meio-dia e 29 no pico da tarde. Comparando cada linha com ela mesma, o pico da tarde é só 3% mais lento que o meio-dia.
- Cinco trechos seguram 26 dos 362 ônibus do pico da tarde. O pior é Bosque da Barra – Terminal Alvorada, a 11 km/h.
- As linhas 42, 67 e 68 andam mais de 10% abaixo do horário planejado o dia todo.

**Recomendação:** começar pelo acesso ao Terminal Alvorada, com uma solução que funcione o dia inteiro, e corrigir o horário das linhas 42, 67 e 68.

São Paulo está preparada, mas a fonte pede um token pessoal.
