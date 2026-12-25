import argparse
from datetime import date
from .agent import HotelAgent, HotelRequest

def main():
    p=argparse.ArgumentParser(description="Evidence-first hotel search")
    p.add_argument("--destination",required=True)
    p.add_argument("--check-in")
    p.add_argument("--check-out")
    p.add_argument("--guests",type=int,default=2)
    p.add_argument("--rooms",type=int,default=1)
    p.add_argument("--currency",default="INR")
    p.add_argument("--budget",type=float,help="Maximum total stay budget in the selected currency")
    a=p.parse_args()
    req=HotelRequest(destination=a.destination,check_in=date.fromisoformat(a.check_in) if a.check_in else None,
        check_out=date.fromisoformat(a.check_out) if a.check_out else None,guests=a.guests,rooms=a.rooms,currency=a.currency,budget_amount=a.budget)
    result=HotelAgent().run(req)
    print(result.model_dump_json(indent=2))
    return 0 if result.status in ("success","partial") else 1

if __name__=="__main__":
    raise SystemExit(main())
