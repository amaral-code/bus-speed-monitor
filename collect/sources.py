"""Where the positions come from. Each source gives a list of rows with the same columns."""

import os
from datetime import UTC, datetime

import aiohttp

COLUMNS = ["seen_at", "vehicle", "line", "direction", "lat", "lon", "speed", "odometer"]


class SourceError(Exception):
    """The answer is not what the collector expects."""


def utc(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, UTC).replace(tzinfo=None, microsecond=0)


class RioBRT:
    """Rio de Janeiro bus corridors (BRT). Open, no login. Refreshed about every 20 seconds."""

    name = "rio"
    url = "https://dados.mobilidade.rio/gps/brt"
    box = (-23.1, -22.7, -43.8, -43.1)  # south, north, west, east

    async def login(self, http: aiohttp.ClientSession) -> None:
        return None

    async def fetch(self, http: aiohttp.ClientSession) -> list[dict]:
        async with http.get(self.url) as answer:
            answer.raise_for_status()
            return self.parse(await answer.json(content_type=None))

    def parse(self, body: dict) -> list[dict]:
        if not isinstance(body, dict) or "veiculos" not in body:
            raise SourceError("rio: no list of vehicles in the answer")
        need = {"codigo", "linha", "sentido", "latitude", "longitude", "dataHora", "velocidade", "hodometro"}
        if body["veiculos"] and (missing := need - set(body["veiculos"][0])):
            raise SourceError(f"rio: fields missing: {sorted(missing)}")
        return [{"seen_at": utc(v["dataHora"] / 1000), "vehicle": str(v["codigo"]), "line": str(v["linha"]).strip(), "direction": {"ida": 0, "volta": 1}.get(v["sentido"]),
                 "lat": v["latitude"], "lon": v["longitude"], "speed": v["velocidade"], "odometer": v["hodometro"]} for v in body["veiculos"]]


class SaoPaulo:
    """All buses of São Paulo (SPTrans, API Olho Vivo). Needs a free token in the variable SPTRANS_TOKEN."""

    name = "sao_paulo"
    url = "https://api.olhovivo.sptrans.com.br/v2.1"
    box = (-24.1, -23.3, -47.0, -46.3)

    async def login(self, http: aiohttp.ClientSession) -> None:
        token = os.environ.get("SPTRANS_TOKEN")
        if not token:
            raise SystemExit("São Paulo needs a token. Create one at https://www.sptrans.com.br/desenvolvedores/ and set SPTRANS_TOKEN.")
        async with http.post(f"{self.url}/Login/Autenticar", params={"token": token}) as answer:
            if (await answer.text()).strip().lower() != "true":
                raise SystemExit("SPTrans refused the token.")

    async def fetch(self, http: aiohttp.ClientSession) -> list[dict]:
        async with http.get(f"{self.url}/Posicao") as answer:
            if answer.status == 401:  # the session ends after some time
                await self.login(http)
                raise SourceError("sao_paulo: session renewed")
            answer.raise_for_status()
            return self.parse(await answer.json(content_type=None))

    def parse(self, body: dict) -> list[dict]:
        if not isinstance(body, dict) or "l" not in body:
            raise SourceError("sao_paulo: no list of lines in the answer")
        out = []
        for line in body["l"]:
            for v in line["vs"]:
                seen = datetime.fromisoformat(v["ta"].replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None, microsecond=0)
                out.append({"seen_at": seen, "vehicle": str(v["p"]), "line": line["c"], "direction": line["sl"] - 1, "lat": v["py"], "lon": v["px"], "speed": None, "odometer": None})
        return out


SOURCES = {s.name: s for s in (RioBRT, SaoPaulo)}
