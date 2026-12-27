FROM python:3.12-slim
# calibre: xuất AZW3/MOBI · libreoffice-writer: đọc .doc · tesseract: OCR
RUN apt-get update && apt-get install -y --no-install-recommends calibre libreoffice-writer tesseract-ocr \
    tesseract-ocr-eng tesseract-ocr-vie tesseract-ocr-fra tesseract-ocr-deu tesseract-ocr-ita tesseract-ocr-spa \
    tesseract-ocr-jpn tesseract-ocr-chi-sim tesseract-ocr-kor tesseract-ocr-rus && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV DATA_DIR=/data
CMD ["sh", "-c", "uvicorn app:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]
