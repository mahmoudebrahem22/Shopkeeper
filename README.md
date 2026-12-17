# Store Dashboard

Admin dashboard for a small online shop: sales KPIs, 14-day revenue chart, top products,
low-stock alerts, product/inventory management and order tracking.

**Stack:** Python, Flask, SQLite, Chart.js

## Run
```
pip install -r requirements.txt
python app.py
```
Open http://127.0.0.1:8080 (demo data is created on first run).

## Deploy
Render / Railway / PythonAnywhere: use `gunicorn app:app` and `init_db()` runs automatically on import.
