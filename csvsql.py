#!/usr/bin/env python3
"""Run SQL queries against a CSV file.

    csvsql.py data.csv                      # interactive shell
    csvsql.py data.csv -q "SELECT * FROM data LIMIT 5"
"""

import argparse
import csv
import re
import sqlite3
import sys

try:
    import readline  # noqa: F401  (gives history and line editing in the shell)
except ImportError:
    pass

MAX_COL_WIDTH = 40
SAMPLE_ROWS = 2000


def clean(name, index):
    name = re.sub(r"\W+", "_", (name or "").strip()).strip("_")
    if not name or name[0].isdigit():
        name = "col{}_{}".format(index, name).rstrip("_")
    return name.lower()


def infer(values):
    seen = False
    for kind, cast in (("INTEGER", int), ("REAL", float)):
        ok = True
        for v in values:
            if v == "":
                continue
            seen = True
            try:
                cast(v)
            except ValueError:
                ok = False
                break
        if ok and seen:
            return kind
    return "TEXT"


def load(path, table, delimiter):
    with open(path, newline="", encoding="utf-8-sig") as f:
        if delimiter is None:
            head = f.read(8192)
            f.seek(0)
            try:
                delimiter = csv.Sniffer().sniff(head, delimiters=",;\t|").delimiter
            except csv.Error:
                delimiter = ","
        reader = csv.reader(f, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration:
            sys.exit("{}: file is empty".format(path))
        rows = list(reader)

    cols = []
    for i, name in enumerate(header):
        col = clean(name, i)
        while col in cols:
            col += "_"
        cols.append(col)

    width = len(cols)
    rows = [r[:width] + [""] * (width - len(r)) for r in rows]
    types = [infer([r[i] for r in rows[:SAMPLE_ROWS]]) for i in range(width)]

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    ddl = ", ".join('"{}" {}'.format(c, t) for c, t in zip(cols, types))
    con.execute('CREATE TABLE "{}" ({})'.format(table, ddl))
    con.executemany(
        'INSERT INTO "{}" VALUES ({})'.format(table, ", ".join("?" * width)),
        [[None if v == "" else v for v in r] for r in rows],
    )
    con.commit()
    return con, cols, types, len(rows), delimiter


def render(cursor, out=sys.stdout):
    rows = cursor.fetchall()
    if cursor.description is None:
        return 0
    headers = [d[0] for d in cursor.description]
    if not rows:
        print("(0 rows)", file=out)
        return 0

    cells = [
        ["" if v is None else str(v).replace("\n", " ").replace("\r", "") for v in row]
        for row in rows
    ]
    cells = [[c if len(c) <= MAX_COL_WIDTH else c[: MAX_COL_WIDTH - 3] + "..." for c in row] for row in cells]
    widths = [
        min(MAX_COL_WIDTH, max(len(h), *(len(row[i]) for row in cells)))
        for i, h in enumerate(headers)
    ]

    line = lambda cs: " | ".join(c.ljust(w) for c, w in zip(cs, widths))
    print(line(headers), file=out)
    print("-+-".join("-" * w for w in widths), file=out)
    for row in cells:
        print(line(row), file=out)
    print("({} row{})".format(len(rows), "" if len(rows) == 1 else "s"), file=out)
    return len(rows)


def run(con, sql, out=sys.stdout):
    try:
        cur = con.execute(sql)
    except sqlite3.Error as e:
        print("error: {}".format(e), file=sys.stderr)
        return False
    if cur.description is None:
        con.commit()
        print("ok ({} row{} affected)".format(cur.rowcount, "" if cur.rowcount == 1 else "s"), file=out)
    else:
        render(cur, out)
    return True


def shell(con, table, cols, types):
    print("{} loaded as table \"{}\" ({} columns)".format(table, table, len(cols)))
    print("type SQL ending in ';'  ·  .schema  .tables  .quit\n")
    buf = ""
    while True:
        try:
            line = input("sql> " if not buf else "...> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return

        stripped = line.strip()
        if not buf and stripped in (".quit", ".exit", ".q", "exit", "quit"):
            return
        if not buf and stripped == ".schema":
            for c, t in zip(cols, types):
                print("  {:<30} {}".format(c, t))
            continue
        if not buf and stripped == ".tables":
            for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
                print("  {}".format(r[0]))
            continue
        if not stripped and not buf:
            continue

        buf += line + "\n"
        if not stripped.endswith(";"):
            continue
        run(con, buf.strip().rstrip(";"))
        buf = ""


def main():
    p = argparse.ArgumentParser(description="Run SQL queries against a CSV file.")
    p.add_argument("csv_file")
    p.add_argument("-q", "--query", help="run one query and exit")
    p.add_argument("-t", "--table", default="data", help="table name (default: data)")
    p.add_argument("-d", "--delimiter", help="field delimiter (default: sniffed)")
    args = p.parse_args()

    con, cols, types, n, delim = load(args.csv_file, args.table, args.delimiter)

    if args.query:
        sys.exit(0 if run(con, args.query) else 1)

    print("{} rows, delimiter {!r}".format(n, delim))
    shell(con, args.table, cols, types)


if __name__ == "__main__":
    main()
