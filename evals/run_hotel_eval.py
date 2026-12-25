import argparse, json
from pathlib import Path
from hotel_agent.agent import HotelAgent

ROOT=Path(__file__).resolve().parent
DATA=ROOT/"hotel_golden.jsonl"

def load_cases():
    rows=[json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids=[row.get("case_id") for row in rows]
    if len(rows)<15 or len(ids)!=len(set(ids)) or any(not x for x in ids):
        raise ValueError("golden dataset must contain at least 15 uniquely named cases")
    return rows

def main():
    parser=argparse.ArgumentParser(description="Hotel Agent golden dataset validator / live smoke test")
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--destination")
    args=parser.parse_args()
    cases=load_cases()
    print(json.dumps({"golden_cases":len(cases),"unique_ids":len({x["case_id"] for x in cases}),"dataset":"valid"},indent=2))
    if args.live:
        if not args.destination: parser.error("--destination is required with --live")
        result=HotelAgent().run({"destination":args.destination})
        print(result.model_dump_json(indent=2))
        return 0 if result.status in {"success","partial"} else 1
    return 0

if __name__=="__main__":
    raise SystemExit(main())
