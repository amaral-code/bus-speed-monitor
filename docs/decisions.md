# Decisions

**Rio instead of São Paulo.** The first idea was São Paulo. Its feed needs a personal token, and Rio publishes the BRT without one. The code separates the city from the method, so São Paulo is one more source.

**Speed = distance over time, stops included.** The average of the speeds reported by the GPS ignores how long a bus stays still. A stopped bus is what the passenger feels.

**Buses that are parked do not count.** A bus that moves less than 150 m in about seven minutes has no direction and is out. The 300 m next to each terminal are out too, because buses wait there for the next trip.

**Direction comes from the neighbourhood.** The GPS of a stopped bus moves back and forth a few metres. Direction is the progress over several positions, and steps backwards are subtracted.

**Stretches have at least 1 km.** Some stations are 400 m apart. With one position a minute, shorter stretches would measure noise.

**Ranking by buses, not by speed.** A very slow stretch with three buses matters less than a slow one with thirty. The rank is the number of buses that would be free at the usual speed of the corridor.

**An hour is worth the minutes collected.** The first version divided bus-hours by full hours and showed half of the buses, because the collection had started at 7:36. Now each hour has its measured length.

**The interval of the peak draws buses, not positions.** Positions of the same bus are alike. The bootstrap draws twenty groups of vehicles.

**Each line against itself.** TransBrasil looked 20% faster in the afternoon peak in one direction. A different mix of lines can cause that without any change on the road. So the peak is also measured with each line at its own midday speed. The result went from 4% faster to 3% slower.

**The study is fixed, the dashboard moves.** The numbers of the README come from the days in `DAYS`, until 19h (`analysis/run.py`). The dashboard uses every day stored.

**Two collections of the same day.** For each hour, the one that saw more bus-hours stays. This is how a local collection and the one on GitHub live together.

**Raw positions are not versioned.** They are large and repeat the public feed. The job keeps them for 30 days as an artifact.
