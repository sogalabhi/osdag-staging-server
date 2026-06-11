# Backend Setup

This backend is a FastAPI app defined in `main.py`.

## 1. Create a virtual environment

From the repository root:

```bash
python3 -m venv .venv
```

## 2. Activate the virtual environment

```bash
source venv/bin/activate
```

## 3. Install dependencies

```bash
pip install -r requirements.txt
```

## 4. Start Uvicorn

Run the app from the repository root:

```bash
uvicorn backend.main:app --reload --port 8001
```

If you want to bind to all interfaces:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

## Notes

- The app reads environment variables with `python-dotenv`.
- Deployment endpoints in `main.py` expect `TARGET_REPO_PATH` to be set in your environment or `.env` file.
