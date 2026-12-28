FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends \
    libgl1 \
    libegl1 \
    libglu1-mesa \
    libx11-6 \
    libxext6 \
    libxrender1 \
    libsm6 \
    libxfixes3 \
    libxi6 \
    libxrandr2 \
    libxcursor1 \
    libxinerama1 \
    libusb-1.0-0 \
    libidn2-0 \
    libcurl4 \
    libglib2.0-0 \
    libgomp1 \
    tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip setuptools wheel \
    && pip install --no-cache-dir -r requirements.txt \
    && python -c "import open3d, pycolmap, laspy, cv2, rasterio, geopandas, trimesh, fitz, psycopg, boto3, duckdb; c=duckdb.connect(); c.execute('INSTALL spatial'); c.execute('LOAD spatial'); c.execute('INSTALL httpfs'); c.execute('LOAD httpfs'); print('ALL_IMPORTS_OK'); print('DUCKDB_EXTENSIONS_OK')"
COPY app ./app
COPY pyproject.toml .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
