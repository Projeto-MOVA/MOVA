FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1&nbsp;  
PYTHONUNBUFFERED=1&nbsp;  
PIP\_NO\_CACHE\_DIR=1&nbsp;  
PIP\_DISABLE\_PIP\_VERSION\_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install \-y \--no-install-recommends&nbsp;  
build-essential&nbsp;  
libpq-dev&nbsp;  
&& rm \-rf /var/lib/apt/lists/\*

COPY requirements.txt . RUN python \-m venv /opt/venv &&&nbsp;  
/opt/venv/bin/pip install \--upgrade pip &&&nbsp;  
/opt/venv/bin/pip install \-r requirements.txt

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1&nbsp;  
PYTHONUNBUFFERED=1&nbsp;  
PATH="/opt/venv/bin:\$PATH"

WORKDIR /srv

RUN groupadd \--gid 10001 appgroup &&&nbsp;  
useradd \--uid 10001 \--gid appgroup \--shell /usr/sbin/nologin \--create-home appuser

COPY \--from=builder /opt/venv /opt/venv

# Ajustar o caminho de origem caso os módulos estejam em src/app ou na raiz

COPY \--chown=appuser:appgroup app/ /srv/app/

USER appuser

EXPOSE 8000

HEALTHCHECK \--interval=30s \--timeout=5s \--start-period=15s \--retries=3&nbsp;  
CMD python \-c "import urllib.request; urllib.request.urlopen('[http\://127.0.0.1:8000/health](http://127.0.0.1:8000/health)', timeout=3)" \|\| exit 1

CMD \["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "\*"\]