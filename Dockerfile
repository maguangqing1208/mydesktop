FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --system --create-home md && mkdir /data && chown md /data
COPY app.py common.py storage.py knowledge.py auth.py interop.py mdctl.py ./
COPY static static
USER md
EXPOSE 8000
CMD ["python","app.py","--host","0.0.0.0","--db","/data/mydesktop.sqlite3","--secure-cookie"]
