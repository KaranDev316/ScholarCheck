"""``python -m app.operations [--cohort NAME]`` prints the stored pipeline measures as JSON."""
import argparse
import json
import os

import psycopg

from app.operations.metrics import pipeline_metrics

parser = argparse.ArgumentParser(prog='python -m app.operations')
parser.add_argument('--cohort')
args = parser.parse_args()
with psycopg.connect(os.environ['DATABASE_URL']) as conn:
    print(json.dumps(pipeline_metrics(conn, args.cohort), indent=2))
