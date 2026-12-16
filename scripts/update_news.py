
import json, re, urllib.request, urllib.parse, datetime, email.utils, xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

P = Path('news-data.json')

SOURCES = {
    'BFH decisions': (
        'https://www.bundesfinanzhof.de/de/precedent.rss',
        None
    ),
    'BFH press': (
        'https://www.bundesfinanzhof.de/de/news.rss',
        None
    ),
    'BMF': (
        None,
        'https://www.bundesfinanzministerium.de/Content/DE/Standardartikel/Service/rss_base.html'
    )
}

class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, t, a):
        a = dict(a)
        h = a.get('href', '')
        typ = a.get('type', '')
        if h and (
            'rss' in h.lower()
            or 'rss' in typ.lower()
            or 'atom+xml' in typ.lower()
        ):
            self.links.append(h)

def get(u):
    req = urllib.request.Request(
        u,
        headers={
            'User-Agent': 'AIG News Reader/1.0 (public RSS headlines)'
        }
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(4_000_000)

def parse(raw, base, source):
    root = ET.fromstring(raw)
    out = []

    for x in root.iter():
        if x.tag.split('}')[-1] not in ('item', 'entry'):
            continue

        fields = {
            c.tag.split('}')[-1]: c for c in x
        }

        title = (
            ''.join(fields['title'].itertext()).strip()
            if 'title' in fields else ''
        )

        l = fields.get('link')

        url = urllib.parse.urljoin(
            base,
            (l.get('href') or l.text or '')
            if l is not None else ''
        )

        date = None

        for k in ('pubDate', 'published', 'updated', 'date'):
            if k in fields and fields[k].text:
                v = fields[k].text.strip()

                try:
                    d = email.utils.parsedate_to_datetime(v)
                except Exception:
                    try:
                        d = datetime.datetime.fromisoformat(
                            v.replace('Z', '+00:00')
                        )
                    except Exception:
                        continue

                if d.tzinfo is None:
                    d = d.replace(tzinfo=datetime.timezone.utc)

                date = d.isoformat()
                break

        if not title or not url.startswith('https://') or not date:
            continue

        t = title.lower()

        if re.search(
            r'umsatzsteuer|vorsteuer|mehrwertsteuer|e-rechnung|\bustg\b|\bvat\b',
            t
        ):
            cat = 'VAT'

        elif re.search(
            r'körperschaftsteuer|gewerbesteuer|unternehmensteuer',
            t
        ):
            cat = 'Corporate tax'

        elif re.search(
            r'bilanz|rechnungslegung|\bhgb\b|\bifrs\b|buchführung',
            t
        ):
            cat = 'Accounting'

        else:
            cat = 'Tax law'

        if source == 'BMF' and cat == 'Tax law':
            if not re.search(
                r'steuer|abgabenordnung|finanzverwaltung|zoll',
                t
            ):
                continue

        out.append(dict(
            title=title,
            url=url,
            date=date,
            category=cat,
            source=source
        ))

    return out

def main():
    old = (
        json.loads(P.read_text())
        if P.exists() else {'items': []}
    )

    items = []
    health = {}
    success = False

    for source, (feed, page) in SOURCES.items():
        try:
            urls = [feed] if feed else []

            if page:
                p = Links()
                p.feed(get(page).decode('utf-8', 'replace'))

                urls = list(dict.fromkeys(
                    urllib.parse.urljoin(page, h)
                    for h in p.links
                    if urllib.parse.urlparse(
                        urllib.parse.urljoin(page, h)
                    ).hostname == 'www.bundesfinanzministerium.de'
                ))[:25]

            current = []
            parsed = False

            for u in urls:
                try:
                    current.extend(parse(get(u), u, source))
                    parsed = True
                except Exception as e:
                    print(source, u, str(e)[:160])

            if not parsed:
                raise RuntimeError('No readable feed')

            items.extend(current)
            health[source] = 'ok'
            success = True

        except Exception as e:
            print(source, str(e))
            health[source] = 'unavailable'

            items.extend(
                i for i in old.get('items', [])
                if i['source'] == source
            )

    items = sorted(
        {i['url']: i for i in items}.values(),
        key=lambda i: datetime.datetime.fromisoformat(i['date']),
        reverse=True
    )[:150]

    P.write_text(
        json.dumps(
            {
                'updated': (
                    datetime.datetime.now(
                        datetime.timezone.utc
                    ).isoformat()
                    if success else old.get('updated')
                ),
                'sources': health,
                'items': items
            },
            ensure_ascii=False,
            indent=2
        )
    )

if __name__ == '__main__':
    main()
