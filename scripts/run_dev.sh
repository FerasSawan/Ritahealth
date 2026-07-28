#!/bin/bash

echo "Setting up Food Buddy RITA..."

# Check if venv exists
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate venv
echo "Activating virtual environment..."
source venv/bin/activate

# Install requirements
echo "Installing requirements..."
pip install -r requirements.txt

# Run migrations
echo "Running database migrations..."
alembic upgrade head

# Start the server
echo ""
echo "Starting FastAPI server..."
echo "Server will be available at http://127.0.0.1:8001"
echo "Press Ctrl+C to stop the server"
echo ""
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001


