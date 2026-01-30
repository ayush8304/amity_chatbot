# ============================================
# Use Python 3.12 slim image (Debian 12)
# ============================================
FROM python:3.12-slim

WORKDIR /app

# ============================================
# Install system dependencies and ODBC Driver
# ============================================
RUN apt-get update && \
    apt-get install -y curl gnupg2 apt-transport-https ca-certificates dnsutils && \
    mkdir -p /etc/apt/keyrings && \
    curl https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /etc/apt/keyrings/microsoft.gpg && \
    echo "deb [signed-by=/etc/apt/keyrings/microsoft.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/mssql-release.list && \
    apt-get update && \
    ACCEPT_EULA=Y apt-get install -y msodbcsql18 unixodbc-dev && \
    apt-get install -y git git-lfs supervisor && \
    apt-get clean && rm -rf /var/lib/apt/lists/*


# ============================================
# Install Python dependencies
# ============================================
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ============================================
# Copy project files
# ============================================
COPY . .

# ============================================
# Configure Supervisor
# ============================================
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf
RUN chmod +x /app/start.sh

# ============================================
# Expose ports (FastAPI + Streamlit)
# ============================================
EXPOSE 8080 8501

# ============================================
# Start supervisor (runs both apps)
# ============================================
CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
