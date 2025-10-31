# backend/Dockerfile

# Step 1: Use official Python image
FROM python:3.11-slim

# Step 2: Set working directory inside container
WORKDIR /app

# Step 3: Copy project files
COPY . .

# Step 4: Install dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Step 5: Expose port (FastAPI: 8000, Flask: 5000)
EXPOSE 8000

# Step 6: Run your app
CMD ["python", "app/app.py"]
