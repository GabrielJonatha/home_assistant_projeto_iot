FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agent_service.py cli_whatsapp_simulator.py ./
RUN mkdir -p /app/data
CMD ["python", "-u", "agent_service.py"]
