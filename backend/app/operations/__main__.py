"""``python -m app.operations [measures|pending|approve ID|reject ID --note WHY]``"""
import argparse
import json
import os
from uuid import UUID

import psycopg

from app.operations.actions import DecisionRefused, approve_revision, reject_revision
from app.operations.metrics import pipeline_metrics

parser = argparse.ArgumentParser(prog='python -m app.operations')
parser.add_argument('--cohort')
actions = parser.add_subparsers(dest='action')
actions.add_parser('measures')
actions.add_parser('pending')
actions.add_parser('approve').add_argument('id', type=UUID)
refusal = actions.add_parser('reject')
refusal.add_argument('id', type=UUID)
refusal.add_argument('--note', required=True)
args = parser.parse_args()
with psycopg.connect(os.environ['DATABASE_URL']) as conn:
    try:
        if args.action == 'pending':
            for row in conn.execute("""SELECT id, status, kind, opportunity_id, changes, reasons FROM pending_revisions
                                       WHERE status IN ('awaiting_approval','held','detected') ORDER BY created_at"""):
                print(*row[:4], sep='\t')
                print(json.dumps(row[4] or row[5], indent=2, ensure_ascii=False))
        elif args.action == 'approve':
            print('published revision', approve_revision(conn, args.id, 'cli'))
        elif args.action == 'reject':
            reject_revision(conn, args.id, args.note, 'cli')
            print('rejected; the published version is unchanged')
        else:
            print(json.dumps(pipeline_metrics(conn, args.cohort), indent=2))
    except DecisionRefused as refused:
        raise SystemExit(str(refused))
