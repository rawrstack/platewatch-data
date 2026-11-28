# platewatch-data

Public data for the PlateWatch app: the newest Malaysian vehicle registration **series** per state
and division (for example Selangor `BSV`, Kuala Lumpur `VSA`). It contains **no plate numbers and no
personal data**, only series prefixes.

The app ships with a copy of `series.json` and downloads this file when the user taps Refresh.

## Not official
JPJ doesn't publish this list as data. Its old per-state lookup page was protected by a security code
(CAPTCHA), so this file is kept by hand. It can lag behind. The app uses it only as a hint
("unlikely series") and never rejects a reading because of it.

## How to update
1. Check the current series: JPJ (www.jpj.gov.my), JPJeBid after logging in, or news.
2. Edit `series.json`: change `current` / `bidding` / `status`, and set `updated` to today's date (`YYYY-MM-DD`).
   The app only accepts a file whose `updated` date is newer than the one it already has.
3. Keep `"schema": 1`. The app rejects files with another schema, an invalid date or no rows.

Field notes:
- `status`: `active`, `exhausted` (series ended) or `unknown` (no hint is given for that row).
- `current` / `bidding`: `{"prefix": "BSV"}`, or `{"prefix": "WD", "suffix": "F"}` for suffix series (WD 1 F to WD 9999 F).

## Source and licence
First version derived from the Wikipedia article
"[Vehicle registration plates of Malaysia](https://en.wikipedia.org/wiki/Vehicle_registration_plates_of_Malaysia)",
revision 1388074825, by Wikipedia contributors. Licensed
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This file is shared under the same licence.
