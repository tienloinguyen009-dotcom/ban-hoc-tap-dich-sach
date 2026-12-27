"""Gọi Gemini / OpenAI, xoay vòng nhiều API key (lấy từ app Ban Học Tập · Anki). Key chỉ nằm trong bộ nhớ."""
import hashlib, json, re, time
import requests

class _KeyFail(RuntimeError):
    """Key hiện tại không dùng tiếp được (hết hạn mức / sai / bị khoá) → thử key khác."""
    def __init__(s, msg, cooldown): super().__init__(msg); s.cooldown = cooldown

def _post(url, switch=False, **kw):
    """switch=True (còn key dự phòng hoặc đang xoay vòng): gặp 429 thì chuyển key ngay, không ngồi đợi."""
    err = None
    for i in range(3):
        try:
            r = requests.post(url, timeout=150, **kw)
            if r.status_code == 429 and switch:
                day = re.search(r"per_?day|insufficient_quota", r.text, re.I)     # hết hạn mức ngày → nghỉ lâu hơn giới hạn theo phút
                raise _KeyFail("429: hết hạn mức ngày" if day else "429: hết hạn mức", 3600 if day else 60)
            if switch and r.status_code in (500, 502, 503, 504): raise _KeyFail(f"HTTP {r.status_code}: máy chủ AI quá tải", 30)
            if r.status_code in (429, 500, 502, 503, 504): err = f"HTTP {r.status_code}"; time.sleep(4 * (i + 1)); continue
            if r.status_code >= 400:
                try: msg = r.json()["error"]["message"]
                except Exception: msg = r.text[:200]
                if r.status_code in (401, 403) or re.search(r"api[ _-]?key (not valid|expired)|API_KEY_INVALID", r.text, re.I):
                    raise _KeyFail(f"{r.status_code}: {msg}", 600)
                raise RuntimeError(f"{r.status_code}: {msg}")
            return r.json()
        except requests.RequestException as e:
            err = str(e)
            if switch: raise _KeyFail("lỗi mạng / quá thời gian chờ", 30)
            if i >= 1: break          # lỗi mạng/timeout: tối đa 2 lần (mỗi lần AI có thể đã tính phí)
            time.sleep(3)
    raise RuntimeError(err or "Lỗi mạng")

def split_keys(raw):
    """Ô API key nhận nhiều key: mỗi dòng một key (cũng chấp nhận dấu phẩy, chấm phẩy, khoảng trắng); bỏ key trùng."""
    return list(dict.fromkeys(k for k in re.split(r"[\s,;]+", str(raw or "")) if k))

_COOL = {}   # (mã băm key, model) → thời điểm được dùng lại; chỉ nằm trong bộ nhớ, không lưu key
def _cool_id(key, model): return (hashlib.sha256(key.encode()).hexdigest(), model)

_STAT = {}   # (mã băm key, model) → số lần được / lỗi và kết quả gần nhất (chỉ trong bộ nhớ)

def _kind(msg):
    if re.search(r"hạn mức ngày|per_?day|insufficient_quota", msg, re.I): return "day"
    if re.search(r"429|hết hạn mức", msg): return "minute"
    if re.search(r"^40[13]:|api[ _-]?key (not valid|expired)|API_KEY_INVALID", msg, re.I): return "invalid"
    if re.search(r"\b50[0234]\b|quá tải", msg): return "busy"
    if re.search(r"mạng|timed? ?out|connection", msg, re.I): return "net"
    return "error"

def _try(provider, model, key, prompt, switch):
    """Gọi AI bằng một key và ghi lại kết quả."""
    st = _STAT.setdefault(_cool_id(key, model), {"ok": 0, "fail": 0, "kind": "", "msg": "", "at": 0})
    try: out = _call_one(provider, model, key, prompt, switch)
    except Exception as e:
        msg = str(e).replace(key, "…")[:200]
        st.update(fail=st["fail"] + 1, kind=_kind(msg), msg=msg, at=time.time()); raise
    st.update(ok=st["ok"] + 1, kind="ok", msg="", at=time.time())
    return out

def key_status(model, key):
    """Tình trạng từng key, không gọi AI (không tốn hạn mức)."""
    now, out = time.time(), []
    for i, k in enumerate(split_keys(key), 1):
        cid = _cool_id(k, model); st = _STAT.get(cid, {})
        out.append({"i": i, "tail": k[-4:], "kind": st.get("kind", ""), "msg": st.get("msg", ""),
                    "ok": st.get("ok", 0), "fail": st.get("fail", 0),
                    "ago": int(now - st["at"]) if st.get("at") else None, "wait": max(0, int(_COOL.get(cid, 0) - now))})
    return out

def _gen_cfg(model):
    cfg = {"responseMimeType": "application/json"}
    # Gemini 2.5 Flash / Flash-Lite mặc định "suy nghĩ" và tính phí token suy nghĩ như token output; việc trích xuất thẻ không cần → tắt (budget 0).
    if re.search(r"gemini-2\.5-flash", str(model)): cfg["thinkingConfig"] = {"thinkingBudget": 0}
    # Gemini 3.x (vd. gemini-3.5-flash-lite) dùng thinkingLevel thay cho thinkingBudget (gửi cả hai → lỗi 400); riêng Flash-Lite mặc định đã là "minimal" nên không cần cấu hình thêm.
    return cfg

def call_ai(provider, model, key, prompt):
    """key có thể chứa nhiều API key: dùng lần lượt, key nào hết hạn mức hoặc bị từ chối thì chuyển sang key kế tiếp."""
    keys = split_keys(key)
    if not keys: raise RuntimeError("Thiếu API key")
    if len(keys) == 1: return _try(provider, model, keys[0], prompt, False)
    fails = {}
    for rnd in range(2):
        for i, k in enumerate(keys, 1):
            if _COOL.get(_cool_id(k, model), 0) > time.time(): continue      # đang nghỉ → bỏ qua
            try: return _try(provider, model, k, prompt, True)
            except _KeyFail as e:
                _COOL[_cool_id(k, model)] = time.time() + e.cooldown; fails[i] = str(e)
        # Mọi key đều bận: nếu có key chỉ vướng giới hạn theo phút thì đợi nó hồi rồi thử thêm một vòng
        wait = min(_COOL.get(_cool_id(k, model), 0) for k in keys) - time.time()
        if rnd or wait > 65: break
        time.sleep(max(0, wait) + 1)
    detail = "; ".join(f"key {i} → {m}" for i, m in sorted(fails.items())) or "429: tất cả key đang chờ hết hạn mức"
    # Chờ thêm cũng vô ích (mọi key hết hạn mức ngày hoặc bị từ chối) → báo rõ để trang web dừng hẳn thay vì tự thử lại
    head = "Tất cả API key đã hết hạn mức ngày hoặc bị từ chối" if wait > 65 else "Các API key đang bận"
    raise RuntimeError(f"{head} ({len(keys)} key): {detail}"[:500])

def test_keys(provider, model, key):
    """Thử riêng từng key → [(số thứ tự, 4 ký tự cuối, lỗi hoặc "")]."""
    out = []
    for i, k in enumerate(split_keys(key), 1):
        try: _try(provider, model, k, 'Return JSON {"ok":true}', True); err = ""; _COOL.pop(_cool_id(k, model), None)
        except Exception as e:
            err = str(e).replace(k, "…")[:160]
            if isinstance(e, _KeyFail): _COOL[_cool_id(k, model)] = time.time() + e.cooldown
        out.append((i, k[-4:], err))
    return out

def _call_one(provider, model, key, prompt, switch):
    if provider == "openai":
        d = _post("https://api.openai.com/v1/chat/completions", switch, headers={"Authorization": f"Bearer {key}"},
                  json={"model": model, "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}]})
        return d["choices"][0]["message"]["content"]
    d = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", switch,
              headers={"x-goog-api-key": key},
              json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": _gen_cfg(model)})
    return "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
