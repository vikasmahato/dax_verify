#!/usr/bin/env python3
"""Verify DAX formulas from a CSV against the DAX Formatter service (api.daxformatter.com)."""

import csv
import json
import sys
import time
import urllib.error
import urllib.request

INPUT_CSV = "/mnt/hdd/dax_varify/sample_dax.csv"
OUTPUT_CSV = "/mnt/hdd/dax_varify/dax_verify_results.csv"
DAX_COLUMN = "dax_formula"
ROW_LIMIT = 50
DELAY = 0.3
RETRIES = 3

API_URL = "https://api.daxformatter.com/api/daxformatter/DaxTextFormat"
CALLER_APP = "dax-verify-script"
CALLER_VERSION = "1.0"


def short(message, limit=200):
    message = " ".join(message.split())
    return message if len(message) <= limit else message[:limit] + " ..."


RETRYABLE = (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, json.JSONDecodeError)


def verify(formula, timeout=30, retries=3, backoff=1.5):
    for attempt in range(1, retries + 1):
        try:
            return _request(formula, timeout)
        except RETRYABLE:
            if attempt == retries:
                raise
            time.sleep(backoff * attempt)


def _request(formula, timeout):
    payload = {
        "Dax": formula,
        "MaxLineLength": 0,
        "SkipSpaceAfterFunctionName": False,
        "ListSeparator": ",",
        "DecimalSeparator": ".",
        "CallerApp": CALLER_APP,
        "CallerVersion": CALLER_VERSION,
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    errors = body.get("errors") or []
    return {
        "valid": not errors,
        "formatted": (body.get("formatted") or "").strip(),
        "errors": "; ".join(
            "line {} col {}: {}".format(e.get("line"), e.get("column"), short(e.get("message", "")))
            for e in errors
        ),
    }


def main():
    with open(INPUT_CSV, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))[:ROW_LIMIT]

    if rows and DAX_COLUMN not in rows[0]:
        sys.exit("column '{}' not found; available: {}".format(DAX_COLUMN, ", ".join(rows[0])))

    results = []
    ok = bad = failed = 0
    for i, row in enumerate(rows, 1):
        formula = (row.get(DAX_COLUMN) or "").strip()
        if not formula:
            res = {"valid": False, "formatted": "", "errors": "empty formula"}
        else:
            try:
                res = verify(formula, retries=RETRIES)
            except RETRYABLE as e:
                res = {"valid": None, "formatted": "", "errors": "request failed: {}".format(e)}

        if res["valid"] is None:
            failed += 1
            status = "ERROR"
        elif res["valid"]:
            ok += 1
            status = "VALID"
        else:
            bad += 1
            status = "INVALID"

        print("[{}/{}] {:<7} {}".format(i, len(rows), status, formula[:70]))
        if res["errors"] and status != "VALID":
            print("        -> {}".format(res["errors"]))

        results.append(
            {
                **row,
                "is_valid": "" if res["valid"] is None else res["valid"],
                "error_message": res["errors"],
                "formatted_dax": res["formatted"],
            }
        )
        if DELAY:
            time.sleep(DELAY)

    if results:
        with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(results[0]))
            w.writeheader()
            w.writerows(results)

    print("\nchecked {} | valid {} | invalid {} | request errors {}".format(len(rows), ok, bad, failed))
    print("results -> {}".format(OUTPUT_CSV))


if __name__ == "__main__":
    main()
