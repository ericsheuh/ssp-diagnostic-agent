#!/usr/bin/env bash
# Preview the whole app on this computer: local MCP server + Streamlit app, no Render involved.
# Run from the project folder:  ./run_local.sh      (Control+C stops both)
cd "$(dirname "$0")"
source .venv/bin/activate || { echo "Could not find .venv. Run this from the project folder."; exit 1; }

# stop anything left over from an earlier run
for port in 8766 8501; do
  lsof -ti tcp:$port | xargs kill 2>/dev/null
done
sleep 1

export MCP_URL=http://127.0.0.1:8766
export MCP_SERVER_TOKEN=dev-token   # throwaway token for this computer only
export MOCK_SOURCE=local

echo "Starting the local server..."
uvicorn server.http_app:app --port 8766 --log-level warning --reload --reload-dir server &
SERVER_PID=$!
trap 'kill $SERVER_PID 2>/dev/null; lsof -ti tcp:8766 | xargs kill 2>/dev/null' EXIT
sleep 3

echo "Starting the app at http://localhost:8501 ..."
streamlit run app/streamlit_app.py --server.port 8501
