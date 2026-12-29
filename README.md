# Ban Học Tập · Dịch sách
«Chăm lo học hỏi là yêu mến Đức Khôn ngoan.» (Kn 6,17)

Dịch PDF (kể cả scan), EPUB, AZW3, MOBI, DOC, DOCX và ảnh JPG/PNG/WEBP; giữ bố cục; tự co chữ cho vừa khung.

## Chạy
```bash
pip install -r requirements.txt
uvicorn app:app --app-dir backend --port 8000      # mở http://localhost:8000
```
Cần thêm (tuỳ định dạng): **Tesseract** + gói ngôn ngữ (ảnh, PDF scan) · **LibreOffice** (.doc).

**Calibre không bắt buộc** (bản Docker không cài): file AZW3/MOBI vẫn đọc được bằng thư viện `mobi`, kết quả xuất ra EPUB. Nếu máy có sẵn Calibre thì web tự hiện thêm nút AZW3/MOBI.
Docker có sẵn Tesseract và LibreOffice: `docker build -t bht-dich . && docker run -p 8000:8000 -v bht-data:/data bht-dich`

Chọn nhà cung cấp **Chạy thử** để kiểm tra bố cục mà không cần API key (không dịch thật).

## Phong cách Công giáo Việt Nam
Mặc định bật khi dịch sang tiếng Việt: xưng hô theo cách dùng Công giáo (Thiên Chúa, Đức Ki-tô, Chúa Thánh Thần); tên riêng **trong Kinh Thánh** phiên âm (Mát-thêu, Phao-lô…), tên riêng **ngoài Kinh Thánh** giữ tiếng Anh (Augustine, John Paul II…), ký hiệu sách Kinh Thánh (Mt, Lc, Ga…) và bảng thuật ngữ trong `backend/catholic.py`.
Glossary bạn nhập trên web được ưu tiên hơn bảng có sẵn. Câu trích Kinh Thánh do AI dịch, **không phải** bản dịch phụng vụ chính thức: hãy đối chiếu trước khi xuất bản.

## 🖍 AI highlight ý chính
Dịch xong, chọn **Mức highlight** (Ít / Vừa / Nhiều) rồi bấm **Highlight ý chính**. AI chỉ chọn câu có sẵn trong bản dịch, không sửa chữ. Highlight có trên trang xem trước và trong file PDF, ảnh, Word, DOCX, EPUB, Markdown; bỏ chọn **Hiện highlight** để tắt. **Chế độ tập trung** (DOCX, EPUB) làm mờ phần còn lại. Bước này gọi AI thêm nên tốn thêm hạn mức.

## Xuất Word
Mọi loại tài liệu đều có nút **⬇ Word**. DOCX gốc giữ nguyên định dạng. PDF, ảnh, EPUB được dựng thành Word dạng chữ chảy (tiêu đề, bảng, ảnh, ngắt trang), dễ sửa nhưng không giống hệt bố cục gốc.

## Glossary lớn
Mỗi dòng một cặp: `grace = ân sủng`, hoặc hai cột CSV/TSV (Excel: lưu **CSV UTF-8**). Tải được nhiều file, tổng tối đa **8 MB** (khoảng 200.000 dòng); danh sách được nhớ trong trình duyệt. Khớp nguyên từ, chấp nhận số nhiều -s/-es. Đổi glossary không ảnh hưởng tài liệu đã tải: hãy tải lại tài liệu.

## 📚 Tạo glossary từ tài liệu
1. Tải sách lên → **📚 Tạo glossary** (nên làm trước khi dịch).
2. Sửa danh sách: mỗi dòng `thuật ngữ = bản dịch`.
3. **Dùng cho tài liệu này**, **Tải CSV/TXT** để lưu, hoặc **Thêm vào danh sách dùng chung** cho sách sau.

Bước này gọi AI nên tốn hạn mức. Hãy duyệt lại trước khi dùng: AI có thể đề xuất sai.

## 🔀 Lọc glossary từ bản song ngữ
Bấm **Tải file song ngữ** (DOCX, PDF, EPUB, TXT…): bản gốc và bản dịch xen kẽ đoạn, bảng hai cột hoặc hai cột trang. AI ghi lại cách dịch giả đã dịch tên riêng và thuật ngữ; chỉ nhận cặp mà cả hai vế có thật trong sách. Cặp dịch thoáng được ghi `# ?` và **không được dùng** cho tới khi bạn bỏ dấu đó.

## Đưa lên GitHub + Render
1. Tạo repo mới trên GitHub, tải **toàn bộ nội dung bên trong** thư mục này lên (để `Dockerfile` và `render.yaml` nằm ở gốc repo).
2. Trên Render: **New → Blueprint** → chọn repo → **Apply**. (Hoặc New → Web Service → chọn repo, Language = Docker.)
3. Mở địa chỉ `…onrender.com`, dán các Gemini API key (mỗi dòng một key) vào bước 2. Không cần đặt key trên Render.

Key hết hạn mức thì tự chuyển key kế tiếp; khi mọi key tạm bận thì đợi rồi chạy tiếp. Lưu ý: hạn mức Gemini tính theo **project**, nên nhiều key cùng một project không tăng thêm hạn mức.

Gói miễn phí của Render: web ngủ khi không có ai truy cập (hãy giữ tab mở lúc đang dịch), ổ đĩa bị xoá khi khởi động lại (tải bản dịch về ngay), RAM 512 MB (sách scan lớn có thể quá tải).

## 1. Sơ đồ luồng xử lý
```mermaid
flowchart TD
  U[Kéo-thả file] --> D{Định dạng}
  D -->|PDF| T{Trang có lớp chữ?}
  D -->|JPG PNG WEBP| I[Ảnh → PDF 1 trang] --> O
  T -->|Có| P[PyMuPDF: khối, toạ độ, font, ô bảng]
  T -->|Không| O[Tesseract: khối chữ + toạ độ]
  D -->|DOCX / DOC qua LibreOffice| W[Đoạn + thẻ định dạng]
  D -->|EPUB / MOBI, AZW3 → EPUB| E[Khối XHTML + mục lục]
  P & O & W & E --> S[Danh sách đoạn thống nhất]
  S --> C{Cache theo hash?}
  C -->|Chưa có| A[Dịch theo lô: ngữ cảnh + glossary + bộ nhớ thuật ngữ]
  C -->|Có| R
  A --> R[Bản dịch lưu trong job.json]
  R --> F[PDF/ảnh: fit_text_to_box, xử lý tràn, vẽ lại]
  R --> G[DOCX / EPUB: ghép lại đúng thẻ]
  F & G --> V[Xem trước, sửa tay] --> X[Tải xuống]
```

## 2. Kiến trúc
| Tầng | Việc | Lý do tách |
|---|---|---|
| `frontend/` (HTML + JS thuần) | Kéo-thả, tiến độ, xem song song / chồng lớp, chỉnh cỡ chữ | Không cần bước build; API key chỉ nằm trong tab |
| `backend/` (FastAPI) | Đọc file, OCR, dịch, dàn trang, xuất | Thư viện xử lý tài liệu là Python; việc nặng chạy ở luồng nền |

Khác đề xuất gốc: dùng JS thuần thay React/PDF.js. Trang xem trước do máy chủ dựng bằng **đúng mã xuất file**, nên thấy sao tải về vậy; giao diện chỉ phủ khung bấm lên trên. Muốn chuyển sang React, giữ nguyên API.

| Định dạng | Thư viện | File |
|---|---|---|
| PDF | PyMuPDF | `pdf.py`, `layout.py` |
| Ảnh, PDF scan | Tesseract, Pillow | `pdf.py` |
| DOCX / DOC | python-docx + lxml / LibreOffice | `docx_fmt.py` |
| EPUB | zipfile + lxml | `epub.py` |
| MOBI, AZW3 | `mobi`, Calibre `ebook-convert` | `epub.py` |

**API:** `POST /api/jobs` · `POST /api/jobs/{id}/start|pause|settings` · `GET /api/jobs/{id}[/segments|/page/{n}|/download]` · `PATCH /api/jobs/{id}/segments/{sid}`

## 3. Auto-fit font
`layout.fit_text_to_box(text, font, width, height, max_size, min_size, line_height)`: ngắt dòng theo độ rộng thật của font, tìm nhị phân cỡ lớn nhất vừa khung. Nếu ở cỡ tối thiểu vẫn tràn:
- **shrink-to-fit**: thu tiếp (sàn 3 pt), viền đỏ để bạn kiểm tra.
- **expand-box-reflow**: nới xuống khoảng trống, đẩy khối dưới trong cùng cột.
- **overflow-to-next-page**: phần dư sang trang chèn ngay sau.

## 4. Trường hợp khó khi dịch PDF sang tiếng Việt
| Vấn đề | Cách xử lý hiện tại | Còn hạn chế |
|---|---|---|
| Dấu thanh bị rời / mất | Chuẩn hoá NFC, nhúng font DejaVu đủ dấu | Font gốc không được giữ, chỉ giữ serif/đậm/nghiêng |
| Dấu chồng (Ễ, Ộ) đè dòng trên | Chiều cao dòng đầu 1.17×, line-height ≥ 1.12 | Khung quá thấp thì chữ nhỏ đi |
| Chữ nở 15–30% | Nới ngang tiêu đề một dòng, rồi co chữ | Sách dàn chữ dày có thể khó đọc: thử expand hoặc next page |
| Bảng | Tìm ô theo đường kẻ, mỗi ô một khung cố định | Bảng không kẻ viền có thể bị gộp cột |
| Hai cột | Đọc hết cột trái rồi cột phải; đoạn rộng cả trang ngắt dải | Từ 3 cột trở lên có thể sai thứ tự |
| Đoạn vắt qua trang / cột | Đưa đoạn trước, sau vào ngữ cảnh | Mỗi nửa vẫn dịch riêng |
| Gạch nối cuối dòng | Tự ghép lại | Từ ghép có gạch thật ở cuối dòng bị mất gạch |
| Công thức, số trang | Giữ nguyên | Công thức lẫn trong câu có thể vỡ |
| In đậm/nghiêng giữa câu | DOCX, EPUB giữ; PDF lấy kiểu chiếm đa số của khối | |
| Chữ trên nền màu / ảnh (scan) | Phủ màu nền lấy mẫu rồi viết đè | Nền hoạ tiết sẽ thấy vệt phủ; OCR không nhận đậm/nghiêng |

## Lưu ý khi đưa lên mạng
- Chưa có đăng nhập: ai biết địa chỉ đều tải file lên được. Dùng riêng hoặc đặt sau lớp xác thực.
- Ổ đĩa tạm (ví dụ gói miễn phí của Render) sẽ mất tiến độ khi khởi động lại; gắn ổ đĩa vào `DATA_DIR`.
- PyMuPDF theo giấy phép **AGPL**: chạy dịch vụ công khai thì phải công bố mã nguồn (hoặc mua giấy phép).
- Font DejaVu: xem `fonts/LICENSE-DejaVu.txt`.
- Không xử lý sách có khoá DRM. Chỉ dịch sách bạn có quyền dịch.

## Kiểm thử
`python tests/test_e2e.py` (cần Tesseract; LibreOffice để thử .doc)
