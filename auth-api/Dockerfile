FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

# 소스만 복사하며 테스트/가상환경/실제 .env는 이미지에 넣지 않는다.
COPY main.py .

# 접속 변수 7개는 실행 시 주입한다. HTTPS에서는 SESSION_COOKIE_SECURE=true를
# 추가한다. 로컬 HTTP 기본값은 false이다. 프록시는 신뢰할 주소만
# FORWARDED_ALLOW_IPS로 지정하여 요청의 출처/스킴을 올바르게 해석하게 한다.
EXPOSE 80

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "80", "--no-access-log"]
