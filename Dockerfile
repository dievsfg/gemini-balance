FROM python:3.12-slim AS base

WORKDIR /app
RUN pip install --no-cache-dir --upgrade "pip>=26.2" "setuptools>=84.1"
COPY requirements.lock VERSION /app/
RUN pip install --no-cache-dir -r requirements.lock
COPY ./app /app/app
RUN useradd --uid 10001 --no-create-home gb && mkdir /app/data && chown gb /app/data

FROM base AS test
COPY requirements-dev.txt /app/
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY ./tests /app/tests
COPY ./scripts /app/scripts
RUN chown -R gb /app
USER gb

FROM base AS run
ENV TZ=Asia/Dhaka PYTHONDONTWRITEBYTECODE=1
USER gb
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-access-log --proxy-headers --forwarded-allow-ips \"${TRUSTED_PROXIES:-127.0.0.1}\""]
