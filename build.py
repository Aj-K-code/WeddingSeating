#!/usr/bin/env python3
"""
Wedding day-of seating page builder.

  python build.py            build everything into site/
  python build.py --qr       also generate a QR code image per family (needs `pip install qrcode`)

Reads:  config.json, families.csv, template.html
Writes: site/<slug>/index.html for every family, shared assets, links.csv,
        robots.txt, 404.html, and a generic landing page.

If a family's `slug` cell is blank, an unguessable slug is generated from
their display name plus a random suffix and written back into families.csv.
Once links are sent, slugs are frozen — a rebuild never changes an existing slug.

The `salutation` column holds hand-written honorifics. Never regenerate it.
"""

import csv, html, json, re, secrets, shutil, sys, unicodedata
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).parent
SITE = ROOT / "site"

# ---------------------------------------------------------------- helpers

def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    s = re.sub(r"^(the-)", "", s)
    suffix = secrets.token_hex(2)  # 4 hex chars -> 65k combos per name
    return f"{s}-{suffix}"

def esc(s: str) -> str:
    return html.escape(s or "", quote=True)

def salutation_for(row: dict) -> str:
    """The full 'Dear ...,' line for a family.

    Priority: an explicit `salutation` override (use verbatim, e.g. add
    'Uncle'/'Aunty' for elders) > a warm generic greeting for whole-household
    rows named 'The X Family' (so no elder is addressed by bare first name) >
    the first-name greeting for couples and individuals.
    """
    override = (row.get("salutation") or "").strip()
    if override:
        return f"Dear {esc(override)},"
    m = re.match(r"^The (.+?) Family$", (row.get("display_name") or "").strip())
    if m:
        return f"Dearest {esc(m.group(1))} family,"
    greeting = (row.get("greeting") or "").strip() or (row.get("display_name") or "").strip()
    return f"Dear {esc(greeting)},"

def table_bits(table: str):
    """(disc_inner_html, aria_label, table_phrase) for a table value.

    A number gets the big count-up numeral; anything else ('Head Table',
    'Sweetheart Table') is set as words. Empty shows a placeholder.
    """
    t = (table or "").strip()
    if not t:
        inner = ('<p class="disc-label">Table</p>'
                 '<p class="disc-num word">To be seated</p>')
        return inner, "Your table assignment is coming soon", "your table"
    if t.isdigit():
        inner = ('<p class="disc-label">Table</p>'
                 f'<p class="disc-num" id="tnum" data-n="{t}">{t}</p>')
        return inner, f"You are seated at Table {t}", f"Table {t}"
    inner = f'<p class="disc-num word">{esc(t)}</p>'
    return inner, f"You are seated at the {t}", f"the {esc(t)}"

def mates_html(row: dict, table_phrase: str, show: bool) -> str:
    raw = (row.get("table_mates") or "").strip()
    if not (show and raw):
        return ""
    names = [n.strip() for n in re.split(r"[;,]", raw) if n.strip()]
    if not names:
        return ""
    lis = "\n".join(
        f'        <li style="--i:{i}">{esc(n)}</li>' for i, n in enumerate(names))
    return f'''  <section class="mates fade-up">
    <button id="mates-btn" class="mates-btn" aria-expanded="false" aria-controls="mates-panel">
      <span>See who&rsquo;s seated with you</span>
      <svg width="14" height="9" viewBox="0 0 18 10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M1 1l8 7 8-7"/></svg>
    </button>
    <div id="mates-panel" class="mates-panel">
      <div class="mates-card">
        <p class="mates-title">Joining you at {table_phrase}</p>
        <ul class="mates-list">
{lis}
        </ul>
      </div>
    </div>
  </section>
'''

def timeline_html(cfg: dict) -> str:
    events = cfg.get("schedule") or []
    if not events:
        return ""
    items = []
    for ev in events:
        hi = " hi" if ev.get("highlight") else ""
        detail = (f'\n        <p class="tl-detail">{esc(ev.get("detail"))}</p>'
                  if (ev.get("detail") or "").strip() else "")
        items.append(f'''    <li class="tl-item fade-up{hi}">
      <span class="tl-dot"></span>
      <div class="tl-time">{esc(ev.get("time"))}<small>{esc(ev.get("ampm") or "")}</small></div>
      <div class="tl-body">
        <p class="tl-title">{esc(ev.get("title"))}</p>{detail}
      </div>
    </li>''')
    body = "\n".join(items)
    note = (cfg.get("schedule_note") or "").strip()
    note_html = (f'\n    <p class="tl-note fade-up">{esc(note)}</p>' if note else "")
    return f'''  <section class="evening">
    <div class="orn fade-up">
      <span class="line"></span>
      <svg width="11" height="11" viewBox="0 0 10 10" fill="currentColor" aria-hidden="true"><path d="M5 0l1.6 3.4L10 5 6.6 6.6 5 10 3.4 6.6 0 5l3.4-1.6z"/></svg>
      <span class="line"></span>
    </div>
    <h2 class="fade-up">{esc(cfg.get("schedule_title") or "The Evening")}</h2>
    <p class="sub fade-up">{esc(cfg.get("schedule_sub") or "")}</p>
    <ol class="tl">
{body}
    </ol>{note_html}
  </section>
'''

# ---------------------------------------------------------------- build

def main():
    make_qr = "--qr" in sys.argv

    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    template = (ROOT / "template.html").read_text(encoding="utf-8")

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "assets").mkdir(parents=True)

    for f in (ROOT / "assets").iterdir():
        if f.suffix == ".woff2":
            shutil.copy2(f, SITE / "assets" / f.name)

    # families
    rows = []
    with (ROOT / "families.csv").open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fieldnames = reader.fieldnames
        for row in reader:
            if not (row.get("display_name") or "").strip():
                continue
            rows.append({k: (v or "").strip() for k, v in row.items()})

    # assign slugs where missing, write back (existing slugs are never touched)
    changed = False
    for row in rows:
        if not row.get("slug"):
            row["slug"] = slugify(row["display_name"])
            changed = True
    if changed:
        with (ROOT / "families.csv").open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(rows)
        print("  wrote generated slugs back into families.csv")

    site_url = (cfg.get("site_url") or "").rstrip("/")
    show_mates = bool(cfg.get("show_table_mates"))

    venue_name = cfg.get("reception_venue_name") or ""
    venue_addr = cfg.get("reception_venue_address") or ""
    maps_url = "https://maps.google.com/?q=" + quote(", ".join(p for p in (venue_name, venue_addr) if p))
    tl_html = timeline_html(cfg)

    mono = [p for p in re.split(r"[^A-Za-z0-9]+", cfg.get("initials") or "") if p]
    welcome = cfg.get("welcome_message") or ""

    def render(salutation, eyebrow, disc_inner, aria, welcome_text, note, mates, title_name, root):
        note_block = (f'    <p class="welcome a a4" style="margin-top:.8rem">{esc(note)}</p>'
                      if note else "")
        return (template
            .replace("{{TITLE_NAME}}", esc(title_name))
            .replace("{{SALUTATION}}", salutation)
            .replace("{{EYEBROW}}", esc(eyebrow))
            .replace("{{DISC_INNER}}", disc_inner)
            .replace("{{TABLE_ARIA}}", esc(aria))
            .replace("{{WELCOME}}", esc(welcome_text))
            .replace("{{NOTE_HTML}}", note_block)
            .replace("{{MATES_HTML}}", mates)
            .replace("{{VENUE_NAME}}", esc(venue_name))
            .replace("{{VENUE_ADDR}}", esc(venue_addr))
            .replace("{{MAPS_URL}}", maps_url)
            .replace("{{TIME_LABEL}}", esc(cfg.get("reception_time_label") or ""))
            .replace("{{TIMELINE_HTML}}", tl_html)
            .replace("{{COUPLE}}", esc(cfg["couple"]))
            .replace("{{COUPLE_SHORT}}", esc(cfg.get("couple_short") or cfg["couple"]))
            .replace("{{COUPLE_CAPS}}", esc(cfg["couple"]))
            .replace("{{INITIALS}}", esc(cfg.get("initials") or ""))
            .replace("{{DATE_TEXT}}", esc(cfg.get("wedding_date") or ""))
            .replace("{{DATE_SHORT}}", esc(cfg.get("date_short") or cfg.get("wedding_date") or ""))
            .replace("{{ROOT}}", root))

    links, missing_tables = [], []
    for row in rows:
        slug = row["slug"]
        page_dir = SITE / slug
        page_dir.mkdir()

        table = row.get("table") or ""
        if not table:
            missing_tables.append(row["display_name"])
        disc_inner, aria, table_phrase = table_bits(table)

        page = render(
            salutation_for(row),
            "You are seated at",
            disc_inner, aria, welcome,
            row.get("note") or "",
            mates_html(row, table_phrase, show_mates),
            row["display_name"],
            "../",
        )
        (page_dir / "index.html").write_text(page, encoding="utf-8")

        url = f"{site_url}/{slug}/" if site_url else f"/{slug}/"
        links.append({"display_name": row["display_name"],
                      "greeting": row.get("greeting") or row["display_name"],
                      "table": table, "url": url, "sent": row.get("sent", "")})
        print(f"  page:  /{slug}/  ({row['display_name']}"
              + (f" — Table {table})" if table else " — NO TABLE YET)"))

    # links.csv for mail-merge / texting
    with (ROOT / "links.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["display_name", "greeting", "table", "url", "sent"])
        w.writeheader()
        w.writerows(links)

    # optional QR codes
    if make_qr:
        try:
            import qrcode
            qr_dir = ROOT / "qr-codes"
            qr_dir.mkdir(exist_ok=True)
            for l in links:
                if not site_url:
                    print("  ! set site_url in config.json to generate QR codes"); break
                img = qrcode.make(l["url"])
                safe = re.sub(r"[^a-z0-9-]+", "-", l["display_name"].lower()).strip("-")
                img.save(qr_dir / f"{safe}.png")
            else:
                print("  QR codes -> qr-codes/")
        except ImportError:
            print("  ! qrcode not installed (pip install qrcode) — skipped")

    # robots.txt, 404, landing page (generic — shows no table)
    (SITE / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    generic_inner = ('<p class="disc-num word">Welcome</p>')
    generic = render(
        "Dear friends and family,",
        "Tonight we celebrate",
        generic_inner,
        "Welcome to our reception",
        "This page can't tell which family you are. Please open the personal "
        "link we sent you to see your table, or ask anyone at the welcome table.",
        "",
        "",
        "Our Wonderful Guests",
        "./",
    )
    (SITE / "index.html").write_text(generic, encoding="utf-8")
    (SITE / "404.html").write_text(generic, encoding="utf-8")

    print(f"\nBuilt {len(links)} page(s) into site/ — links written to links.csv")
    if missing_tables:
        print(f"  ! {len(missing_tables)} famil{'y' if len(missing_tables)==1 else 'ies'} still have no table assigned")

if __name__ == "__main__":
    main()
