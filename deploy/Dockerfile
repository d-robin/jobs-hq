FROM python:3.12.8-slim
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir openpyxl==3.1.5
WORKDIR /srv
COPY . /srv
ENV HOST=0.0.0.0 PORT=8765 DATA_DIR=/srv/data
EXPOSE 8765
CMD ["python3", "app/server.py"]
