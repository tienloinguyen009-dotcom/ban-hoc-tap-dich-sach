"""Xuất Word (.docx) từ PDF, ảnh, EPUB: giữ thứ tự đọc, tiêu đề, bảng, ảnh; dạng chữ chảy để sửa tiếp trong Word."""
import io, posixpath, re, zipfile
from statistics import median
from urllib.parse import unquote
import pymupdf as fitz
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor, Inches
from lxml import etree
import docx_fmt, epub, layout, pdf, tags

BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
def clean(t): return BAD.sub("", tags.plain(t))

def _new():
    d = Document()
    for name in ("Normal", "Title", "Heading 1", "Heading 2"):
        st = d.styles[name]; st.font.name = "Times New Roman"
        rf = st.element.get_or_add_rPr().get_or_add_rFonts()
        for k in list(rf.attrib): del rf.attrib[k]
        for k in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"): rf.set(qn(k), "Times New Roman")
    d.styles["Normal"].font.size = Pt(12)
    return d

def _source(d, text):
    r = d.add_paragraph().add_run(clean(text)); r.italic = True; r.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

def _para(d, s, bi, level=0, bold=False, italic=False, center=False):
    if bi and s.get("tr"): _source(d, s["text"])
    p = d.add_heading(level=level) if level else d.add_paragraph()
    r = p.add_run(clean(s.get("tr") or s["text"]))
    r.bold = bold or None; r.italic = italic or None
    docx_fmt.mark(p._p, s.get("hl"))
    if center: p.alignment = WD_ALIGN_PARAGRAPH.CENTER

def _picture(d, data):
    try:
        pic = d.add_picture(io.BytesIO(data))
        sec = d.sections[-1]; most = sec.page_width - sec.left_margin - sec.right_margin
        if pic.width > most: pic.height, pic.width = int(pic.height * most / pic.width), most
    except Exception: pass                       # định dạng ảnh Word không nhận (SVG, WebP…)

def _table(d, cells, bi):
    rows = []
    for s in sorted(cells, key=lambda s: (s["cell"][1], s["cell"][0])):
        if not rows or abs(rows[-1][0]["cell"][1] - s["cell"][1]) > 3: rows.append([])
        rows[-1].append(s)
    lefts = []
    for x in sorted(s["cell"][0] for s in cells):
        if not lefts or x - lefts[-1] > 6: lefts.append(x)
    t = d.add_table(rows=len(rows), cols=len(lefts)); t.style = "Table Grid"
    for i, row in enumerate(rows):
        for s in row:
            col = min(range(len(lefts)), key=lambda k: abs(lefts[k] - s["cell"][0]))
            text = clean(s.get("tr") or s["text"])
            if bi and s.get("tr"): text = clean(s["text"]) + "\n" + text
            cell = t.cell(i, col); cell.text = (cell.text + "\n" + text).strip()
            for q in cell.paragraphs: docx_fmt.mark(q._p, s.get("hl"))

def _untranslated(page, mine):
    """Chữ không cần dịch (ô chỉ có số, công thức…) vẫn phải có mặt trong file Word."""
    done = [fitz.Rect(r) for s in mine for r in s["lines"]]
    hs, vs = pdf._rules(page); out = []
    for b in page.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            for sp in line["spans"]:
                text, r = sp["text"].strip(), fitz.Rect(sp["bbox"])
                c = fitz.Point((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)
                if not text or any(c in q for q in done): continue
                cell = pdf._cell_at(c, hs, vs) if hs and vs else None
                if not cell and text.isdigit() and (r.y0 < 60 or r.y1 > page.rect.height - 60): continue   # số trang
                item = {"text": text, "bbox": list(r), "size": sp["size"], "kind": "cell" if cell else "text", "bold": False, "italic": False, "align": "left"}
                if cell: item["cell"] = list(cell)
                out.append(item)
    return out

def _flow(page, mine):
    """Gom các ô liền nhau thành một bảng rồi mới xếp thứ tự đọc, để bảng không bị cột văn bản chia đôi."""
    items = mine + _untranslated(page, mine)
    groups = []
    for s in sorted((s for s in items if s["kind"] == "cell"), key=lambda s: s["cell"][1]):
        g = groups[-1] if groups else None
        if g and s["cell"][1] <= g["bbox"][3] + 6:
            g["cells"].append(s); g["bbox"] = pdf._union([g["bbox"], s["cell"]])
        else: groups.append({"cells": [s], "bbox": list(s["cell"])})
    return layout.reading_order([s for s in items if s["kind"] != "cell"] + groups, page.rect.width)

def from_pages(path, segs, bi, out):
    """PDF và ảnh: mỗi trang gốc bắt đầu một trang Word mới."""
    d = _new(); src = fitz.open(path)
    base = median([s["size"] for s in segs]) if segs else 11
    for n, page in enumerate(src):
        if n: d.add_page_break()
        mine = [s for s in segs if s["unit"] == n]
        area = page.rect.width * page.rect.height
        pics = [fitz.Rect(i["bbox"]) & page.rect for i in page.get_image_info()]
        pics = sorted([r for r in pics if not r.is_empty and r.width > 20 and r.height > 20 and r.get_area() < area * 0.8], key=lambda r: r.y0)
        def flush(y):
            while pics and pics[0].y0 < y: _picture(d, page.get_pixmap(clip=pics.pop(0), dpi=150).tobytes("png"))
        for s in _flow(page, mine):
            flush(s["bbox"][1])
            if "cells" in s: _table(d, s["cells"], bi); d.add_paragraph(); continue
            ratio = s["size"] / base
            level = (1 if ratio >= 1.5 else 2) if ratio >= 1.2 and len(s["text"]) < 200 and s["kind"] != "ocr" else 0
            _para(d, s, bi, level, s["bold"], s["italic"], s["align"] == "center")
        flush(float("inf"))
    src.close(); d.save(out)

def from_epub(path, segs, bi, out):
    d = _new(); by = {(s["file"], s["index"]): s for s in segs if s["kind"] != "toc"}
    with zipfile.ZipFile(path) as z:
        _, docs, _ = epub._units_files(z); first = True
        for f in docs:
            if "nav" in posixpath.basename(f).lower(): continue
            root = etree.fromstring(z.read(f), epub.XML); blocks = epub._blocks(root)
            index = {b: k for k, b in enumerate(blocks)}
            body = root.find(".//{*}body")
            if body is None: continue
            if not first: d.add_page_break()
            first = False
            for el in body.iter():
                if not isinstance(el.tag, str): continue
                name = epub._local(el)
                if el in index:
                    s = by.get((f, index[el]))
                    if not s: continue
                    m = re.fullmatch(r"h([1-6])", name)
                    quote = name == "blockquote" or any(epub._local(a) == "blockquote" for a in el.iterancestors())
                    _para(d, s, bi, min(int(m.group(1)), 2) if m else 0, italic=quote)
                elif name in ("img", "image"):
                    href = el.get("src") or el.get("href") or el.get("{http://www.w3.org/1999/xlink}href")
                    if not href: continue
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(f), unquote(href)))
                    if target in z.namelist(): _picture(d, z.read(target))
    d.save(out)
