FROM docker.io/library/python:3.12-slim
WORKDIR /opt/assistant
COPY requirements-web.txt ./requirements-web.txt
RUN python -m pip install --no-cache-dir -r requirements-web.txt
COPY app ./app
COPY assistant_identity.json ./assistant_identity.json
ENV ASSISTANT_DATA_DIR=/data ASSISTANT_BIND=0.0.0.0 ASSISTANT_PORT=49173 PYTHONDONTWRITEBYTECODE=1
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 49173
HEALTHCHECK --interval=30s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:49173/health',timeout=3)"
CMD ["python", "-m", "app.web"]
