"""Database initialization, and moving checked records in and out of files."""
import argparse
import os
import sys

import psycopg

from app.publication.catalogue import export, load
from app.publication.revalidate import revalidate
from app.storage.opportunities import create_schema


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'publish-catalogue', 'export-catalogue', 'revalidate'])
    args = parser.parse_args()
    failed = False
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        create_schema(conn)
        if args.action == 'publish-catalogue':
            refused = {}
            print('\n'.join(load(conn, refused=refused)) or 'nothing to add')
            for name, reasons in refused.items():
                print(f'NOT LOADED {name}: ' + '; '.join(reasons), file=sys.stderr)
            failed = bool(refused)
        elif args.action == 'revalidate':
            for name, reasons in revalidate(conn).items():
                print(name, 'passed' if not reasons else 'HELD: ' + '; '.join(reasons), sep='\t')
        elif args.action == 'export-catalogue':
            print('\n'.join(export(conn)))
    if failed:  # after the commit: the records that passed are kept
        raise SystemExit(1)


if __name__ == '__main__':
    main()
