FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Generate demo static features + heatmap at build time so the container
# is immediately queryable. Remove from Dockerfile once you run these as
# scheduled jobs against real data / a real pincodes.csv.
RUN python scripts/generate_static_features.py

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
