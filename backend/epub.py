"""EPUB (và MOBI/AZW3 sau khi chuyển): dịch từng khối trong XHTML, giữ CSS, ảnh, chú thích, mục lục."""
import copy, html, posixpath, re, shutil, subprocess, tempfile, uuid, zipfile
from pathlib import Path
from urllib.parse import unquote
from lxml import etree
import highlight, tags

BLOCK = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "td", "th", "caption", "figcaption", "dt", "dd", "div", "aside", "section",
         "article", "body", "ul", "ol", "table", "tr", "tbody", "thead", "tfoot", "figure", "nav", "header", "footer", "dl", "hr", "pre"}
ATOMIC = {"img", "br", "svg", "math", "code", "pre", "script", "style", "hr", "video", "audio", "object", "iframe"}
XML = etree.XMLParser(recover=True, resolve_entities=False, no_network=True, huge_tree=False)
MAX_UNZIPPED = 800 << 20
EPUB_NS = "http://www.idpf.org/2007/ops"

def _local(el): return etree.QName(el).localname.lower() if isinstance(el.tag, str) else ""

def _opf(z):
    c = etree.fromstring(z.read("META-INF/container.xml"), XML)
    path = c.find(".//{*}rootfile").get("full-path")
    opf = etree.fromstring(z.read(path), XML); base = posixpath.dirname(path)
    man = {i.get("id"): (posixpath.normpath(posixpath.join(base, unquote(i.get("href")))), i.get("media-type", ""), i.get("properties", ""))
           for i in opf.findall(".//{*}manifest/{*}item")}
    spine = [man[r.get("idref")][0] for r in opf.findall(".//{*}spine/{*}itemref") if r.get("idref") in man]
    docs = spine + [p for p, mt, pr in man.values() if "nav" in pr.split() and p not in spine]
    ncx = [p for p, mt, _ in man.values() if mt == "application/x-dtbncx+xml"]
    return path, docs, ncx

def _atomic(el):
    if not isinstance(el.tag, str): return True
    n = _local(el)
    if n in ATOMIC: return True
    ref = el.get(f"{{{EPUB_NS}}}type", "") == "noteref" or el.get("role") == "doc-noteref"
    return ref or (n in ("a", "sup") and not any(c.isalpha() for c in "".join(el.itertext())))     # số chú thích, mốc trang

def _has_block(el): return any(_local(c) in BLOCK for c in el.iterdescendants())

def _letters(el): return any(c.isalpha() for c in "".join(el.itertext()))

def _wrap_loose(el):
    """Phần tử vừa có chữ trực tiếp vừa có khối con (vd. li chứa ul): bọc chữ rời vào <span> để dịch được."""
    ns = etree.QName(el).namespace; mk = lambda: etree.Element(f"{{{ns}}}span" if ns else "span")
    run = None
    if el.text and el.text.strip():
        run = mk(); run.set("data-bht", "1"); run.text, el.text = el.text, None; el.insert(0, run)
    for child in list(el):
        if child is run: continue
        if _local(child) in BLOCK:
            run = None
            if child.tail and child.tail.strip():
                run = mk(); run.set("data-bht", "1"); run.text, child.tail = child.tail, None; child.addnext(run)
        elif run is not None: run.append(child)
        elif (_letters(child)) or (child.tail and child.tail.strip()):
            run = mk(); run.set("data-bht", "1"); child.addprevious(run); run.append(child)

def _blocks(root):
    body = root.find(".//{*}body")
    if body is None: return []
    for el in list(body.iter()):
        if isinstance(el.tag, str) and _local(el) in BLOCK and _has_block(el): _wrap_loose(el)
    out = []
    def walk(el):
        if _local(el) in ATOMIC: return
        if (_local(el) in BLOCK or el.get("data-bht")) and not _has_block(el):
            if _letters(el): out.append(el)
            return
        for c in el:
            if isinstance(c.tag, str): walk(c)
    walk(body)
    return out

def encode(el):
    """Nội dung khối → chuỗi có thẻ giữ chỗ + bảng tra lại."""
    gs, xs = {}, {}
    def inner(e):
        s = (e.text or "")
        for c in e:
            if _atomic(c):
                n = len(xs) + 1; xs[n] = c; s += f"<x{n}/>"
            else:
                n = len(gs) + 1; gs[n] = c; s += f"<g{n}>{inner(c)}</g{n}>"
            s += c.tail or ""
        return s
    return re.sub(r"\s+", " ", inner(el)).strip(), gs, xs

def apply(el, tr):
    src, gs, xs = encode(el)
    tree = tags.safe_tree(tr, src)
    def fill(node, parts):
        last = None
        for p in parts:
            if isinstance(p, str):
                if last is None: node.text = (node.text or "") + p
                else: last.tail = (last.tail or "") + p
                continue
            if p[0] == "g":
                o = gs[p[1]]; new = etree.Element(o.tag, attrib=dict(o.attrib), nsmap=o.nsmap); fill(new, p[2])
            else:
                new = copy.deepcopy(xs[p[1]]); new.tail = None
            node.append(new); last = new
    old = copy.deepcopy(el)          # giữ bản sao để gs/xs còn nguyên khi xoá con
    for c in list(el): el.remove(c)
    el.text = None
    fill(el, tree)
    return old

def mark(el, quotes):
    """Bọc <mark> quanh các đoạn trích, kể cả khi đoạn trích vắt qua thẻ in đậm / liên kết."""
    if not quotes: return
    nodes = []          # (phần tử, "text" | "tail") theo thứ tự đọc
    def walk(e):
        if e.text and not _atomic(e): nodes.append((e, "text"))
        for c in e:
            if not _atomic(c): walk(c)
            if c.tail: nodes.append((c, "tail"))
    walk(el)
    found = highlight.spans("".join(getattr(e, a) for e, a in nodes), quotes); at = 0
    ns = etree.QName(el).namespace; tag = f"{{{ns}}}mark" if ns else "mark"
    for e, attr in nodes:
        text = getattr(e, attr); start, at = at, at + len(text)
        local = [(max(a, start) - start, min(b, at) - start) for a, b in found if a < at and b > start]
        if not local: continue
        marks, pos = [], local[0][0]
        for k, (a, b) in enumerate(local):
            m = etree.Element(tag); m.text = text[a:b]
            m.tail = text[b:local[k + 1][0] if k + 1 < len(local) else len(text)]
            marks.append(m)
        setattr(e, attr, text[:pos])
        parent, index = (e, 0) if attr == "text" else (e.getparent(), e.getparent().index(e) + 1)
        for k, m in enumerate(marks): parent.insert(index + k, m)

def _units_files(z):
    path, docs, ncx = _opf(z)
    return path, [d for d in docs if d in z.namelist()], [n for n in ncx if n in z.namelist()]

def _locked(z, needed):
    """Chỉ coi là khoá DRM khi chính file chữ bị mã hoá. encryption.xml thường chỉ làm rối font (IDPF / Adobe) — vẫn đọc được."""
    if "META-INF/encryption.xml" not in z.namelist(): return False
    root = etree.fromstring(z.read("META-INF/encryption.xml"), XML)
    locked = {posixpath.normpath(unquote(r.get("URI", "")).lstrip("/")) for r in root.iter("{*}CipherReference")}
    return any(f in locked for f in needed)

def extract(src):
    segs, units = [], []
    with zipfile.ZipFile(src) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED: raise ValueError("EPUB giải nén quá lớn.")
        _, docs, ncx = _units_files(z)
        if _locked(z, docs + ncx): raise ValueError("Sách có khoá DRM (phần chữ bị mã hoá) — không xử lý được.")
        for f in docs:
            root = etree.fromstring(z.read(f), XML); blocks = _blocks(root)
            if not blocks: continue
            head = next((b for b in blocks if _local(b) in ("h1", "h2", "h3")), None)
            units.append({"label": (tags.plain(encode(head)[0]) if head is not None else posixpath.basename(f))[:80]})
            for k, b in enumerate(blocks):
                segs.append({"id": len(segs), "unit": len(units) - 1, "text": encode(b)[0], "file": f, "index": k,
                             "kind": "heading" if re.fullmatch(r"h\d", _local(b)) else "text"})
        for f in ncx:
            root = etree.fromstring(z.read(f), XML)
            items = [t for t in root.iter("{*}text") if (t.text or "").strip() and _local(t.getparent()) == "navLabel"]
            if items:
                units.append({"label": "Mục lục"})
                for k, t in enumerate(items):
                    segs.append({"id": len(segs), "unit": len(units) - 1, "text": t.text.strip(), "file": f, "index": k, "kind": "toc"})
    if not segs: raise ValueError("Không tìm thấy chữ trong sách.")
    return segs, units

def build(src, segs, bilingual, lang, out):
    by = {}
    for s in segs: by.setdefault(s["file"], []).append(s)
    with zipfile.ZipFile(src) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as o:
        opf_path, docs, ncx = _units_files(z)
        o.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        for info in z.infolist():
            name = info.filename
            if name == "mimetype": continue
            data = z.read(name)
            if name in by and name in ncx:
                root = etree.fromstring(data, XML)
                items = [t for t in root.iter("{*}text") if (t.text or "").strip() and _local(t.getparent()) == "navLabel"]
                for s in by[name]:
                    if s.get("tr"): items[s["index"]].text = tags.plain(s["tr"])
                data = etree.tostring(root, xml_declaration=True, encoding="utf-8")
            elif name in by:
                root = etree.fromstring(data, XML); blocks = _blocks(root)
                for s in by[name]:
                    if not s.get("tr"): continue
                    b = blocks[s["index"]]; old = apply(b, s["tr"]); mark(b, s.get("hl"))
                    if bilingual and not any(_local(a) == "nav" for a in b.iterancestors()):
                        # bản gốc đứng trước, ngay trong cùng khối (không làm hỏng bảng/danh sách)
                        ns = etree.QName(b).namespace; q = lambda n: f"{{{ns}}}{n}" if ns else n
                        orig = etree.Element(q("span"), attrib={"class": "bht-src", "style": "display:block;opacity:.65;font-style:italic"})
                        orig.text = tags.plain(encode(old)[0])
                        orig.tail = b.text; b.text = None; b.insert(0, orig)
                data = etree.tostring(root, xml_declaration=True, encoding="utf-8")
            elif name == opf_path:
                root = etree.fromstring(data, XML)
                for el in root.iter("{http://purl.org/dc/elements/1.1/}language"): el.text = lang
                data = etree.tostring(root, xml_declaration=True, encoding="utf-8")
            o.writestr(name, data)

def _wrap_html(page, assets, out, title):
    """MOBI đời cũ chỉ cho ra một file HTML → đóng gói thành EPUB tối thiểu."""
    from lxml import html as lh
    root = lh.document_fromstring(Path(page).read_bytes())
    body = root.find("body")
    xhtml = etree.tostring(body if body is not None else root, method="xml", encoding="unicode")
    xhtml = f'<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{html.escape(title)}</title></head>{xhtml}</html>'
    imgs = [p for p in Path(assets).rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif")]
    items = "".join(f'<item id="i{i}" href="{p.relative_to(assets).as_posix()}" media-type="image/{ {"jpg":"jpeg"}.get(p.suffix[1:].lower(), p.suffix[1:].lower())}"/>' for i, p in enumerate(imgs))
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("c.opf", f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">{uuid.uuid4()}</dc:identifier><dc:title>{html.escape(title)}</dc:title><dc:language>en</dc:language></metadata><manifest><item id="c" href="content.xhtml" media-type="application/xhtml+xml"/>{items}</manifest><spine><itemref idref="c"/></spine></package>')
        z.writestr("content.xhtml", xhtml)
        for p in imgs: z.write(p, p.relative_to(assets).as_posix())

def kindle_to_epub(src, out, title):
    exe = shutil.which("ebook-convert")
    if exe:
        r = subprocess.run([exe, str(src), str(out)], capture_output=True, timeout=600)
        if r.returncode == 0 and Path(out).exists(): return
    import mobi
    try: tmp, main = mobi.extract(str(src))
    except Exception as e: raise ValueError(f"Không đọc được MOBI/AZW3 (có thể có DRM). Cài Calibre để hỗ trợ tốt hơn. ({str(e)[:100]})")
    try:
        if main.lower().endswith(".epub"): shutil.copy(main, out)
        elif main.lower().endswith((".html", ".htm")): _wrap_html(main, Path(main).parent, out, title)
        else: raise ValueError("Định dạng Kindle này cần Calibre (ebook-convert).")
    finally: shutil.rmtree(tmp, ignore_errors=True)

def to_kindle(epub, fmt):
    exe = shutil.which("ebook-convert")
    if not exe: raise ValueError(f"Máy chủ chưa cài Calibre. Tải EPUB rồi chạy: ebook-convert sach.epub sach.{fmt}")
    out = str(epub) + "." + fmt
    r = subprocess.run([exe, str(epub), out], capture_output=True, timeout=600)
    if r.returncode: raise ValueError("Calibre chuyển đổi thất bại.")
    return out
