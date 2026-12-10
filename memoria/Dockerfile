FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir "transformers>=4.45,<6" pillow "psycopg[binary]==3.2.3" requests fastapi uvicorn
COPY trabajador ./trabajador
COPY memoria ./memoria
RUN useradd -u 1000 -m hogariva && mkdir -p /cache && chown hogariva /cache
ENV HF_HOME=/cache
USER hogariva
EXPOSE 8400
CMD ["python", "-m", "memoria.servidor"]
