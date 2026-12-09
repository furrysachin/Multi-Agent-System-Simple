import json
from pathlib import Path
DATA=Path(__file__).parents[1]/"datasets"/"travel_golden.jsonl"
def test_dataset_schema_and_unique_ids():
    rows=[json.loads(x) for x in DATA.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert len(rows)>=10 and len({r["id"] for r in rows})==len(rows)
    required={"id","query","intent","must_ask","expected_facts","forbidden_claims"}
    assert all(required <= r.keys() for r in rows)
