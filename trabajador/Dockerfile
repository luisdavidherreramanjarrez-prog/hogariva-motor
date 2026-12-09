FROM python:3.11-slim
RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt trabajador/requisitos.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requisitos.txt
COPY . .
RUN useradd -u 1000 -m hogariva && chown -R hogariva /app
USER hogariva
EXPOSE 8200
CMD ["python", "-m", "trabajador.cola"]
