# platewatch-data

Public data for the PlateWatch app: the newest Malaysian vehicle registration **series** per state
and division (for example Selangor `BSV`, Kuala Lumpur `VSA`). It contains **no plate numbers and no
personal data**, only series prefixes.

The app ships with a copy of `series.json` and downloads this file when the user taps Refresh.

## Where the data comes from
- **`current` series and `latest` plate:** updated every 4 hours (02:30, 06:30, 10:30, 14:30, 18:30, 22:30
  Malaysia time) by a GitHub Actions job (`.github/workflows/update-series.yml`) that runs
  `scripts/fetch_series.py`. It asks JPJ's MyJPJ "latest registration number" service once per area (35 requests,
  one per second). From the answer `BSV6035` it keeps the series `BSV` as `current`, and the full plate as
  `latest` `{"plate": "BSV6035", "at": "<time asked>"}` when it belongs to that series. The service is the one the
  MyJPJ app uses; it has no published contract and can change at any time.
- **Safety:** an empty answer keeps the old value. A series older than the table, or more than 3 series ahead,
  is **held** (the job fails and nothing is published for that row) until a person checks it.
- **`bidding` series and notes:** kept by hand (see Source and licence).

The app uses this file only as a hint ("unlikely series") and never rejects a reading because of it.
Phones download this file; they never contact JPJ.

## How to update by hand
1. Run `python3 -I scripts/fetch_series.py --file series.json` (dry run) to see what JPJ says.
   Apply a held answer you have checked with `--write --accept CODE`.
2. Or edit `series.json`: change `current` / `bidding` / `status`, and set `updated` to today's date (`YYYY-MM-DD`).
   The app only accepts a file whose `updated` date is newer than the one it already has.
3. Keep `"schema": 1`. The app rejects files with another schema, an invalid date or no rows.

Field notes:
- `status`: `active`, `exhausted` (series ended) or `unknown` (no hint is given for that row).
- `current` / `bidding`: `{"prefix": "BSV"}`, or `{"prefix": "WD", "suffix": "F"}` for suffix series (WD 1 F to WD 9999 F).
- `note` / `note_ms`: a short note in English and in Bahasa Melayu, both optional. The app shows the one in its
  language and falls back to `note`. When you add or change a note, write both. The job never changes them.
- `latest`: `{"plate": "BSV6035", "at": "<time asked, MYT>"}`, written by the job. Optional.

## Source and licence
Current series since 4 December 2026: JPJ (Jabatan Pengangkutan Jalan Malaysia), MyJPJ service.
First version derived from the Wikipedia article
"[Vehicle registration plates of Malaysia](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Malaysia)",
revision 1388074825, by Wikipedia contributors. Licensed
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This file is shared under the same licence.
