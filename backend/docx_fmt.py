"""DOCX: dịch theo đoạn, giữ style/heading/bảng/danh sách/header/footer/chú thích; chỉ thay chữ trong các run."""
import copy, subprocess, tempfile, shutil
from pathlib import Path
from lxml import etree
from docx import Document
from docx.enum.text import WD_COLOR_INDEX
from docx.text.run import Run
from docx.oxml import parse_xml
from docx.oxml.ns import qn
import highlight, tags

W_R, W_T, W_P, W_RPR, LINK, INS = qn("w:r"), qn("w:t"), qn("w:p"), qn("w:rPr"), qn("w:hyperlink"), qn("w:ins")

def doc_to_docx(src, outdir):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe: raise ValueError("Cần LibreOffice để đọc file .doc — hãy cài LibreOffice hoặc lưu thành .docx.")
    with tempfile.TemporaryDirectory() as prof:
        subprocess.run([exe, f"-env:UserInstallation=file://{prof}", "--headless", "--convert-to", "docx", "--outdir", str(outdir), str(src)],
                       capture_output=True, timeout=240)
    out = Path(outdir) / (Path(src).stem + ".docx")
    if not out.exists(): raise ValueError("Không chuyển được file .doc sang .docx.")
    return out

def _parts(doc):
    """[(part, gốc XML, tên khu vực)] — thân bài, header/footer, chú thích chân trang/cuối."""
    out = [(None, doc.element.body, "Nội dung")]
    for rel in doc.part.rels.values():
        if rel.is_external: continue
        kind = rel.reltype.rsplit("/", 1)[-1]
        if kind in ("header", "footer"): out.append((None, rel.target_part.element, "Header / Footer"))
        elif kind in ("footnotes", "endnotes"): out.append((rel.target_part, parse_xml(rel.target_part.blob), "Chú thích"))
    return out

def _tokens(p):
    """Phân rã đoạn thành [(loại, phần tử/chữ, rPr, liên kết bao ngoài)]."""
    toks, field = [], 0
    def run(r, wrap):
        nonlocal field
        rpr = r.find(W_RPR)
        for ch in r:
            if ch.tag == W_RPR: continue
            fc = ch.get(qn("w:fldCharType")) if ch.tag == qn("w:fldChar") else None
            if fc == "begin": field += 1
            if ch.tag == W_T and not field: toks.append(("t", ch.text or "", rpr, wrap))
            else: toks.append(("x", ch, rpr, wrap))
            if fc == "end": field -= 1
    content = []
    for el in p:
        if el.tag == W_R: run(el, None); content.append(el)
        elif el.tag in (LINK, INS) and el.find(W_R) is not None:
            for r in el.findall(W_R): run(r, el if el.tag == LINK else None)
            content.append(el)
        elif el.tag in (qn("w:fldSimple"), qn("m:oMath"), qn("m:oMathPara")):
            toks.append(("e", el, None, None)); content.append(el)
    return toks, content

def _encode(toks):
    """Chữ kèm thẻ. Định dạng chiếm nhiều chữ nhất là 'mặc định' (không cần thẻ)."""
    key = lambda rpr, wrap: (etree.tostring(rpr) if rpr is not None else b"", id(wrap) if wrap is not None else 0)
    weight = {}
    for t in toks:
        if t[0] == "t" and t[3] is None: weight[key(t[2], None)] = weight.get(key(t[2], None), 0) + len(t[1])
    base = max(weight, key=weight.get) if weight else (b"", 0)
    styles, keys, xs, out, cur, base_rpr = {}, {}, {}, "", None, None
    for t in toks:
        if t[0] == "t":
            k = key(t[2], t[3])
            if k == base:
                base_rpr = t[2]
                if cur: out += f"</g{cur}>"; cur = None
            else:
                if k not in keys: keys[k] = len(keys) + 1; styles[keys[k]] = (t[2], t[3])
                if cur != keys[k]:
                    if cur: out += f"</g{cur}>"
                    cur = keys[k]; out += f"<g{cur}>"
            out += t[1]
        else:
            if cur: out += f"</g{cur}>"; cur = None
            n = len(xs) + 1; xs[n] = t; out += f"<x{n}/>"
    if cur: out += f"</g{cur}>"
    return out, styles, xs, base_rpr

def _run(rpr, child):
    r = parse_xml('<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>')
    if rpr is not None: r.append(copy.deepcopy(rpr))
    r.append(child); return r

def _t(text):
    t = parse_xml('<w:t xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xml:space="preserve"/>'); t.text = text; return t

def _rebuild(p, tr):
    toks, content = _tokens(p)
    src, styles, xs, base_rpr = _encode(toks)
    if not content: return
    items = []   # (liên kết bao ngoài, phần tử)
    def walk(nodes, rpr, wrap):
        for n in nodes:
            if isinstance(n, str):
                if n: items.append((wrap, _run(rpr, _t(n))))
            elif n[0] == "g":
                r2, w2 = styles.get(n[1], (rpr, wrap)); walk(n[2], r2, w2)
            elif n[1] in xs:
                kind, el, r2, w2 = xs[n[1]]
                items.append((w2, copy.deepcopy(el) if kind == "e" else _run(r2, copy.deepcopy(el))))
    walk(tags.safe_tree(tr, src), base_rpr, None)
    at = p.index(content[0])
    for el in content: p.remove(el)
    group = None
    for wrap, el in items:
        if wrap is None: group = None; p.insert(at, el); at += 1; continue
        if group is None or group[0] is not wrap:
            h = copy.deepcopy(wrap)
            for c in list(h): h.remove(c)
            p.insert(at, h); at += 1; group = (wrap, h)
        group[1].append(el)

def mark(p, quotes):
    """Tô vàng các đoạn trích trong một đoạn Word, tách run đúng chỗ, giữ định dạng sẵn có."""
    if not quotes: return
    runs = [(r, "".join(t.text or "" for t in r.findall(W_T))) for r in p.iter(W_R) if r.find(W_T) is not None]
    found = highlight.spans("".join(t for _, t in runs), quotes); at = 0
    for r, text in runs:
        start, at = at, at + len(text)
        cuts = sorted({0, len(text), *(x - start for span in found for x in span if start < x < at)})
        if not any(a < at and b > start for a, b in found): continue
        if any(c.tag not in (W_RPR, W_T) for c in r):      # run có cả ảnh/chú thích: tô cả run, không tách
            Run(r, None).font.highlight_color = WD_COLOR_INDEX.YELLOW; continue
        for a, b in zip(cuts, cuts[1:]):
            piece = copy.deepcopy(r)
            for t in piece.findall(W_T): piece.remove(t)
            piece.append(_t(text[a:b]))
            if any(x <= start + a and start + b <= y for x, y in found): Run(piece, None).font.highlight_color = WD_COLOR_INDEX.YELLOW
            r.addprevious(piece)
        r.getparent().remove(r)

def _paragraphs(root):
    return list(root.iter(W_P))

def extract(path):
    doc = Document(path); segs, units = [], []
    for pi, (_, root, name) in enumerate(_parts(doc)):
        chapter = name
        for k, p in enumerate(_paragraphs(root)):
            text = _encode(_tokens(p)[0])[0]
            if not any(c.isalpha() for c in tags.plain(text)): continue
            st = p.find(f"{qn('w:pPr')}/{qn('w:pStyle')}"); style = (st.get(qn("w:val")) or "") if st is not None else ""
            head = style.lower().startswith(("heading", "title"))
            if head and pi == 0: chapter = tags.plain(text)[:80]
            if not units or units[-1]["label"] != chapter: units.append({"label": chapter})
            segs.append({"id": len(segs), "unit": len(units) - 1, "text": text, "kind": "heading" if head else "text", "part": pi, "para": k})
    return segs, units

def build(path, segs, bilingual, out):
    doc = Document(path); parts = _parts(doc)
    paras = [_paragraphs(root) for _, root, _ in parts]
    for s in segs:
        if not s.get("tr"): continue
        p = paras[s["part"]][s["para"]]
        if bilingual:
            q = copy.deepcopy(p)
            sect = q.find(f"{qn('w:pPr')}/{qn('w:sectPr')}")
            if sect is not None: sect.getparent().remove(sect)
            for el in list(q.iter(qn("w:footnoteReference"), qn("w:endnoteReference"), qn("w:drawing"), qn("w:bookmarkStart"), qn("w:bookmarkEnd"))):
                el.getparent().remove(el)
            p.addnext(q); _rebuild(q, s["tr"]); mark(q, s.get("hl"))
        else: _rebuild(p, s["tr"]); mark(p, s.get("hl"))
    for part, root, _ in parts:
        if part is not None: part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    doc.save(out)
