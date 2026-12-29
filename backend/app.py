"""API của Ban Học Tập · Dịch sách."""
import json, os, re, shutil, threading, time, uuid
from pathlib import Path
from urllib.parse import quote
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
import ai, docx_fmt, epub, glossary, highlight, pdf, tags, translator, word

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data")); (DATA / "jobs").mkdir(parents=True, exist_ok=True)
MAX_MB = int(os.environ.get("MAX_MB", "200"))
MAX_GLOSSARY_MB = 8
IMG = {".jpg", ".jpeg", ".png", ".webp"}
EXTS = IMG | {".pdf", ".epub", ".mobi", ".azw3", ".azw", ".doc", ".docx"}
CACHE = translator.Cache(DATA / "cache.sqlite")
JOBS, RUN = {}, {}          # job đang mở · luồng dịch đang chạy
LOCK = threading.RLock()
DEFAULTS = {"font_scale": 1.0, "min_font": 6.0, "line_height": 1.2, "overflow": "shrink", "bilingual": False, "highlight": True}
app = FastAPI(title="Ban Học Tập · Dịch sách")

def jdir(jid): return DATA / "jobs" / jid

def save(job):
    with LOCK:
        tmp = jdir(job["id"]) / "job.tmp"
        tmp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf8"); tmp.replace(jdir(job["id"]) / "job.json")

def get(jid):
    if not re.fullmatch(r"[0-9a-f]{32}", jid): raise HTTPException(404, "Không có tài liệu")
    with LOCK:
        if jid not in JOBS:
            f = jdir(jid) / "job.json"
            if not f.exists(): raise HTTPException(404, "Không có tài liệu (máy chủ đã xoá?)")
            job = json.loads(f.read_text(encoding="utf8"))
            if job["status"] == "running": job["status"] = "paused"      # máy chủ khởi động lại giữa chừng
            JOBS[jid] = job
        return JOBS[jid]

def summary(job):
    units = [{**u, "total": 0, "done": 0} for u in job["units"]]
    for s in job["segments"]:
        u = units[s["unit"]]; u["total"] += 1; u["done"] += bool(s.get("tr"))
    keys = ("id", "name", "ext", "type", "status", "error", "src", "tgt", "settings", "provider")
    return {"style": job.get("style", "general"), "mode": job.get("mode", "translate"), **{k: job[k] for k in keys}, "units": units, "total": len(job["segments"]), "done": sum(bool(s.get("tr")) for s in job["segments"]),
            "kindle": bool(shutil.which("ebook-convert")), "task": job.get("task", "translate"),
            "hl_total": sum(highlight.wanted(s) for s in job["segments"]), "hl_done": sum(highlight.wanted(s) and "hl" in s for s in job["segments"]),
            "hl_count": sum(len(s.get("hl") or []) for s in job["segments"]),
            "term_done": job.get("term_done", 0), "term_total": job.get("term_total", 0), "term_count": len(job.get("terms", {}))}

@app.get("/healthz")
def health(): return {"ok": True}

@app.post("/api/jobs")
def create(file: UploadFile = File(...), src: str = Form("en"), tgt: str = Form("vi"), glossary: str = Form(""), domain: str = Form(""), style: str = Form("catholic"), glossary_file: UploadFile = File(None), mode: str = Form("translate")):
    name = Path(file.filename or "sach").name
    ext = Path(name).suffix.lower()
    bitext = mode == "bitext"
    if ext not in EXTS and not (bitext and ext in (".txt", ".csv", ".tsv", ".md")): raise HTTPException(400, f"Chưa hỗ trợ định dạng {ext or '(không rõ)'}")
    if src not in translator.LANGS or tgt not in translator.LANGS: raise HTTPException(400, "Ngôn ngữ không hỗ trợ")
    if glossary_file:          # danh sách lớn gửi dạng file (ô chữ thường bị giới hạn 1 MB)
        raw = glossary_file.file.read((MAX_GLOSSARY_MB << 20) + 1)
        if len(raw) > MAX_GLOSSARY_MB << 20: raise HTTPException(400, f"Glossary quá lớn (tối đa {MAX_GLOSSARY_MB} MB).")
        try: glossary = raw.decode("utf-8-sig") + "\n" + glossary
        except UnicodeDecodeError: raise HTTPException(400, "Glossary phải là chữ UTF-8 (Excel: Lưu thành “CSV UTF-8”).")
    jid = uuid.uuid4().hex; d = jdir(jid); d.mkdir()
    try:
        raw, size = d / ("source" + ext), 0
        with raw.open("wb") as f:
            while chunk := file.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_MB << 20: raise ValueError(f"File quá lớn (tối đa {MAX_MB} MB).")
                f.write(chunk)
        if ext in (".txt", ".csv", ".tsv", ".md"): kind, work = "text", raw
        elif ext == ".pdf": kind, work = "pdf", raw
        elif ext in IMG: kind, work = "image", d / "work.pdf"; pdf.image_to_pdf(raw, work)
        elif ext == ".docx": kind, work = "docx", raw
        elif ext == ".doc": kind, work = "docx", docx_fmt.doc_to_docx(raw, d)
        elif ext == ".epub": kind, work = "epub", raw
        else: kind, work = "epub", d / "work.epub"; epub.kindle_to_epub(raw, work, Path(name).stem)
        if kind == "text":
            try: lines = raw.read_text(encoding="utf-8-sig").splitlines()
            except UnicodeDecodeError: raise ValueError("File chữ phải là UTF-8.")
            segs = [{"id": i, "unit": 0, "text": l.strip(), "kind": "text"} for i, l in enumerate(l for l in lines if l.strip())]; units = [{"label": "Nội dung"}]
        elif kind in ("pdf", "image"):          # bản song ngữ: OCR trang scan bằng cả hai ngôn ngữ
            segs, units = pdf.extract(work, f"{pdf.OCR_LANG.get(src, 'eng')}+{pdf.OCR_LANG.get(tgt, 'vie')}" if bitext else src)
        elif kind == "docx": segs, units = docx_fmt.extract(work)
        else: segs, units = epub.extract(work)
        if not segs: raise ValueError("Không tìm thấy chữ để dịch.")
    except ValueError as e:
        shutil.rmtree(d, ignore_errors=True); raise HTTPException(400, str(e))
    except Exception as e:
        shutil.rmtree(d, ignore_errors=True); raise HTTPException(400, f"Không đọc được file: {str(e)[:200]}")
    job = {"id": jid, "name": name, "ext": ext, "type": kind, "work": work.name, "src": src, "tgt": tgt, "domain": domain.strip()[:300], "style": "catholic" if style == "catholic" else "general", "mode": "bitext" if bitext else "translate",
           "glossary": translator.parse_glossary(glossary), "memory": {}, "segments": segs, "units": units, "status": "ready", "error": "",
           "settings": dict(DEFAULTS), "provider": "", "model": ""}
    with LOCK: JOBS[jid] = job
    save(job)
    return summary(job)

@app.get("/api/jobs/{jid}")
def status(jid: str): return summary(get(jid))

@app.post("/api/jobs/{jid}/start")
def start(jid: str, provider: str = Form(...), model: str = Form(""), api_key: str = Form("")):
    job = get(jid)
    if provider not in ("gemini", "openai", "demo"): raise HTTPException(400, "Nhà cung cấp không hợp lệ")
    if job.get("mode") == "bitext": raise HTTPException(400, "Đây là file song ngữ dùng để lọc glossary, không dịch.")
    if provider != "demo" and not api_key.strip(): raise HTTPException(400, "Thiếu API key")
    if not re.fullmatch(r"[\w.\-]{0,80}", model): raise HTTPException(400, "Model ID không hợp lệ")
    with LOCK:
        if jid in RUN and RUN[jid][0].is_alive(): return summary(job)
        if job["provider"] == "demo" and provider != "demo":
            for s in job["segments"]: s.pop("tr", None); s.pop("hl", None)       # bỏ kết quả chạy thử trước khi dịch thật
        job.update(provider=provider, model=model, status="running", error="", missing=0, task="translate")
        stop = threading.Event()
        def work():
            try: translator.run(job, api_key, CACHE, lambda: save(job), stop)
            except Exception as e:
                msg = str(e)
                for k in ai.split_keys(api_key): msg = msg.replace(k, "…")
                job.update(status="error", error=msg[:400])
            save(job)
        t = threading.Thread(target=work, daemon=True); RUN[jid] = (t, stop); t.start()
    return summary(job)

@app.post("/api/jobs/{jid}/highlight")
def start_highlight(jid: str, provider: str = Form(...), model: str = Form(""), api_key: str = Form(""), level: str = Form("mid")):
    job = get(jid)
    if provider not in ("gemini", "openai", "demo"): raise HTTPException(400, "Nhà cung cấp không hợp lệ")
    if provider != "demo" and not api_key.strip(): raise HTTPException(400, "Thiếu API key")
    if not re.fullmatch(r"[\w.\-]{0,80}", model) or level not in highlight.LEVELS: raise HTTPException(400, "Tham số không hợp lệ")
    if not any(highlight.wanted(s) for s in job["segments"]): raise HTTPException(400, "Hãy dịch trước rồi mới highlight.")
    with LOCK:
        if jid in RUN and RUN[jid][0].is_alive(): raise HTTPException(409, "Tài liệu đang chạy, hãy đợi hoặc tạm dừng.")
        if job.get("hl_level") != level or all("hl" in s for s in job["segments"] if highlight.wanted(s)):
            for s in job["segments"]: s.pop("hl", None)          # đổi mức, hoặc bấm lại khi đã xong → làm mới
        job.update(status="running", error="", task="highlight", hl_level=level)
        job["settings"]["highlight"] = True
        stop = threading.Event()
        def work():
            try: highlight.run(job, api_key, level, lambda: save(job), stop, provider, model)
            except Exception as e:
                msg = str(e)
                for k in ai.split_keys(api_key): msg = msg.replace(k, "…")
                job.update(status="error", error=msg[:400])
            save(job)
        t = threading.Thread(target=work, daemon=True); RUN[jid] = (t, stop); t.start()
    return summary(job)

@app.post("/api/jobs/{jid}/terms/scan")
def scan_terms(jid: str, provider: str = Form(...), model: str = Form(""), api_key: str = Form("")):
    job = get(jid)
    if provider not in ("gemini", "openai", "demo"): raise HTTPException(400, "Nhà cung cấp không hợp lệ")
    if provider != "demo" and not api_key.strip(): raise HTTPException(400, "Thiếu API key")
    if not re.fullmatch(r"[\w.\-]{0,80}", model): raise HTTPException(400, "Model ID không hợp lệ")
    with LOCK:
        if jid in RUN and RUN[jid][0].is_alive(): raise HTTPException(409, "Tài liệu đang chạy, hãy đợi hoặc tạm dừng.")
        job.update(status="running", error="", task="glossary")
        stop = threading.Event()
        def work():
            scan = glossary.run_bitext if job.get("mode") == "bitext" else glossary.run
            try: scan(job, api_key, lambda: save(job), stop, provider, model)
            except Exception as e:
                msg = str(e)
                for k in ai.split_keys(api_key): msg = msg.replace(k, "…")
                job.update(status="error", error=msg[:400])
            save(job)
        t = threading.Thread(target=work, daemon=True); RUN[jid] = (t, stop); t.start()
    return summary(job)

@app.get("/api/jobs/{jid}/terms")
def terms(jid: str): return glossary.listing(get(jid))

@app.post("/api/jobs/{jid}/glossary")
def use_glossary(jid: str, body: dict = Body(...)):
    """Đưa danh sách đã duyệt vào tài liệu; tuỳ chọn xoá bản dịch của những đoạn có thuật ngữ thay đổi để dịch lại."""
    job = get(jid)
    if jid in RUN and RUN[jid][0].is_alive(): raise HTTPException(409, "Hãy tạm dừng và đợi lượt hiện tại xong.")
    new = translator.parse_glossary(str(body.get("text", ""))[:MAX_GLOSSARY_MB << 20])
    if not new: raise HTTPException(400, "Danh sách trống (mỗi dòng: thuật ngữ = bản dịch).")
    changed = {k: v for k, v in new.items() if job["glossary"].get(k) != v}
    job["glossary"] = {**job["glossary"], **new}
    redo = 0
    if body.get("retranslate") and changed:
        for s in job["segments"]:
            if s.get("tr") and translator.used_terms(changed, s["text"]):
                s.pop("tr"); s.pop("hl", None); redo += 1
        if redo: job.update(status="paused", error="")
    save(job)
    return {**summary(job), "added": len(changed), "redo": redo}

@app.post("/api/jobs/{jid}/style")
def set_style(jid: str, style: str = Form(...)):
    """Đổi phong cách cho tài liệu đã tải: xoá bản dịch máy để dịch lại theo phong cách mới."""
    job = get(jid)
    if jid in RUN and RUN[jid][0].is_alive(): raise HTTPException(409, "Hãy tạm dừng và đợi lượt hiện tại xong.")
    style = "catholic" if style == "catholic" else "general"
    if job.get("style", "general") != style:
        job.update(style=style, status="ready", error="", memory={})
        for s in job["segments"]: s.pop("tr", None); s.pop("hl", None)
        save(job)
    return summary(job)

@app.post("/api/jobs/{jid}/pause")
def pause(jid: str):
    job = get(jid)
    if jid in RUN: RUN[jid][1].set()
    return summary(job)

@app.delete("/api/jobs/{jid}")
def delete(jid: str):
    get(jid)
    if jid in RUN and RUN[jid][0].is_alive(): raise HTTPException(409, "Hãy tạm dừng và đợi lượt hiện tại xong.")
    JOBS.pop(jid, None); RUN.pop(jid, None); shutil.rmtree(jdir(jid), ignore_errors=True)
    return {"ok": True}

@app.post("/api/key-status")
def key_status(model: str = Form(""), api_key: str = Form("")):
    """Tình trạng từng key, không gọi AI nên không tốn hạn mức."""
    return {"keys": ai.key_status(model, api_key)}

@app.post("/api/test-ai")
def test_ai(provider: str = Form(...), model: str = Form(...), api_key: str = Form(...)):
    res = ai.test_keys(provider, model, api_key)
    if not res: raise HTTPException(400, "Thiếu API key")
    msg = " · ".join(f"Key {i} (…{t}): {'OK' if not e else e}" for i, t, e in res)
    if all(e for _, _, e in res): raise HTTPException(400, msg)
    return {"message": msg}

@app.post("/api/jobs/{jid}/settings")
def settings(jid: str, body: dict = Body(...)):
    """Đổi cỡ chữ / chế độ tràn: chỉ dàn trang lại, không gọi AI."""
    job = get(jid); st = job["settings"]
    try:
        for k, lo, hi in (("font_scale", .5, 2), ("min_font", 3, 20), ("line_height", 1.05, 1.8)):
            if k in body: st[k] = max(lo, min(hi, float(body[k])))
    except (TypeError, ValueError): raise HTTPException(400, "Giá trị không hợp lệ")
    if body.get("overflow") in ("shrink", "expand", "next_page"): st["overflow"] = body["overflow"]
    for k in ("bilingual", "highlight"):
        if k in body: st[k] = bool(body[k])
    save(job); return st

@app.get("/api/jobs/{jid}/segments")
def segments(jid: str, unit: int = 0):
    return [{"id": s["id"], "text": s["text"], "tr": s.get("tr", ""), "kind": s["kind"], "size": s.get("size"), "size_override": s.get("size_override"), "hl": s.get("hl") or []}
            for s in get(jid)["segments"] if s["unit"] == unit]

@app.patch("/api/jobs/{jid}/segments/{sid}")
def edit(jid: str, sid: int, body: dict = Body(...)):
    job = get(jid)
    if not 0 <= sid < len(job["segments"]): raise HTTPException(404, "Không có đoạn này")
    s = job["segments"][sid]
    if "tr" in body:
        if str(body["tr"])[:20000] != s.get("tr", ""): s.pop("hl", None)
        s["tr"] = str(body["tr"])[:20000]
        if s["tr"]: CACHE.put(translator.cache_key(job, s["text"]), s["tr"])
    if "size" in body:
        try: v = float(body["size"] or 0)
        except (TypeError, ValueError): raise HTTPException(400, "Cỡ chữ không hợp lệ")
        if v: s["size_override"] = max(3, min(96, v))
        else: s.pop("size_override", None)
    save(job); return {"ok": True}

@app.get("/api/jobs/{jid}/page/{n}")
def page(jid: str, n: int, translated: bool = True, part: int = 0):
    job = get(jid)
    if job["type"] not in ("pdf", "image") or not 0 <= n < len(job["units"]): raise HTTPException(404, "Không có trang")
    segs = [s for s in job["segments"] if s["unit"] == n]
    if not job["settings"].get("highlight", True): segs = [{k: v for k, v in s.items() if k != "hl"} for s in segs]
    pngs, report = pdf.preview(jdir(jid) / job["work"], n, segs, job["settings"], translated)
    info = {"parts": len(pngs), "boxes": report, "w": job["units"][n]["w"], "h": job["units"][n]["h"]}
    return Response(pngs[min(part, len(pngs) - 1)], media_type="image/png",
                    headers={"X-Layout": json.dumps(info, separators=(",", ":")), "Cache-Control": "no-store"})

@app.get("/api/jobs/{jid}/download")
def download(jid: str, fmt: str = ""):
    job = get(jid); d = jdir(jid); src = d / job["work"]; st = job["settings"]; segs = job["segments"]
    if not st.get("highlight", True): segs = [{k: v for k, v in s.items() if k != "hl"} for s in segs]
    if not any(s.get("tr") for s in segs): raise HTTPException(400, "Chưa có bản dịch.")
    native = {"pdf": "pdf", "image": "png", "docx": "docx", "epub": "epub"}[job["type"]]
    fmt = fmt or native
    allowed = {"pdf": ["pdf", "docx", "md"], "image": ["png", "pdf", "docx", "md"], "docx": ["docx", "md"], "epub": ["epub", "docx", "azw3", "mobi", "md"]}[job["type"]]
    if fmt not in allowed: raise HTTPException(400, "Định dạng xuất không hỗ trợ")
    out = d / f"out_{uuid.uuid4().hex[:8]}.{fmt}"
    try:
        if fmt == "md":
            lines, last = [f"# {job['name']}"], None
            for s in segs:
                if s["unit"] != last: last = s["unit"]; lines.append(f"\n## {job['units'][last]['label']}")
                if st["bilingual"]: lines.append("> " + tags.plain(s["text"]))
                text = highlight.plain(s.get("tr") or s["text"])
                for x, y in reversed(highlight.spans(text, s.get("hl"))): text = text[:x] + "<mark>" + text[x:y] + "</mark>" + text[y:]
                lines.append(text + "\n")
            out.write_text("\n".join(lines), encoding="utf8")
        elif fmt == "docx" and job["type"] in ("pdf", "image"): word.from_pages(src, segs, st["bilingual"], out)
        elif fmt == "docx" and job["type"] == "epub": word.from_epub(src, segs, st["bilingual"], out)
        elif job["type"] == "pdf": pdf.build(src, segs, st, out)
        elif job["type"] == "image":
            tmp = out.with_suffix(".work.pdf"); pdf.build(src, segs, st, tmp)
            if fmt == "png": pdf.export_png(tmp, out); tmp.unlink()
            else: tmp.replace(out)
        elif job["type"] == "docx": docx_fmt.build(src, segs, st["bilingual"], out)
        else:
            ep = out if fmt == "epub" else out.with_suffix(".epub")
            epub.build(src, segs, st["bilingual"], job["tgt"], ep)
            if fmt != "epub": out = Path(epub.to_kindle(ep, fmt))
    except ValueError as e: raise HTTPException(400, str(e))
    name = f"(BHT) {Path(job['name']).stem} [{job['tgt']}]{' song ngữ' if st['bilingual'] else ''}.{fmt}"
    return FileResponse(out, media_type="application/octet-stream", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}"})

app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="web")
