# Shared Data Contracts

Canonical JSON Schemas exported from `backend/app/schemas/` are stored here so frontend, geospatial scripts, and future integrations share exact contract definitions.

To regenerate:
```powershell
cd backend
.\.venv\Scripts\python.exe ..\scripts\export_schemas.py
```
