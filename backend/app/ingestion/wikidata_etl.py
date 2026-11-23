from dataclasses import dataclass

import httpx

WIKIDATA_SPARQL_ENDPOINT = "https://query.wikidata.org/sparql"


@dataclass
class WikidataGameMeta:
    """CC0 metadata fetched from Wikidata via BoardGameGeek ID (P2339)."""

    bgg_id: int
    wikidata_qid: str | None = None
    label: str | None = None
    designer: str | None = None
    publication_year: int | None = None


def build_sparql_query(bgg_ids: list[int]) -> str:
    values = " ".join(f'"{bid}"' for bid in bgg_ids)
    return f"""
SELECT ?item ?bggId ?itemLabel ?designerLabel ?pubDate WHERE {{
  VALUES ?bggId {{ {values} }}
  ?item wdt:P2339 ?bggId .
  OPTIONAL {{ ?item wdt:P287 ?designer . }}
  OPTIONAL {{ ?item wdt:P577 ?pubDate . }}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "ko,en". }}
}}
"""


def fetch_wikidata_metadata(
    bgg_ids: list[int],
    timeout_seconds: float = 8.0,
) -> dict[int, WikidataGameMeta]:
    """Fetch CC0 game metadata from Wikidata SPARQL; returns empty dict on network failure."""
    if not bgg_ids:
        return {}
    query = build_sparql_query(bgg_ids)
    headers = {
        "Accept": "application/sparql-results+json",
        "User-Agent": "BoardgameOntologyAssistant/0.1 (local-etl)",
    }
    try:
        with httpx.Client(timeout=timeout_seconds, trust_env=False) as client:
            resp = client.get(
                WIKIDATA_SPARQL_ENDPOINT,
                params={"query": query, "format": "json"},
                headers=headers,
            )
            resp.raise_for_status()
            data = resp.json()
    except Exception:
        return {}

    results: dict[int, WikidataGameMeta] = {}
    for binding in data.get("results", {}).get("bindings", []):
        bgg_raw = binding.get("bggId", {}).get("value")
        if not bgg_raw or not str(bgg_raw).isdigit():
            continue
        bgg_id = int(bgg_raw)
        qid_uri = binding.get("item", {}).get("value", "")
        qid = qid_uri.rsplit("/", 1)[-1] if qid_uri else None
        pub_raw = binding.get("pubDate", {}).get("value", "")
        pub_year = int(pub_raw[:4]) if len(pub_raw) >= 4 and pub_raw[:4].isdigit() else None
        results[bgg_id] = WikidataGameMeta(
            bgg_id=bgg_id,
            wikidata_qid=qid,
            label=binding.get("itemLabel", {}).get("value"),
            designer=binding.get("designerLabel", {}).get("value"),
            publication_year=pub_year,
        )
    return results
