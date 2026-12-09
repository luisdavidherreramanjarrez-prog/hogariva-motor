FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.115.* "uvicorn[standard]==0.32.*" requests==2.32.*
COPY ventas /app/ventas
RUN useradd -u 1000 -m ventas && mkdir -p /datos && chown ventas /datos
USER ventas
EXPOSE 8100
CMD ["uvicorn", "ventas.app:app", "--host", "0.0.0.0", "--port", "8100", "--proxy-headers"]
