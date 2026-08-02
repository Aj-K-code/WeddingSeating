# Wedding Seating — day-of table pages

Companion to [WeddingReminder](https://github.com/Aj-K-code/WeddingReminder). Every invited
family gets a private, unguessable URL showing their table assignment for the reception,
plus the venue details and the evening's timeline.

## How it works

```
python build.py        # families.csv -> site/<slug>/index.html + links.csv
python build.py --qr   # also write a QR code per family into qr-codes/ (pip install qrcode)
```

- `families.csv` — the source of truth. Columns:
  - `slug` — leave blank for new rows; the build generates an unguessable slug and writes
    it back. **Once links are sent, slugs are frozen** — the build never changes a filled slug.
  - `salutation` — hand-written honorifics (Uncle/Aunty etc.), used verbatim. Never regenerate.
  - `table` — the table number (or a name like `Head Table`).
  - `table_mates` — optional, comma/semicolon-separated **first names** of others at the table.
    Shown behind a "See who's seated with you" button when `show_table_mates` is true in config.
  - `note` — optional extra personal line under the welcome message.
- `config.json` — venue, welcome message, and the evening schedule (guest-facing only).
- `links.csv` — generated output (family, table, URL) for texting. Don't hand-edit; if you
  must, port changes back into families.csv joining on `slug` (names are not unique).
- Deploys via GitHub Actions to Pages on every push to `main`.

## Privacy

The repo is public, so: no phone numbers, no emails, no guest-list exports (`*.xlsx` and
`*.numbers` are gitignored). Every page carries `noindex` and robots.txt disallows crawling.
Table-mates are first names only.

Editing note: Apple Numbers silently saves to `.numbers` instead of the CSV — if edits don't
show up in `git diff`, re-export to CSV.
