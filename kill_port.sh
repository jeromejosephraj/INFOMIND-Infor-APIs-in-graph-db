#!/bin/bash
# Script to find and kill process on a port

PORT=${1:-5000}

echo "Finding process on port $PORT..."

# Find the process ID (PID) using the port
PID=$(lsof -ti:$PORT 2>/dev/null)

if [ -z "$PID" ]; then
    echo "No process found on port $PORT"
    exit 0
fi

echo "Found process ID: $PID"
echo "Process details:"
ps -p $PID

echo ""
read -p "Kill this process? (y/n) " -n 1 -r
echo ""

if [[ $REPLY =~ ^[Yy]$ ]]; then
    kill $PID
    echo "Process $PID killed"
    
    # Wait a moment and check if it's still running
    sleep 1
    if ps -p $PID > /dev/null 2>&1; then
        echo "Process still running, force killing..."
        kill -9 $PID
    fi
    echo "Port $PORT is now free"
else
    echo "Cancelled"
fi

