$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
uv run --no-sync streamlit run src\study_bot\ui\app.py --server.address localhost --server.port 8501 --server.headless true --browser.gatherUsageStats false
