FROM python:3.12-slim

WORKDIR /workspace/rental-buddy
COPY . .

EXPOSE 8000
CMD ["python3", "-m", "rental_buddy.server", "--host", "0.0.0.0", "--port", "8000"]

