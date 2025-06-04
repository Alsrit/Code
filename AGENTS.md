# Repository Instructions

## Code checks
Run these commands before every commit touching Python files:

```
python -m py_compile doc_flow_skeleton/app.py doc_flow_skeleton/docflow/*.py
pip install -q -r doc_flow_skeleton/requirements.txt
python doc_flow_skeleton/app.py & sleep 2 && pkill -f doc_flow_skeleton/app.py
```

## Notes
- Python code lives in `doc_flow_skeleton`.
- Keep comments and messages in Russian.
- The Flask app must run without errors.
