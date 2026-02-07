#!/bin/bash
# ═══════════════════════════════════════════════════
#  CarpoolAI - Startup Script (using venv)
# ═══════════════════════════════════════════════════

echo ""
echo "  ⚡ CarpoolAI - Smart Ride Matching"
echo "  ═══════════════════════════════════"
echo ""

# Find python
if command -v python3 &>/dev/null; then
    PY=python3
elif command -v python &>/dev/null; then
    PY=python
else
    echo "  ❌ Python not found! Install Python 3.8+ from https://python.org"
    exit 1
fi

echo "  Using: $PY ($($PY --version 2>&1))"

# Step 1: Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo ""
    echo "  [1/3] Creating virtual environment..."
    $PY -m venv venv
    if [ $? -ne 0 ]; then
        echo "  ❌ Failed to create venv. On Ubuntu/Debian run:"
        echo "     sudo apt install python3-venv"
        exit 1
    fi
    echo "  ✓ Virtual environment created"
else
    echo "  ✓ Virtual environment found"
fi

# Step 2: Activate venv and install dependencies
echo ""
echo "  [2/3] Installing dependencies..."
if [[ "$OSTYPE" == "msys" || "$OSTYPE" == "win32" || "$OSTYPE" == "cygwin" ]]; then
    source venv/Scripts/activate
else
    source venv/bin/activate
fi
pip install -r requirements.txt --quiet 2>/dev/null || pip install -r requirements.txt
echo "  ✓ Dependencies installed"

# Step 3: Start server
echo ""
echo "  [3/3] Starting server..."
echo ""
echo "  ┌─────────────────────────────────────────────┐"
echo "  │  Open in browser: http://localhost:5000      │"
echo "  │                                              │"
echo "  │  Demo accounts:  alice / bob / charlie       │"
echo "  │                  diana / eve                  │"
echo "  │  Password:       pass                        │"
echo "  │                                              │"
echo "  │  Press Ctrl+C to stop the server             │"
echo "  └─────────────────────────────────────────────┘"
echo ""

python app.py
