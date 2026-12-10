FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "mcp>=1.20,<2" "psycopg[binary]==3.2.3" requests uvicorn
COPY trabajador ./trabajador
COPY motor/fases.py ./motor/fases.py
COPY herramientas ./herramientas
RUN useradd -u 1000 -m hogariva
USER hogariva
EXPOSE 8300
CMD ["python", "-m", "herramientas.servidor"]
