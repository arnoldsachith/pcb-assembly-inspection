# The judges' reproduction environment. Fonts are bundled in assets/fonts, so rendering never uses system fonts.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir "pillow==12.3.0" "numpy==2.3.5" "requests==2.32.5" "pytest==8.4.2"
COPY . .

# Default: the offline smoke run (no API key needed): generate, verify determinism, run the planted-fault self-test.
ENV VTF_OFFLINE=1
CMD ["sh", "-c", "python -m vtf generate --levels 1,2,3,4,5 --boards 2 --seed 1 --out /app/out/smoke && python -m vtf verify --out /app/out/smoke && python -m vtf selftest --n 12 --out /app/out/smoke"]
