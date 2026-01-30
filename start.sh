#!/bin/bash
set -e

echo "Starting FastAPI server with Gunicorn 🚀..."
gunicorn main:app --workers 1 --preload --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8080 --timeout 240 && streamlit run frontend/app.py

echo "FastAPI server started! 🚀"

