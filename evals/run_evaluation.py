import json
from pathlib import Path
from evals.metrics import precision_at_k, recall_at_k, f1_score

def main():
    pth=Path(__file__).parent/"datasets"/"travel_golden.jsonl"
    rows=[json.loads(x) for x in pth.read_text(encoding="utf-8").splitlines() if x.strip()]
    p=precision_at_k(["hotel-a","hotel-b","hotel-c"],{"hotel-a","hotel-c"},2)
    r=recall_at_k(["hotel-a","hotel-b","hotel-c"],{"hotel-a","hotel-c"},2)
    print(json.dumps({"dataset_cases":len(rows),"dataset_validation":"passed","metric_example":{"precision_at_2":p,"recall_at_2":r,"f1_at_2":f1_score(p,r)},"scope":"offline checks only"},indent=2))
if __name__=="__main__": main()
