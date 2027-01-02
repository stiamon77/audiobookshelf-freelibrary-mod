"""FB2 into EPUB: Audiobookshelf does not open FB2, and many Russian texts exist only in it."""
import base64
import re
import uuid
import xml.etree.ElementTree as ET
import zipfile
from html import escape

XLINK = '{http://www.w3.org/1999/xlink}href'
WRAP = {'p': 'p', 'emphasis': 'em', 'strong': 'strong', 'strikethrough': 's', 'sub': 'sub', 'sup': 'sup', 'code': 'code', 'subtitle': 'h3', 'cite': 'blockquote',
        'epigraph': 'blockquote', 'poem': 'div', 'stanza': 'div', 'v': 'p', 'text-author': 'p', 'date': 'p', 'table': 'table', 'tr': 'tr', 'td': 'td', 'th': 'th', 'annotation': 'div'}
CSS = 'p{margin:0;text-indent:1.3em}h1,h2,h3{text-align:center}blockquote{margin:1em 0 1em 20%}.stanza{margin:1em 0 1em 2em}.v{text-indent:0}.text-author{text-align:right;font-style:italic}img{max-width:100%}'
PICTURES = {'image/jpeg': 'jpg', 'image/jpg': 'jpg', 'image/png': 'png', 'image/gif': 'gif'}
PAGE = '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"{}><head><title>{}</title><link rel="stylesheet" type="text/css" href="style.css"/></head><body>{}</body></html>'


def tag(x):
    return x.tag.rsplit('}', 1)[-1] if isinstance(x.tag, str) else ''


def child(x, *names):
    for name in names:
        x = next((c for c in x if tag(c) == name), None) if x is not None else None
    return x


def words(x):
    return ' '.join(''.join(x.itertext()).split()) if x is not None else ''


def read(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            raw = z.read(next(n for n in z.namelist() if n.lower().endswith('.fb2')))
    else:
        with open(path, 'rb') as f:
            raw = f.read()
    if b'<!ENTITY' in raw[:65536]:  # nothing honest needs them, and they can grow without end
        raise ValueError('entities in FB2')
    try:
        return ET.fromstring(raw)
    except (ET.ParseError, ValueError, LookupError):  # often declared as something else than it is
        for code in ('utf-8', 'cp1251'):
            try:
                text = re.sub(r'^\ufeff?\s*<\?xml[^>]*\?>', '', raw.decode(code))
                return ET.fromstring(re.sub(r'&(?!#?\w+;)', '&amp;', re.sub('[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)))
            except (UnicodeDecodeError, ET.ParseError):
                pass
        raise ValueError('not FB2') from None


def fb2_to_epub(source, target):
    root = read(source)
    if tag(root) != 'FictionBook':
        raise ValueError('not FB2')
    about = child(root, 'description', 'title-info')
    title = words(child(about, 'book-title')) if about is not None else ''
    authors = [' '.join(filter(None, (words(child(a, n)) for n in ('first-name', 'middle-name', 'last-name')))) for a in (about if about is not None else []) if tag(a) == 'author']
    lang = words(child(about, 'lang')) if about is not None else ''
    lang = lang if re.fullmatch(r'[A-Za-z]{2,3}(-\w+)*', lang) else 'ru'
    pictures = {}
    for b in root:
        if tag(b) == 'binary' and b.get('content-type', '').lower() in PICTURES:
            try:
                pictures[b.get('id')] = (f"p{len(pictures)}.{PICTURES[b.get('content-type').lower()]}", b.get('content-type').lower().replace('jpg', 'jpeg'), base64.b64decode(''.join((b.text or '').split())))
            except ValueError:
                pass
    pages, contents, where = [], [], {}  # pages: [[title, html]]; where: anchor -> page

    def picture(x):
        found = pictures.get((x.get(XLINK) or x.get('href') or '').lstrip('#'))
        return f'<img src="{found[0]}" alt=""/>' if found else ''

    def html(x):
        """What is inside of an element"""
        out = [escape(x.text or '')]
        for c in x:
            name = tag(c)
            if name == 'image':
                out.append(picture(c))
            elif name == 'empty-line':
                out.append('<br/>')
            elif name == 'a':
                link = c.get(XLINK) or c.get('href') or ''
                out.append(f'<a href="{escape(link)}">{html(c)}</a>' if re.match(r'#|https?://', link) else html(c))
            elif name == 'title':
                out.append(heading(c, 3))
            elif name in WRAP:
                anchor = f' id="{escape(c.get("id"))}"' if c.get('id') else ''
                if c.get('id'):
                    where[c.get('id')] = len(pages)
                out.append(f'<{WRAP[name]}{anchor} class="{name}">{html(c)}</{WRAP[name]}>')
            else:
                out.append(html(c))
            out.append(escape(c.tail or ''))
        return ''.join(out)

    def heading(x, level):
        return f'<h{level}>' + '<br/>'.join(html(p) for p in x if tag(p) == 'p') + f'</h{level}>'

    def section(x, level, shelf):
        """A section with sections inside gives a page for its beginning, then one for each of them."""
        head, at = child(x, 'title'), len(pages)
        inner = [c for c in x if tag(c) == 'section']
        if x.get('id'):
            where[x.get('id')] = at
        name = words(head)[:200]
        page = [name or title, '']
        pages.append(page)
        anchor = f'<a id="{escape(x.get("id"))}"></a>' if x.get('id') else ''
        body = ''.join(heading(c, min(level, 3)) if c is head else picture(c) if tag(c) == 'image' else f'<div>{part(c)}</div>' if tag(c) in ('epigraph', 'cite', 'poem') else part(c)
                       for c in x if tag(c) != 'section')
        page[1] = anchor + body
        entry = [name, at, []]
        if name:
            shelf.append(entry)
        for c in inner:
            section(c, level + 1, entry[2] if name else shelf)
        if not body.strip() and inner:  # nothing but the parts
            page[1] = anchor or ' '

    def part(x):
        holder = ET.Element('x')
        tail, x.tail = x.tail, None
        holder.append(x)
        out = html(holder)
        x.tail = tail
        return out
    for body in (b for b in root if tag(b) == 'body'):
        section(body, 1, contents)
    pages = [p for p in pages]
    if not any(re.sub('<[^>]+>', '', p[1]).strip() for p in pages):
        raise ValueError('FB2 without text')

    def links(text):
        return re.sub(r'href="#([^"]+)"', lambda m: f'href="c{where[m[1]]}.xhtml#{m[1]}"' if m[1] in where else 'href="nav.xhtml"', text)

    def listed(entries):
        return '<ol>' + ''.join(f'<li><a href="c{at}.xhtml">{escape(name)}</a>{listed(kids) if kids else ""}</li>' for name, at, kids in entries) + '</ol>'
    if not contents:
        contents = [[title or '1', 0, []]]
    cover = child(about, 'coverpage', 'image') if about is not None else None
    cover = pictures.get((cover.get(XLINK) or '').lstrip('#')) if cover is not None else None
    cover = cover if cover and len(cover[2]) > 1000 else None  # a dot instead of a picture would take the place of the drawn cover
    items = ''.join(f'<item id="c{n}" href="c{n}.xhtml" media-type="application/xhtml+xml"/>' for n in range(len(pages)))
    items += ''.join(f'<item id="{f[0].replace(".", "-")}" href="{f[0]}" media-type="{f[1]}"{" properties=" + chr(34) + "cover-image" + chr(34) if f is cover else ""}/>' for f in pictures.values())
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('mimetype', 'application/epub+zip', zipfile.ZIP_STORED)
        z.writestr('META-INF/container.xml', '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr('book.opf', '<?xml version="1.0" encoding="utf-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
                   f'<dc:identifier id="id">urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, title + "/" + "/".join(authors))}</dc:identifier><dc:title>{escape(title or "?")}</dc:title>'
                   + ''.join(f'<dc:creator>{escape(a)}</dc:creator>' for a in authors) + f'<dc:language>{lang}</dc:language></metadata><manifest>'
                   '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="css" href="style.css" media-type="text/css"/>'
                   + items + '</manifest><spine>' + ''.join(f'<itemref idref="c{n}"/>' for n in range(len(pages))) + '</spine></package>')
        z.writestr('style.css', CSS)
        z.writestr('nav.xhtml', PAGE.format(' xmlns:epub="http://www.idpf.org/2007/ops"', escape(title), f'<nav epub:type="toc">{listed(contents)}</nav>'))
        for n, (name, text) in enumerate(pages):
            z.writestr(f'c{n}.xhtml', PAGE.format('', escape(name or title), links(text)))
        for name, _, data in pictures.values():
            z.writestr(name, data)
