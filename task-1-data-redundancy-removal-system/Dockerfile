FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 5000
# DATABASE_URL can be passed at runtime to point at AWS RDS MySQL, e.g.
# docker run -e DATABASE_URL="mysql+pymysql://user:pass@host:3306/db" -p 5000:5000 <image>
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:app"]
