import os

# До импорта приложения: настройки читаются один раз при импорте.
os.environ.setdefault("DB_PATH", ":memory:")  # lifespan не создаёт файл базы
os.environ.setdefault("HOST_TOKEN", "test-host-token")
os.environ.setdefault("WRITE_RATE_PER_MINUTE", "1000")
