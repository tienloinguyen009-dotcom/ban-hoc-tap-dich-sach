"""Thuật toán vừa khung: ngắt dòng theo độ rộng thật của font + tìm nhị phân cỡ chữ. Không phụ thuộc định dạng file."""
import re, unicodedata
from functools import lru_cache
from pathlib import Path
import pymupdf as fitz

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
ASC, BOX_1LINE = 0.93, 1.17          # DejaVu: vị trí đường chân chữ / chiều cao một dòng (đủ chỗ cho dấu tiếng Việt chồng: Ễ, Ộ)
_CJK = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]")

@lru_cache(None)
def font(serif=True, bold=False, italic=False, cjk=False):
    if cjk: return fitz.Font("cjk")
    fam = "DejaVuSerif" if serif else "DejaVuSans"
    sl = "Italic" if serif else "Oblique"
    suf = "-Bold" + sl if bold and italic else "-Bold" if bold else "-" + sl if italic else ""
    return fitz.Font(fontfile=str(FONT_DIR / f"{fam}{suf}.ttf"))

def font_for(text, serif, bold, italic):
    return font(serif, bold, italic, bool(_CJK.search(text)))

def wrap(text, fnt, size, width):
    """Ngắt dòng tham lam theo độ rộng. Chữ Nhật/Trung ngắt theo ký tự; từ dài hơn khung bị cắt."""
    lines = []
    for para in unicodedata.normalize("NFC", text).split("\n"):   # NFC: dấu thanh dựng sẵn, không bị tách rời
        cur = ""
        for tok in re.findall(rf"{_CJK.pattern}|[^\s\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uff00-\uffef\u3000-\u303f]+|\s+", para):
            if tok.isspace():
                if cur: cur += " "
                continue
            if fnt.text_length((cur + tok).rstrip(), size) <= width: cur += tok; continue
            if cur.strip(): lines.append(cur.rstrip())
            cur = ""
            while len(tok) > 1 and fnt.text_length(tok, size) > width:
                k = len(tok) - 1
                while k > 1 and fnt.text_length(tok[:k], size) > width: k -= 1
                lines.append(tok[:k]); tok = tok[k:]
            cur = tok
        lines.append(cur.rstrip())
    while lines and not lines[-1]: lines.pop()
    return lines or [""]

def text_height(n, size, line_height):
    return size * BOX_1LINE + (n - 1) * size * line_height

def fit_text_to_box(text, fnt, width, height, max_size, min_size=6.0, line_height=1.2, precision=0.1):
    """Cỡ chữ LỚN NHẤT trong [min_size, max_size] để text (đã ngắt dòng) nằm gọn trong width × height.
    Trả về {"size", "lines", "height", "fits"}; fits=False nghĩa là ở min_size vẫn tràn."""
    def attempt(s):
        lines = wrap(text, fnt, s, width)
        h = text_height(len(lines), s, line_height)
        ok = h <= height + 0.6 and all(fnt.text_length(l, s) <= width + 0.6 for l in lines)
        return {"size": round(s, 2), "lines": lines, "height": h, "fits": ok}
    min_size = min(min_size, max_size)
    top = attempt(max_size)
    if top["fits"]: return top
    low = attempt(min_size)
    if not low["fits"]: return low
    lo, hi, best = min_size, max_size, low
    while hi - lo > precision:
        mid = (lo + hi) / 2
        r = attempt(mid)
        if r["fits"]: lo, best = mid, r
        else: hi = mid
    return best

def reading_order(blocks, page_width):
    """Thứ tự đọc cho trang 1 hoặc 2 cột: khối rộng cả trang chia trang thành dải; trong mỗi dải đọc cột trái rồi cột phải."""
    mid = page_width / 2
    wide = lambda b: b["bbox"][0] < mid - 20 and b["bbox"][2] > mid + 20
    out, band = [], []
    def flush():
        out.extend(sorted(band, key=lambda b: ((b["bbox"][0] + b["bbox"][2]) / 2 > mid, b["bbox"][1], b["bbox"][0]))); band.clear()
    for b in sorted(blocks, key=lambda b: (b["bbox"][1], b["bbox"][0])):
        if wide(b): flush(); out.append(b)
        else: band.append(b)
    flush()
    return out
