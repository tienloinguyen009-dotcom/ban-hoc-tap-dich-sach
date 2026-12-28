"""Phong cách dịch Công giáo Việt Nam: quy tắc hành văn + bảng thuật ngữ gợi ý (Anh → Việt).
Sửa / bổ sung trực tiếp bảng TERMS bên dưới theo quy ước của Ban Học Tập. Mỗi dòng: tiếng Anh = tiếng Việt."""
import re

VERSION = 2      # tăng số này khi sửa quy tắc/bảng để không dùng lại bản dịch cũ trong cache

RULES = """STYLE: Vietnamese CATHOLIC usage (Giáo hội Công giáo tại Việt Nam), never Protestant wording.
- God = "Thiên Chúa" (not "Đức Chúa Trời"); Lord = "Chúa" / "Đức Chúa"; Jesus = "Đức Giê-su" / "Chúa Giê-su"; Christ = "Đức Ki-tô" (not "Christ"/"Đấng Christ"); Mary = "Đức Ma-ri-a" / "Đức Mẹ"; Holy Spirit = "Chúa Thánh Thần" (not "Đức Thánh Linh").
- PROPER NAMES, two groups:
  (1) People and places of the BIBLE only → Vietnamese transliteration in the hyphenated forms of the Nhóm Phiên Dịch Các Giờ Kinh Phụng Vụ: Mát-thêu, Mác-cô, Lu-ca, Gio-an, Phê-rô, Phao-lô, Mô-sê, Áp-ra-ham, Đa-vít, I-sai-a, Giê-rê-mi-a, Giu-se, Giê-ru-sa-lem, Ít-ra-en.
  (2) Every name NOT from the Bible (later saints, popes, theologians, authors, historical and modern people, places, institutions) → keep the ENGLISH form, not transliterated: Augustine, Thomas Aquinas, Francis of Assisi, John Paul II, Benedict XVI, Newman, Constantinople, Oxford. If the source is not in English, use the usual English form of the name.
  A later person who shares a biblical name is group 2 (John Henry Newman stays "John"). Titles are still translated: "Saint Augustine" = "thánh Augustine", "Pope John Paul II" = "Đức Giáo hoàng John Paul II".
- Bible references use Catholic Vietnamese abbreviations: St, Xh, Lv, Ds, Đnl, Tv, Cn, Gv, Kn, Hc, Is, Gr, Mt, Mc, Lc, Ga, Cv, Rm, 1 Cr, 2 Cr, Gl, Ep, Pl, Cl, Dt, Gc, 1 Pr, Kh. Chapter and verse with a comma: "Ga 3,16".
- Reverential register for God, Christ, Our Lady (Người, Ngài); popes: "Đức Giáo hoàng"; saints: "thánh".
- Keep Latin titles of Church documents (Lumen Gentium…) and give the Vietnamese title only where the source does.
- Apply Catholic terms only where the word really has its religious sense (e.g. "mass" in physics stays "khối lượng")."""

_TERMS = """
God = Thiên Chúa
Lord = Chúa
Jesus Christ = Đức Giê-su Ki-tô
Christ = Đức Ki-tô
Holy Spirit = Chúa Thánh Thần
Holy Trinity = Thiên Chúa Ba Ngôi
Trinity = Ba Ngôi
Blessed Virgin Mary = Đức Trinh Nữ Ma-ri-a
Our Lady = Đức Mẹ
Immaculate Conception = Đức Mẹ Vô Nhiễm Nguyên Tội
Assumption = Đức Mẹ Hồn Xác Lên Trời
Incarnation = mầu nhiệm Nhập Thể
redemption = ơn cứu chuộc
Redeemer = Đấng Cứu Chuộc
salvation = ơn cứu độ
Savior = Đấng Cứu Độ
resurrection = sự Phục Sinh
Ascension = Chúa Lên Trời
Pentecost = lễ Hiện Xuống
grace = ân sủng
original sin = tội nguyên tổ
mortal sin = tội trọng
venial sin = tội nhẹ
revelation = mặc khải
covenant = giao ước
Scripture = Kinh Thánh
Gospel = Tin Mừng
Old Testament = Cựu Ước
New Testament = Tân Ước
Apostle = Tông đồ
disciple = môn đệ
Church Fathers = các Giáo phụ
Magisterium = Huấn quyền
dogma = tín điều
Tradition = Thánh Truyền
catechism = giáo lý
encyclical = thông điệp
apostolic exhortation = tông huấn
apostolic constitution = tông hiến
ecumenical council = công đồng chung
Second Vatican Council = Công đồng Vatican II
Holy See = Tòa Thánh
pope = giáo hoàng
cardinal = hồng y
archbishop = tổng giám mục
bishop = giám mục
priest = linh mục
deacon = phó tế
laity = giáo dân
religious life = đời sống thánh hiến
diocese = giáo phận
parish = giáo xứ
sacrament = bí tích
Baptism = bí tích Rửa Tội
Confirmation = bí tích Thêm Sức
Eucharist = Thánh Thể
Reconciliation = bí tích Hòa Giải
Anointing of the Sick = bí tích Xức Dầu Bệnh Nhân
Holy Orders = bí tích Truyền Chức Thánh
Matrimony = bí tích Hôn Phối
Mass = Thánh lễ
liturgy = phụng vụ
Liturgy of the Hours = Các Giờ Kinh Phụng Vụ
transubstantiation = biến đổi bản thể
Advent = Mùa Vọng
Lent = Mùa Chay
Easter = lễ Phục Sinh
Christmas = lễ Giáng Sinh
purgatory = luyện ngục
communion of saints = các thánh thông công
martyr = vị tử đạo
evangelization = việc loan báo Tin Mừng
holiness = sự thánh thiện
conversion = sự hoán cải
contemplation = chiêm niệm
discernment = phân định
vocation = ơn gọi
charity = đức mến
faith, hope and charity = đức tin, đức cậy và đức mến
"""

TERMS = dict(l.split(" = ", 1) for l in _TERMS.strip().splitlines())
_PATTERNS = [(k, v, re.compile(r"(?<!\w)" + re.escape(k) + r"(?:s|es)?(?!\w)", re.I)) for k, v in TERMS.items()]

def matching(text):
    """Chỉ gửi cho AI những thuật ngữ thật sự xuất hiện trong đoạn (đỡ tốn token)."""
    return {k: v for k, v, p in _PATTERNS if p.search(text)}
