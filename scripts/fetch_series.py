"""Update series.json from JPJ's latest-registration-number service.

For each JPJ area code, asks for the latest issued plate (e.g. "BSV6030"), turns it into a series (prefix "BSV";
"JK1914J" -> prefix "JK" + suffix "J") and updates the matching row's "current" series. The full plate is kept
too, as the row's "latest" {"plate", "at"}, but only when it belongs to the row's current series. Only this job talks to
JPJ: phones keep downloading the public series.json and nothing else (AGENTS.md rule 1). The table stays a hint
(rule 6), so a doubtful answer is held back for a human instead of being published.

The endpoint is the undocumented one the MyJPJ app uses: see docs/JPJ_SERIES_API.md. 35 requests, one per
second, every 4 hours at most (owner's decision, 4 Dec 2026).

Usage (stdlib only):
  python3 -I tools/series/fetch_series.py                      # dry run on the bundled copy: show changes
  python3 -I tools/series/fetch_series.py --write              # write the bundled copy
  python3 -I tools/series/fetch_series.py --write --accept SM  # also apply a held answer you have checked
  python3 -I tools/series/fetch_series.py --file ../platewatch-data/series.json --write
Exit code: 0 = ok (changed or not), 2 = some answers held for review, 1 = too many failures, nothing written.
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUNDLED = ROOT / "app/src/main/assets/series.json"
URL = "https://myjpj.jpj.gov.my/api/semakan_nombor_pendaftaran/"
USER_AGENT = "PlateWatch-series/1.0"   # honest name; never pretend to be the MyJPJ app
MYT = dt.timezone(dt.timedelta(hours=8))

# JPJ area codes (docs/JPJ_SERIES_API.md). They are NOT our row codes: "W" answers with V plates, Sibu and
# Mukah both answer with QE, so answers are matched to rows by the plate's own prefix.
AREA_CODES = ["J", "K", "KV", "D", "M", "N", "C", "P", "A", "R", "B", "T", "W", "L", "F",
              "SA", "SS", "SK", "ST", "SB", "SU", "SM", "SD",
              "QA", "QS", "QM", "QB", "QR", "QT", "QL", "QC", "QP", "QK", "QD", "QW"]

MAX_FAILURES = 5     # more failed or empty areas than this: publish nothing (JPJ down or changed)
MAX_JUMP = 3         # series steps one update may move forward before a human checks it
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXY"   # issue alphabet: no I, O, Z
PLATE = re.compile(r"^([A-Z]{1,3})([0-9]{1,4})([A-Z]?)$")


# ---------------------------------------------------------------- pure logic (unit-tested)

def split_plate(regn: str) -> tuple[str, str | None] | None:
    """'BSV6030' -> ('BSV', None); 'JK1914J' -> ('JK', 'J'); anything else -> None."""
    m = PLATE.match(regn.strip().upper().replace(" ", ""))
    if not m:
        return None
    return m.group(1), (m.group(3) or None)


def row_for(prefix: str, rows: list[dict]) -> dict | None:
    """Most specific row whose code starts the prefix ('KV' before 'K'), as SeriesCheck does in the app."""
    hits = [r for r in rows if prefix.startswith(r["code"])]
    return max(hits, key=lambda r: len(r["code"])) if hits else None


def key(s: dict) -> tuple:
    """Issue order, same as Series.key() in the app: shorter prefix first, then alphabetical, then suffix."""
    return len(s["prefix"]), s["prefix"], s.get("suffix") or ""


def steps(old: dict, new: dict, code: str) -> int | None:
    """How many series apart two series of one row are, or None when it cannot be counted safely.
    Only the part that moved is counted: rows like SK ####H advance the suffix (H -> J), while Johor's
    J ####J format advances the prefix (JK -> JL) and keeps the suffix. Both parts moving is held."""
    def ordinal(letters):
        if any(c not in LETTERS for c in letters):
            return None
        shorter = sum(len(LETTERS) ** k for k in range(len(letters)))  # all shorter series come first
        value = 0
        for c in letters:
            value = value * len(LETTERS) + LETTERS.index(c)
        return shorter + value
    old_suffix, new_suffix = old.get("suffix") or "", new.get("suffix") or ""
    if bool(old_suffix) != bool(new_suffix):
        return None  # family change (QS ####Y -> QSA ####): a human decides
    old_tail, new_tail = old["prefix"][len(code):], new["prefix"][len(code):]
    if old_suffix == new_suffix:
        a, b = ordinal(old_tail), ordinal(new_tail)
    elif old_tail == new_tail:
        a, b = ordinal(old_suffix), ordinal(new_suffix)
    else:
        return None  # prefix and suffix both moved: no known format does that
    return None if a is None or b is None else b - a


def plan_updates(rows: list[dict], answers: dict[str, str], accept: frozenset[str] = frozenset()
                 ) -> tuple[list[dict], list[str], list[str]]:
    """answers: JPJ area code -> regnNo ("" when JPJ had no data). accept: row codes a human has checked:
    their answer is applied even when it goes backwards or jumps (e.g. JPJ corrects a wrong Wikipedia value).
    Returns (changes, held, failed): changes = [{code, old, new, area}] to apply; held = messages for a human;
    failed = area codes with no usable answer. Nothing here touches the network or the file."""
    best: dict[str, tuple[dict, str]] = {}
    held, failed = [], []
    for area, regn in answers.items():
        parts = split_plate(regn) if regn else None
        if not parts:
            failed.append(area)
            if regn:
                held.append(f"{area}: unexpected answer {regn!r}")
            continue
        series = {"prefix": parts[0], **({"suffix": parts[1]} if parts[1] else {})}
        row = row_for(parts[0], rows)
        if row is None:
            held.append(f"{area}: {regn} matches no row in the table")
            continue
        if row["status"] == "exhausted":
            held.append(f"{area}: {regn} belongs to {row['code']}, which the table marks as ended")
            continue
        # Several JPJ areas can feed one row (Sibu + Mukah -> QE): keep the newest.
        if row["code"] not in best or key(series) > key(best[row["code"]][0]):
            best[row["code"]] = (series, area)

    changes = []
    by_code = {r["code"]: r for r in rows}
    for code, (new, area) in best.items():
        row = by_code[code]
        old = row.get("current")
        if old and key(new) == key(old):
            continue
        if code in accept:
            changes.append({"code": code, "old": old, "new": new, "area": area})
            continue
        if old and key(new) < key(old):
            held.append(f"{code}: JPJ ({area}) says {fmt(new)}, older than the table's {fmt(old)}")
            continue
        if old:
            n = steps(old, new, code)
            if n is None or n > MAX_JUMP:
                held.append(f"{code}: {fmt(old)} -> {fmt(new)} is a jump of {n if n is not None else '?'} series")
                continue
        changes.append({"code": code, "old": old, "new": new, "area": area})
    return changes, held, failed


def latest_plates(rows: list[dict], answers: dict[str, str], changes: list[dict]) -> dict[str, str]:
    """Row code -> newest full plate (e.g. 'BSV6035'), only where that plate's series is the row's current series
    once [changes] are applied. A held or out-of-step answer gives no number, so the app never shows a plate
    that contradicts the series beside it. Several areas feeding one row (Sibu + Mukah -> QE): highest number."""
    current = {r["code"]: r.get("current") for r in rows}
    current.update({c["code"]: c["new"] for c in changes})
    best: dict[str, str] = {}
    for regn in answers.values():
        m = PLATE.match(regn.strip().upper().replace(" ", "")) if regn else None
        if not m:
            continue
        row = row_for(m.group(1), rows)
        if row is None or row["status"] == "exhausted":
            continue
        series = {"prefix": m.group(1), **({"suffix": m.group(3)} if m.group(3) else {})}
        cur = current.get(row["code"])
        if not cur or key(series) != key(cur):
            continue
        plate = m.group(0)
        old = best.get(row["code"])
        if old is None or int(PLATE.match(old).group(2)) < int(m.group(2)):
            best[row["code"]] = plate
    return best


def apply_changes(data: dict, changes: list[dict], today: str,
                  latest: dict[str, str] | None = None, now: str | None = None) -> dict:
    """Applies series [changes]; stores each [latest] plate with the time it was read ([now], ISO, MYT).
    Bumps "updated" when anything changed, so phones download the new file (they compare dates only)."""
    latest = latest or {}
    by_code = {r["code"]: r for r in data["rows"]}
    for c in changes:
        row = by_code[c["code"]]
        row["current"] = c["new"]
        if row["status"] == "unknown":
            row["status"] = "active"
        # The newest series known: a bidding series older than the issued one is stale.
        if "bidding" in row and key(row["bidding"]) < key(c["new"]):
            row["bidding"] = dict(c["new"])
    moved = False
    for code, plate in latest.items():
        row = by_code[code]
        if (row.get("latest") or {}).get("plate") != plate:
            row["latest"] = {"plate": plate, "at": now}
            moved = True
    if changes or moved:
        data["updated"] = today
    return data


def fmt(s: dict | None) -> str:
    if not s:
        return "none"
    return s["prefix"] + (f" .. {s['suffix']}" if s.get("suffix") else "")


def dump(data: dict) -> str:
    """Same layout as the hand-written file: header keys, then one row per line (readable diffs)."""
    head = {k: v for k, v in data.items() if k != "rows"}
    lines = ["{"] + [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    lines.append('  "rows": [')
    rows = [f"    {json.dumps(r, ensure_ascii=False)}" for r in data["rows"]]
    lines.append(",\n".join(rows))
    lines += ["  ]", "}"]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- network

def ask(area: str, timeout: float = 15.0, tries: int = 3) -> str:
    """Latest plate for one area, '' when JPJ has none. Retries only network errors and 5xx."""
    body = json.dumps({"areaCode": area}).encode()
    for attempt in range(tries):
        req = urllib.request.Request(URL, data=body, method="POST", headers={
            "Content-Type": "application/json", "Accept": "application/json", "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return str(json.load(r).get("regnNo") or "").strip().upper()
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt)
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=BUNDLED, help="series.json to update (default: bundled copy)")
    ap.add_argument("--write", action="store_true", help="write the file (default: dry run)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests")
    ap.add_argument("--accept", default="", help="row codes checked by a human, comma-separated (e.g. SM): apply "
                    "their answer even if it was held")
    args = ap.parse_args()

    data = json.loads(args.file.read_text())
    answers = {}
    for i, area in enumerate(AREA_CODES):
        if i:
            time.sleep(args.delay)
        try:
            answers[area] = ask(area)
        except Exception as e:  # report and carry on; counted as a failure
            print(f"  {area}: request failed: {e}", file=sys.stderr)
            answers[area] = ""
        print(f"  {area:3} -> {answers[area] or '(empty)'}")

    accept = frozenset(c.strip().upper() for c in args.accept.split(",") if c.strip())
    changes, held, failed = plan_updates(data["rows"], answers, accept)
    print(f"\n{len(changes)} change(s), {len(held)} held, {len(failed)} empty or failed: {' '.join(failed) or '-'}")
    for c in changes:
        print(f"  CHANGE {c['code']:3} {fmt(c['old'])} -> {fmt(c['new'])}   (from JPJ area {c['area']})")
    for h in held:
        print(f"  HELD   {h}")
    latest = latest_plates(data["rows"], answers, changes)
    print(f"{len(latest)} latest number(s): {' '.join(sorted(latest.values())) or '-'}")
    if len(failed) > MAX_FAILURES:
        print(f"More than {MAX_FAILURES} areas failed: JPJ may be down or changed. Nothing written.", file=sys.stderr)
        return 1
    if args.write:
        now = dt.datetime.now(MYT).replace(second=0, microsecond=0)
        before = dump(data)
        after = dump(apply_changes(data, changes, now.date().isoformat(), latest, now.isoformat()))
        if after != before:
            args.file.write_text(after)
            print(f"Wrote {args.file} (updated {now.date().isoformat()})")
    elif changes or latest:
        print("Dry run: nothing written (use --write).")
    return 2 if held else 0


if __name__ == "__main__":
    sys.exit(main())
