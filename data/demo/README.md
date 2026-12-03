# Synthetic bus-tracking demo dataset

Fictional development fixtures only. The sample coordinates represent illustrative map points in Kanpur, India, not live buses.

Contents: 2 routes, 6 stops, ordered route-stop mappings, 3 buses and 4 GPS observations.

Load after installing requirements and applying migrations:

```bash
flask --app app db upgrade
python scripts/seed_demo_data.py
```

Use `python scripts/seed_demo_data.py --replace-gps` to replace GPS history for demo buses. The loader creates no accounts or passwords and refuses to run when `APP_ENV=production`.
