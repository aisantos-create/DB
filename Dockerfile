FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libportaudio2 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py ./
COPY technique ./technique
COPY web ./web
COPY models ./models
COPY scripts/download_model.py ./scripts/download_model.py
RUN python scripts/download_model.py
ENV HOST=0.0.0.0 PORT=8000 INCLUDE_REFERENCE_MEDIA=0 SECURE_COOKIES=1 MPLCONFIGDIR=/tmp/matplotlib FORWARDED_ALLOW_IPS=*
RUN useradd --create-home stroke && mkdir -p /app/data/uploads && chown -R stroke:stroke /app
USER stroke
EXPOSE 8000
CMD ["python", "server.py"]
