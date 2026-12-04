# ⚠️ Миграция базы: параметр сложности

Временная инструкция для ветки `feature/difficult`.

Приложение **не** мигрирует старую базу автоматически. Если старые данные не нужны, остановите приложение и удалите `assemblies.db`: при следующем запуске будет создана пустая база актуальной схемы.

Чтобы сохранить данные, остановите приложение, сделайте резервную копию и один раз выполните скрипт на базе прежней схемы:

```bash
cp assemblies.db assemblies_backup.db
python - <<'EOF'
import sqlite3

con = sqlite3.connect('assemblies.db')
con.executescript('''
ALTER TABLE parts
    ADD COLUMN difficult INTEGER NOT NULL DEFAULT 0 CHECK (difficult >= 0);
ALTER TABLE assemblies
    ADD COLUMN difficult INTEGER NOT NULL DEFAULT 0 CHECK (difficult >= 0);
''')
con.commit()
print('Миграция завершена')
EOF
```

В Windows вместо `cp` используйте `copy assemblies.db assemblies_backup.db`, а вместо `python` при необходимости — `py`. Тот же SQL можно выполнить вручную в DB Browser for SQLite или через `sqlite3`.

Все существующие детали и сборки получат сложность `0`; остальные данные сохранятся. Повторно запускать скрипт на уже мигрированной базе не нужно: SQLite сообщит, что колонка уже существует. Предварительно проверить миграцию можно на копии `assemblies_dev.db`, указав её имя в `sqlite3.connect`, а затем запустив приложение через `BALKA_DB=assemblies_dev.db` (см. раздел «Данные» в README). Новая пустая база миграции не требует.
