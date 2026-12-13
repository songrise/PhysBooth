FROM python:3.9-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 YOLO_OFFLINE=true OMP_NUM_THREADS=3
WORKDIR /opt/physbooth
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY services/lifting/requirements.txt services/lifting/
RUN python -m pip install --no-cache-dir -r services/lifting/requirements.txt
COPY third_party/SMPLest-X third_party/SMPLest-X
COPY services/__init__.py services/
COPY services/lifting services/lifting
EXPOSE 6007
ENTRYPOINT ["python", "-m", "services.lifting.server", "--host", "0.0.0.0"]
