"""PDF / PDF scan / ảnh: trích khối chữ kèm toạ độ → vẽ lại bản dịch đúng trang, đúng khung."""
import csv, io, os, re, subprocess, tempfile
from statistics import median
import pymupdf as fitz
from PIL import Image, ImageOps, ImageStat
import highlight, layout

OCR_LANG = {"en": "eng", "vi": "vie", "fr": "fra", "de": "deu", "it": "ita", "es": "spa", "ja": "jpn", "zh": "chi_sim", "ko": "kor", "ru": "rus"}
IMG_DPI = 150
ABS_MIN = 3.0
BULLET = re.compile(r"^\s*([•▪◦‣●○■–—*-]|\d{1,3}[.)]|[a-z][.)])\s+")
MATH_FONT = re.compile(r"CMMI|CMSY|CMEX|Math|Symbol", re.I)

def image_to_pdf(src, dst):
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    buf = io.BytesIO(); im.save(buf, "PNG")
    doc = fitz.open(); page = doc.new_page(width=im.width * 72 / IMG_DPI, height=im.height * 72 / IMG_DPI)
    page.insert_image(page.rect, stream=buf.getvalue()); doc.save(dst); doc.close()

def _union(rects):
    return [min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)]

def _join(lines):
    """Nối các dòng của một đoạn, gỡ gạch nối cuối dòng."""
    out = ""
    for t in lines:
        t = t.strip()
        if not out: out = t
        elif out.endswith("-") and len(out) > 2 and out[-2].isalpha() and t[:1].islower(): out = out[:-1] + t
        elif layout._CJK.match(out[-1]) and layout._CJK.match(t[:1] or " "): out += t
        else: out += " " + t
    return out

def _lines_of(block):
    lines = []
    for l in block["lines"]:
        spans = [s for s in l["spans"] if s["text"].strip()]
        if not spans: continue
        main = max(spans, key=lambda s: len(s["text"]))
        lines.append({"text": "".join(s["text"] for s in l["spans"]), "bbox": list(l["bbox"]), "size": main["size"], "font": main["font"],
                      "flags": main["flags"], "color": main["color"], "dir": l["dir"]})
    # các mảnh nằm cùng một đường ngang (MuPDF tách) → gộp thành một dòng
    merged = []
    for l in lines:
        p = merged[-1] if merged else None
        if p and p["dir"] == l["dir"] and abs(p["bbox"][1] - l["bbox"][1]) < l["size"] * 0.4 and -2 <= l["bbox"][0] - p["bbox"][2] < l["size"] * 2:
            p["text"] += " " + l["text"]; p["bbox"] = _union([p["bbox"], l["bbox"]])
        else: merged.append(l)
    return merged

def _paragraphs(lines):
    """Một block của MuPDF có thể chứa nhiều đoạn → tách theo khoảng cách dòng, thụt đầu dòng, đổi cỡ chữ, gạch đầu dòng."""
    groups, cur = [], []
    for l in lines:
        if cur:
            p = cur[-1]
            gap = l["bbox"][1] - p["bbox"][3]
            left = min(x["bbox"][0] for x in cur)
            indent = l["bbox"][0] - left > l["size"] * 0.9 and p["text"].rstrip().endswith((".", "!", "?", "”", ":"))
            if gap > l["size"] * 0.7 or indent or abs(l["size"] - p["size"]) > 1.2 or BULLET.match(l["text"]) or l["dir"] != p["dir"]:
                groups.append(cur); cur = []
        cur.append(l)
    if cur: groups.append(cur)
    return groups

def _segment(group, page_w):
    bbox = _union([l["bbox"] for l in group]); m = group[0]
    size = round(median(l["size"] for l in group), 2)
    text = _join([l["text"] for l in group])
    centers = [(l["bbox"][0] + l["bbox"][2]) / 2 for l in group]
    if len(group) > 1:
        same_left = max(l["bbox"][0] for l in group[1:]) - min(l["bbox"][0] for l in group[1:]) < 3
        align = "center" if max(centers) - min(centers) < 4 and not same_left else "left"
    else: align = "center" if abs(centers[0] - page_w / 2) < 4 and bbox[2] - bbox[0] < page_w * 0.7 else "left"
    lh = None
    if len(group) > 1: lh = median(group[i + 1]["bbox"][1] - group[i]["bbox"][1] for i in range(len(group) - 1)) / size
    dx, dy = m["dir"]
    rot = 0 if dx > 0.9 else 90 if dy < -0.9 else 270 if dy > 0.9 else 180
    f = m["font"].lower()
    return {"text": text, "bbox": bbox, "lines": [l["bbox"] for l in group], "size": size, "color": m["color"], "font": m["font"],
            "bold": bool(m["flags"] & 16) or "bold" in f, "italic": bool(m["flags"] & 2) or "italic" in f or "oblique" in f,
            "serif": bool(m["flags"] & 4) and "sans" not in f, "align": align, "rotate": rot, "lh": lh, "kind": "text"}

def _wanted(seg):
    t = seg["text"]
    letters = sum(c.isalpha() for c in t)
    if letters < 2 and not layout._CJK.search(t): return False        # số trang, ký hiệu
    if MATH_FONT.search(seg.get("font", "")) and letters / max(1, len(t)) < 0.6: return False   # công thức: giữ nguyên
    return True

def is_scanned(page):
    return len(page.get_text().strip()) < 20 and bool(page.get_images() or page.get_drawings())

def _ocr(page, lang):
    pix = page.get_pixmap(dpi=200)
    im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "p.png"); im.save(p)
        r = subprocess.run(["tesseract", p, "stdout", "-l", OCR_LANG.get(lang, lang if "+" in lang else "eng"), "--psm", "3", "tsv"], capture_output=True, text=True, timeout=300)
    if r.returncode: raise ValueError("OCR lỗi: " + r.stderr.strip()[:200])
    words = {}
    for w in csv.DictReader(io.StringIO(r.stdout), delimiter="\t", quoting=csv.QUOTE_NONE):
        if w["level"] != "5" or not w["text"].strip() or float(w["conf"]) < 35: continue
        words.setdefault((w["block_num"], w["par_num"]), {}).setdefault(w["line_num"], []).append(w)
    k = 72 / 200; segs = []
    for par in words.values():
        lines = []
        for ws in par.values():
            boxes = [[int(w["left"]), int(w["top"]), int(w["left"]) + int(w["width"]), int(w["top"]) + int(w["height"])] for w in ws]
            sep = "" if lang in ("ja", "zh") else " "
            lines.append((sep.join(w["text"] for w in ws), _union(boxes)))
        px = _union([b for _, b in lines])
        h = median(b[3] - b[1] for _, b in lines)
        # màu nền = màu chiếm đa số trong khung; màu chữ = đen/trắng tuỳ độ sáng nền
        crop = im.crop(px); cols = crop.quantize(8).convert("RGB").getcolors(crop.width * crop.height) or [(1, (255, 255, 255))]
        bg = max(cols)[1]; lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
        bbox = [v * k for v in px]
        segs.append({"text": _join([t for t, _ in lines]), "bbox": bbox, "lines": [[v * k for v in b] for _, b in lines],
                     "size": round(max(5, h * k * 1.05), 2), "color": 0 if lum > 128 else 0xFFFFFF, "bg": [c / 255 for c in bg], "font": "",
                     "bold": False, "italic": False, "serif": False, "align": "left", "rotate": 0, "lh": None, "kind": "ocr"})
    return segs

def _rules(page):
    """Đường kẻ ngang / dọc của trang (nét thẳng, cạnh hình chữ nhật) — dùng để tìm ô bảng."""
    hs, vs = [], []
    def add(a, b):
        if abs(a.y - b.y) < 1 and abs(a.x - b.x) > 8: hs.append((a.y, min(a.x, b.x), max(a.x, b.x)))
        elif abs(a.x - b.x) < 1 and abs(a.y - b.y) > 8: vs.append((a.x, min(a.y, b.y), max(a.y, b.y)))
    for d in page.get_drawings():
        for it in d["items"]:
            if it[0] == "l": add(it[1], it[2])
            elif it[0] == "re":
                r = it[1]
                if r.width > page.rect.width * 0.95 and r.height > page.rect.height * 0.95: continue
                for a, b in ((r.tl, r.tr), (r.bl, r.br), (r.tl, r.bl), (r.tr, r.br)): add(a, b)
    return hs, vs

def _cell_at(c, hs, vs):
    """Ô bảng chứa điểm c: phải có đường kẻ bao đủ bốn phía."""
    left = max((x for x, a, b in vs if x < c.x and a - 2 <= c.y <= b + 2), default=None)
    right = min((x for x, a, b in vs if x > c.x and a - 2 <= c.y <= b + 2), default=None)
    top = max((y for y, a, b in hs if y < c.y and a - 2 <= c.x <= b + 2), default=None)
    low = min((y for y, a, b in hs if y > c.y and a - 2 <= c.x <= b + 2), default=None)
    return None if None in (left, right, top, low) else (left, top, right, low)

def extract(path, lang):
    doc = fitz.open(path)
    if doc.needs_pass: raise ValueError("PDF có mật khẩu — hãy mở khoá trước.")
    segs, pages = [], []
    for n, page in enumerate(doc):
        w = page.rect.width
        if is_scanned(page): found, mode = _ocr(page, lang), "ocr"
        else:
            mode, found = "text", []
            hs, vs = _rules(page); cells = []
            raw = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_MEDIABOX_CLIP)
            in_cell = {}
            for b in raw["blocks"]:
                if b["type"] != 0: continue
                rest = []
                for line in b["lines"]:
                    # dòng trong bảng: chia span theo ô
                    spans_by = {}
                    for s in line["spans"]:
                        c = fitz.Point((s["bbox"][0] + s["bbox"][2]) / 2, (s["bbox"][1] + s["bbox"][3]) / 2)
                        r = _cell_at(c, hs, vs) if hs and vs else None
                        if r is None: hit = None
                        else:
                            r = fitz.Rect(r)
                            if r not in cells: cells.append(r)
                            hit = cells.index(r)
                        spans_by.setdefault(hit, []).append(s)
                    for hit, sp in spans_by.items():
                        piece = {**line, "spans": sp, "bbox": _union([s["bbox"] for s in sp])}
                        (rest if hit is None else in_cell.setdefault(hit, [])).append(piece)
                for g in _paragraphs(_lines_of({"lines": rest})): found.append(_segment(g, w))
            for i, lines in in_cell.items():
                ls = _lines_of({"lines": lines})
                if not ls: continue
                s = _segment(ls, w); r = cells[i]
                s.update(kind="cell", cell=[r.x0 + 2, r.y0 + 1, r.x1 - 2, r.y1 - 1], align="left")
                found.append(s)
        found = [s for s in found if _wanted(s)]
        for s in layout.reading_order(found, w):
            s.update(id=len(segs), unit=n); segs.append(s)
        pages.append({"w": w, "h": page.rect.height, "mode": mode, "label": f"Trang {n + 1}"})
    doc.close()
    return segs, pages

def _overlap_x(a, b): return min(a[2], b[2]) - max(a[0], b[0]) > 1
def _rgb(c): return ((c >> 16 & 255) / 255, (c >> 8 & 255) / 255, (c & 255) / 255)

def plan_page(page, segs, st):
    """Tính khung + cỡ chữ cho từng khối của một trang (chưa vẽ)."""
    pw, ph = page.rect.width, page.rect.height
    images = [] if any(s["kind"] == "ocr" for s in segs) else [list(i["bbox"]) for i in page.get_image_info()]
    images = [r for r in images if (r[2] - r[0]) * (r[3] - r[1]) < pw * ph * 0.8]           # ảnh nền cả trang không tính là vật cản
    ids = {s["id"] for s in segs}
    others = []   # chữ không dịch (số trang, công thức…) cũng là vật cản
    for b in page.get_text("blocks"):
        r = list(b[:4])
        if not any(_overlap_x(r, s["bbox"]) and min(r[3], s["bbox"][3]) - max(r[1], s["bbox"][1]) > 1 for s in segs): others.append(r)
    fixed = images + others
    bottom = max([s["bbox"][3] for s in segs] + [ph - 36])
    floor, out = [], []       # floor: khung đã đặt (để đẩy các khối sau xuống khi nới khung)
    scale, mn, lh_set, mode = st["font_scale"], st["min_font"], st["line_height"], st["overflow"]
    for s in segs:
        x0, y0, x1, y1 = s.get("cell") or s["bbox"]
        if s.get("cell"): x0, y0 = s["bbox"][0], max(y0, s["bbox"][1] - 1)
        text = s.get("tr") or ""
        fnt = layout.font_for(text, s["serif"], s["bold"], s["italic"])
        target = s.get("size_override") or s["size"] * scale
        lh = min(lh_set, max(1.12, s["lh"])) if s.get("lh") else lh_set
        if s["rotate"] in (90, 270):
            fit = layout.fit_text_to_box(text, fnt, y1 - y0, max(x1 - x0, target * 1.2), target, ABS_MIN, lh)
            out.append({"seg": s, "box": [x0, y0, x1, y1], "font": fnt, "lh": lh, "fit": fit, "flag": "", "rest": []}); continue
        obstacles = fixed + [o["bbox"] for o in segs if o["id"] != s["id"]]
        # nới ngang khi khối chỉ có 1 dòng (tiêu đề thường nở dài khi dịch sang tiếng Việt)
        if len(s["lines"]) == 1 and s["kind"] != "cell":
            right = max([o["bbox"][2] for o in segs] + [x1])
            limit = min([r[0] - 3 for r in obstacles if r[0] >= x1 - 1 and min(r[3], y1) - max(r[1], y0) > 1] + [right])
            if s["align"] == "center":
                grow = max(0, min(limit - x1, x0 - 30)); x0, x1 = x0 - grow, x1 + grow
            else: x1 = max(x1, limit)
        if mode == "expand":
            pushed = [f[3] + 2 for f in floor if _overlap_x(f, [x0, y0, x1, y1]) and f[3] > y0 - 1 and f[1] < y0]
            if pushed: d = max(pushed) - y0; y0, y1 = y0 + d, y1 + d
        w, h = x1 - x0, max(y1 - y0, s["size"] * layout.BOX_1LINE * min(scale, 1))
        fit = layout.fit_text_to_box(text, fnt, w, h, target, mn, lh)
        flag, rest = "", []
        if not fit["fits"] and lh > 1.12:
            tight = layout.fit_text_to_box(text, fnt, w, h, target, mn, 1.12)
            if tight["fits"]: fit, lh = tight, 1.12
        if not fit["fits"] and mode == "expand" and s["kind"] != "cell":
            # khoảng trống bên dưới: tới ảnh/chữ cố định, hoặc đáy trang trừ đi phần các khối phía dưới còn cần
            below = [r[1] - 2 for r in fixed if _overlap_x(r, [x0, y0, x1, y1]) and r[1] >= y1 - 1]
            later = [o for o in segs[segs.index(s) + 1:] if _overlap_x(o["bbox"], [x0, y0, x1, y1]) and o["bbox"][1] >= s["bbox"][3] - 1]
            need_below = sum(o["bbox"][3] - o["bbox"][1] + 2 for o in later)
            limit = min(below + [bottom - need_below])
            if limit > y0 + h:
                grown = layout.fit_text_to_box(text, fnt, w, limit - y0, target, mn, 1.12)
                fit, lh, flag = grown, 1.12, "expanded"; h = max(h, min(grown["height"], limit - y0))
        if not fit["fits"]:
            if mode == "next_page" and s["kind"] != "cell":
                lines = layout.wrap(text, fnt, mn, w)
                keep = max(1, int((h - mn * layout.BOX_1LINE) // (mn * lh)) + 1)
                if len(lines) > keep:
                    rest = lines[keep:]; lines = lines[:keep]; lines[-1] = lines[-1] + " …"; flag = "next_page"
                size = mn
                while lines and fnt.text_length(max(lines, key=len), size) > w and size > ABS_MIN: size -= 0.2
                fit = {"size": size, "lines": lines, "height": layout.text_height(len(lines), size, lh), "fits": True}
            else:   # shrink-to-fit: thu tiếp dưới min cho tới khi gọn
                fit = layout.fit_text_to_box(text, fnt, w, h, mn, ABS_MIN, 1.12); lh = 1.12; flag = "below_min"
        box = [x0, y0, x1, y0 + max(h, fit["height"]) if flag == "expanded" or mode == "expand" else y0 + h]
        floor.append([x0, y0, x1, y0 + fit["height"]])
        out.append({"seg": s, "box": box, "font": fnt, "lh": lh, "fit": fit, "flag": flag, "rest": rest})
    return out

def _mark(page, p):
    """Tô vàng phía sau chữ những đoạn được highlight."""
    s, fit, fnt = p["seg"], p["fit"], p["font"]
    if not s.get("hl") or s["rotate"]: return
    x0, y0, x1, _ = p["box"]; size = fit["size"]
    text = " ".join(highlight.plain(s["tr"]).split())
    found = highlight.spans(text, s["hl"]); cursor = 0
    for i, line in enumerate(fit["lines"]):
        at = text.find(line.rstrip(" …"), cursor)
        if not line or at < 0: continue
        cursor = at + len(line.rstrip(" …"))
        left = x0 + (x1 - x0 - fnt.text_length(line, size)) / 2 if s["align"] == "center" else x0
        top = y0 + i * size * p["lh"]
        for a, b in found:
            a, b = max(a - at, 0), min(b - at, len(line))
            if a >= b: continue
            r = fitz.Rect(left + fnt.text_length(line[:a], size), top, left + fnt.text_length(line[:b], size), top + size * layout.BOX_1LINE)
            page.draw_rect(r, color=None, fill=(1, 0.9, 0.25), fill_opacity=0.55)

def _draw(page, p):
    s, fit, fnt = p["seg"], p["fit"], p["font"]
    x0, y0, x1, y1 = p["box"]; size = fit["size"]
    tw = fitz.TextWriter(page.rect, color=_rgb(s["color"]))
    if s["rotate"] in (90, 270):
        piv = fitz.Point(x0, y1) if s["rotate"] == 90 else fitz.Point(x1, y0)
        for i, line in enumerate(fit["lines"]):
            tw.append((piv.x, piv.y + size * layout.ASC + i * size * p["lh"]), line, font=fnt, fontsize=size)
        tw.write_text(page, morph=(piv, fitz.Matrix(s["rotate"]))); return
    for i, line in enumerate(fit["lines"]):
        if not line: continue
        x = x0 + (x1 - x0 - fnt.text_length(line, size)) / 2 if s["align"] == "center" else x0
        tw.append((x, y0 + size * layout.ASC + i * size * p["lh"]), line, font=fnt, fontsize=size)
    tw.write_text(page)

def render_page(doc, index, segs, st):
    """Xoá chữ gốc (giữ ảnh, nét vẽ, liên kết) rồi vẽ bản dịch lên chính trang đó. Trả về (báo cáo, số trang nối)."""
    page = doc[index]
    segs = [s for s in segs if s.get("tr")]
    if not segs: return [], 0
    if page.rotation: page.remove_rotation()
    plan = plan_page(page, segs, st)
    links = page.get_links()
    native = [p for p in plan if p["seg"]["kind"] != "ocr"]
    for p in native:
        for r in p["seg"]["lines"]:
            d = (r[3] - r[1]) * 0.18     # co nhẹ theo chiều dọc để không xoá lẫn dòng kề
            page.add_redact_annot(fitz.Rect(r[0], r[1] + d, r[2], r[3] - d), fill=False)
    if native:
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        have = {tuple(l["from"]) for l in page.get_links()}
        for l in links:
            if tuple(l["from"]) not in have:
                try: page.insert_link(l)
                except Exception: pass
    for p in plan:
        if p["seg"]["kind"] == "ocr":
            for r in p["seg"]["lines"]:
                page.draw_rect(fitz.Rect(r) + (-1.5, -1.5, 1.5, 1.5), color=None, fill=p["seg"]["bg"])
            if p["fit"]["height"] > 0:
                page.draw_rect(fitz.Rect(p["box"][0], p["box"][1], p["box"][2], min(p["box"][3], p["box"][1] + p["fit"]["height"])), color=None, fill=p["seg"]["bg"])
    for p in plan: _mark(page, p)
    for p in plan: _draw(page, p)
    extra = _continuation(doc, index, [line for p in plan for line in ([""] + p["rest"] if p["rest"] else [])], st)
    report = [{"id": p["seg"]["id"], "box": [round(v, 1) for v in p["box"]], "size": round(p["fit"]["size"], 1), "flag": p["flag"]} for p in plan]
    return report, extra

def _continuation(doc, index, chunks, st):
    """Chế độ overflow-to-next-page: phần dư được đặt ở trang chèn ngay sau trang gốc."""
    if not chunks: return 0
    ref = doc[index].rect; size = max(st["min_font"], 10); fnt = layout.font(True)
    lines = layout.wrap(" ".join(c if c else "\n" for c in chunks).replace(" \n ", "\n").strip(), fnt, size, ref.width - 96)
    per = max(1, int((ref.height - 120) // (size * 1.3)))
    n = 0
    for k in range(0, len(lines), per):
        page = doc.new_page(pno=index + 1 + n, width=ref.width, height=ref.height); tw = fitz.TextWriter(page.rect)
        tw.append((48, 48), f"(tiếp trang {index + 1})", font=layout.font(True, False, True), fontsize=9)
        for i, line in enumerate(lines[k:k + per]):
            if line: tw.append((48, 76 + i * size * 1.3), line, font=fnt, fontsize=size)
        tw.write_text(page); n += 1
    return n

def preview(path, index, segs, st, translated=True, zoom=1.6):
    """PNG của một trang (gốc hoặc đã dịch) + vị trí các khối để giao diện phủ khung bấm chỉnh."""
    src = fitz.open(path); one = fitz.open(); one.insert_pdf(src, from_page=index, to_page=index); src.close()
    report, extra = render_page(one, 0, segs, st) if translated else ([], 0)
    pngs = [one[i].get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("png") for i in range(1 + extra)]
    one.close()
    return pngs, report

def build(path, segs, st, out):
    doc = fitz.open(path); by = {}
    for s in segs: by.setdefault(s["unit"], []).append(s)
    for n in range(doc.page_count - 1, -1, -1):        # từ cuối lên để trang chèn thêm không làm lệch số trang
        render_page(doc, n, by.get(n, []), st)
    if st["bilingual"]:
        orig = fitz.open(path); both = fitz.open(); j = 0
        for n in range(orig.page_count):
            r = orig[n].rect; extra = 0
            # số trang nối của trang n
            while j + extra + 1 < doc.page_count and doc[j + extra + 1].get_text().startswith(f"(tiếp trang {n + 1})"): extra += 1
            for e in range(1 + extra):
                pg = both.new_page(width=r.width * 2, height=r.height)
                if e == 0: pg.show_pdf_page(fitz.Rect(0, 0, r.width, r.height), orig, n)
                pg.show_pdf_page(fitz.Rect(r.width, 0, r.width * 2, r.height), doc, j + e)
                pg.draw_line((r.width, 0), (r.width, r.height), color=(0.7, 0.6, 0.2), width=0.6)
            j += 1 + extra
        both.set_toc(orig.get_toc()); both.subset_fonts(); both.save(out, garbage=4, deflate=True)
    else:
        doc.subset_fonts(); doc.save(out, garbage=4, deflate=True)
    doc.close()

def export_png(pdf_path, out):
    doc = fitz.open(pdf_path); doc[0].get_pixmap(dpi=IMG_DPI).save(out); doc.close()
