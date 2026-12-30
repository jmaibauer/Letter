FROM python:3.12-slim

# libreoffice-writer (not the full libreoffice suite) is enough for headless
# docx->pdf conversion -- see core/pdf_export.py's _convert_via_libreoffice,
# the Linux counterpart to the Word-COM path used on Windows.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libreoffice-writer \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# data/ holds all instance state (settings, example letters, Gmail token,
# uploaded templates/signatures/certs) that must survive restarts/redeploys
# -- mount a single persistent volume at /app/data on whatever host you
# deploy to.
EXPOSE 8501

CMD streamlit run app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true
