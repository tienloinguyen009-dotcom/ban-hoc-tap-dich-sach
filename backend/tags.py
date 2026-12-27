"""Giữ định dạng trong dòng bằng thẻ giữ chỗ: <g1>…</g1> (in đậm, liên kết…) và <x1/> (ảnh, chú thích, xuống dòng…)."""
import re
TOKEN = re.compile(r"<(/?)([gx])(\d+)\s*(/?)>")

def parse(s):
    """'a <g1>b</g1> <x2/>' → cây [str | ('g', n, [con]) | ('x', n)]; None nếu thẻ lồng sai."""
    root, stack, pos = [], [], 0
    cur = root
    for m in TOKEN.finditer(s):
        if m.start() > pos: cur.append(s[pos:m.start()])
        pos = m.end(); close, kind, n, selfc = m.group(1), m.group(2), int(m.group(3)), m.group(4)
        if kind == "x":
            if not close: cur.append(("x", n))
        elif close:
            if not stack or stack[-1][0] != n: return None
            cur = stack.pop()[1]
        elif not selfc:
            node = ("g", n, []); cur.append(node); stack.append((n, cur)); cur = node[2]
    if pos < len(s): cur.append(s[pos:])
    return None if stack else root

def ids(s): return sorted((m.group(2), int(m.group(3))) for m in TOKEN.finditer(s) if not m.group(1))
def plain(s): return TOKEN.sub("", s)

def safe_tree(tr, source):
    """Cây của bản dịch nếu đủ đúng bộ thẻ như bản gốc; nếu AI làm hỏng thẻ → chữ thuần + giữ nguyên mọi <x/>."""
    tree = parse(tr)
    if tree is not None and ids(tr) == ids(source): return tree
    return [plain(tr)] + [("x", n) for k, n in ids(source) if k == "x"]
