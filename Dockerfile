FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app.py .
RUN useradd -m -u 10001 exile && mkdir /data && chown exile:exile /data
USER exile
ENV DB_PATH=/data/sales.sqlite
EXPOSE 8000
CMD ["uvicorn","app:app","--host","0.0.0.0","--port","8000","--workers","1"]
