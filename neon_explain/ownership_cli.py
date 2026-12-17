"""Assign existing unowned explanation families and set the service owner."""
import argparse

from .ownership import claim_existing


def main():
    from neon_core import db
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('email',help='Existing enabled account email.')
    p.add_argument('--apply',action='store_true',help='Commit the assignment; otherwise preview.')
    args=p.parse_args()
    try:
        with db.transaction(write=args.apply) as c:
            db.check_schema(c)
            count=claim_existing(c,args.email,lambda *a:db.audit(c,'cli:ownership',*a),apply=args.apply)
        print(f'{"Assigned" if args.apply else "Would assign"} {count} unowned explanation families.'
              f' {"Service owner configured." if args.apply else "Use --apply to commit and configure the service owner."}')
    except ValueError as exc:
        raise SystemExit(str(exc)) from None


if __name__=='__main__': main()
