"""Database initialization, and moving checked records in and out of files."""
import argparse
import os

import psycopg

from app.publication.catalogue import export, load
from app.publication.revalidate import revalidate
from app.storage.opportunities import create_schema


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['init', 'publish-catalogue', 'export-catalogue', 'revalidate'])
    args = parser.parse_args()
    with psycopg.connect(os.environ['DATABASE_URL']) as conn:
        create_schema(conn)
        if args.action == 'publish-catalogue':
            print('\n'.join(load(conn)) or 'nothing to add')
        elif args.action == 'revalidate':
            for name, reasons in revalidate(conn).items():
                print(name, 'passed' if not reasons else 'HELD: ' + '; '.join(reasons), sep='\t')
        elif args.action == 'export-catalogue':
            print('\n'.join(export(conn)))


if __name__ == '__main__':
    main()
