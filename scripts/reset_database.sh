#!/bin/bash
echo "Resetting PostgreSQL database..."
echo ""

# Activate venv if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Run the reset script
python3 scripts/reset_database.py

