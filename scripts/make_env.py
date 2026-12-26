"""Создаёт local.env со случайными паролями стенда. Существующий файл не трогает и значений не печатает."""
import os
import pathlib
import secrets

path = pathlib.Path(__file__).resolve().parents[1] / "local.env"
names = ["POSTGRES_PASSWORD", "N8N_DB_PASSWORD", "AGENT_DB_PASSWORD", "CRM_DB_PASSWORD",
         "CALENDAR_DB_PASSWORD", "N8N_ENCRYPTION_KEY"]
if not path.exists():
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.writelines(f"{n}={secrets.token_hex(16)}\n" for n in names)
    print("создан local.env")
