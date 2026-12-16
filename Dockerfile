FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY chatgpt_web2api.py ./
COPY web2api ./web2api
ENV GATEWAY_HOST=0.0.0.0 GATEWAY_CALLBACK_HOST=0.0.0.0 GATEWAY_PORT=6970 GATEWAY_DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 6970 1455
CMD ["python3", "chatgpt_web2api.py"]
