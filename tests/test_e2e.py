"""Chạy: python tests/test_e2e.py [thư_mục_kết_quả] — tạo file mẫu mỗi định dạng, dịch bằng chế độ chạy thử, xuất và kiểm tra."""
import io, os, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp()); OUT.mkdir(parents=True, exist_ok=True)
os.environ["DATA_DIR"] = tempfile.mkdtemp(); sys.path.insert(0, str(ROOT / "backend"))
import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from fastapi.testclient import TestClient
import app, layout

P = "The study of wisdom is the highest of all human pursuits, because it orders every other kind of knowledge toward its proper end and teaches the learner patience. "

def make_pdf(p):
    d = fitz.open(); pg = d.new_page(width=595, height=842)
    pg.insert_text((60, 70), "Chapter One: On Learning", fontsize=20, fontname="tibo")
    pg.insert_textbox((60, 90, 535, 190), P * 2, fontsize=11, fontname="tiro")
    pg.insert_textbox((60, 210, 285, 420), P * 2, fontsize=10, fontname="tiro")     # hai cột
    pg.insert_textbox((310, 210, 535, 420), P * 2, fontsize=10, fontname="tiro")
    for i in range(4): pg.draw_line((60, 450 + i * 30), (535, 450 + i * 30))
    for x in (60, 220, 535): pg.draw_line((x, 450), (x, 540))
    for r, (a, b) in enumerate([("Term", "Meaning"), ("Wisdom", "Knowing the highest causes"), ("Study", "Careful attention of the mind")]):
        pg.insert_text((66, 470 + r * 30), a, fontsize=10); pg.insert_text((226, 470 + r * 30), b, fontsize=10)
    pg.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(60, 560, 260, 575), "uri": "https://example.com"})
    pg.insert_text((60, 572), "Read more on the website", fontsize=11)
    pg.insert_text((295, 810), "1", fontsize=9); d.save(p)

def make_image(p):
    im = Image.new("RGB", (1200, 700), "white"); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(str(ROOT / "fonts/DejaVuSans.ttf"), 34)
    for i, t in enumerate(["Wisdom begins with attention.", "Read slowly and ask questions."]): d.text((80, 100 + i * 200), t, font=f, fill="black")
    im.save(p)

def make_docx(p):
    d = Document(); d.add_heading("On Learning", 1); q = d.add_paragraph("Wisdom is "); q.add_run("very").bold = True; q.add_run(" precious.")
    d.add_paragraph("Read slowly", style="List Bullet")
    t = d.add_table(rows=1, cols=2); t.cell(0, 0).text = "Term"; t.cell(0, 1).text = "Meaning"
    d.sections[0].header.paragraphs[0].text = "Study Group"; d.save(p)

def make_epub(p):
    x = lambda b: f'<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>t</title></head><body>{b}</body></html>'
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("mimetype", "application/epub+zip")
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles><rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        z.writestr("c.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="i"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="i">x</dc:identifier><dc:title>T</dc:title><dc:language>en</dc:language></metadata><manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/></spine></package>')
        z.writestr("a.xhtml", x('<h1>On Learning</h1><p>Wisdom is <em>very</em> precious.<a epub:type="noteref" href="#n1">1</a></p><blockquote><p>Ask and listen.</p></blockquote><ul><li>Read slowly<ul><li>Take notes</li></ul></li></ul><aside epub:type="footnote" id="n1"><p>A short footnote.</p></aside>'))

def main():
    src = Path(tempfile.mkdtemp())
    make_pdf(src / "a.pdf"); make_image(src / "b.png"); make_docx(src / "c.docx"); make_epub(src / "d.epub")
    scan = fitz.open(); pg = scan.new_page(width=576, height=336); pg.insert_image(pg.rect, filename=str(src / "b.png")); scan.save(src / "e.pdf")
    subprocess.run(["soffice", "--headless", "--convert-to", "doc", "--outdir", str(src), str(src / "c.docx")], capture_output=True) if shutil.which("soffice") else None
    c = TestClient(app.app)
    names = ["a.pdf", "b.png", "c.docx", "d.epub", "e.pdf"] + (["c.doc"] if (src / "c.doc").exists() else [])
    for name in names:
        r = c.post("/api/jobs", files={"file": (name, (src / name).read_bytes())}, data={"src": "en", "tgt": "vi", "glossary": "wisdom = khôn ngoan"})
        assert r.status_code == 200, (name, r.text); j = r.json(); jid = j["id"]
        c.post(f"/api/jobs/{jid}/start", data={"provider": "demo"})
        for _ in range(200):
            j = c.get(f"/api/jobs/{jid}").json()
            if j["status"] != "running": break
            time.sleep(0.05)
        assert j["status"] == "done", (name, j)
        r = c.post(f"/api/jobs/{jid}/highlight", data={"provider": "demo", "level": "mid"}); assert r.status_code == 200, r.text
        for _ in range(200):
            j = c.get(f"/api/jobs/{jid}").json()
            if j["status"] != "running": break
            time.sleep(0.05)
        assert j["status"] == "done" and j["hl_count"] > 0, (name, j["status"], j["error"], j["hl_count"])
        fmts = {"pdf": ["pdf", "docx", "md"], "image": ["png", "pdf", "docx"], "docx": ["docx"], "epub": ["epub", "docx"]}[j["type"]]
        for bi in (False, True):
            c.post(f"/api/jobs/{jid}/settings", json={"bilingual": bi})
            for f in fmts:
                d = c.get(f"/api/jobs/{jid}/download?fmt={f}"); assert d.status_code == 200, (name, f, d.text)
                (OUT / f"{name.replace('.', '_')}{'_bi' if bi else ''}.{f}").write_bytes(d.content)
                if f == "docx":
                    w = Document(io.BytesIO(d.content))
                    assert any(x.text for x in w.paragraphs) or w.tables, (name, "Word rỗng")
                    if not bi: assert b"w:highlight" in zipfile.ZipFile(io.BytesIO(d.content)).read("word/document.xml"), (name, "thiếu highlight")
                if f == "epub" and not bi: assert b"<mark>" in zipfile.ZipFile(io.BytesIO(d.content)).read("a.xhtml")
        if j["type"] in ("pdf", "image"):
            for mode in ("shrink", "expand", "next_page"):
                c.post(f"/api/jobs/{jid}/settings", json={"overflow": mode, "min_font": 9, "font_scale": 1.2})
                p = c.get(f"/api/jobs/{jid}/page/0"); assert p.status_code == 200, p.text
                (OUT / f"{name.replace('.', '_')}_{mode}.png").write_bytes(p.content)
        print("OK", name, j["type"], j["total"], "đoạn")
    f = layout.font(True)
    r = layout.fit_text_to_box("Sự khôn ngoan bắt đầu từ lòng chú tâm lắng nghe " * 5, f, 200, 100, 12, 6)
    assert r["fits"] and 6 <= r["size"] <= 12 and layout.text_height(len(r["lines"]), r["size"], 1.2) <= 100.6
    assert not layout.fit_text_to_box("dài " * 500, f, 50, 20, 12, 6)["fits"]
    print("Tất cả đạt. Kết quả:", OUT)

if __name__ == "__main__": main()
