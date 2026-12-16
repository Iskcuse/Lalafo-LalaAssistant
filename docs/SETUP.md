# Как запустить проект у себя

## 1. Репозиторий

Репозиторий: https://github.com/Iskcuse/Lalafo-LalaAssistant. Его уже создал и опубликовал Iskcuse.

## 2. Пригласить команду

1. Откройте репозиторий на github.com → **Settings** → **Collaborators** → **Add people**.
2. Введите GitHub-логин или почту каждого из четверых → **Add … to this repository**.
3. Каждому придёт письмо и уведомление на GitHub: нужно нажать **Accept invitation**. Без этого пушить нельзя.
4. Участники: GitHub Desktop → File → **Clone repository** → вкладка GitHub.com → выбрать репозиторий.

> Чтобы коммиты засчитывались вам, в GitHub Desktop → Settings → Git должна стоять та же почта, что в вашем аккаунте GitHub.

## 3. Живое демо

Приложению нужен сервер и база данных, поэтому оно работает на **Render**, а не на GitHub Pages.
1. Зайдите на render.com через GitHub → **New** → **Blueprint** → выберите этот репозиторий.
2. Render прочитает `render.yaml` и создаст веб-сервис и бесплатную базу PostgreSQL. Через 5–10 минут появится адрес вида `https://lala-booking.onrender.com`.
3. Впишите этот адрес в `pages/index.html` (кнопка «Открыть демо»). На GitHub Pages будет красивая ссылка `https://iskcuse.github.io/Lalafo-LalaAssistant/`, ведущая на демо.
4. Бесплатный сервер засыпает без посетителей. Перед защитой откройте демо заранее, чтобы оно проснулось.

## 4. IDE

**Берите PyCharm или IntelliJ IDEA, а не CLion.** CLion сделан для C и C++, а у нас Python (FastAPI) и обычный HTML/JS.

- **Backend и Frontend:** PyCharm Professional или IntelliJ IDEA Ultimate с плагином Python. Обе бесплатны по студенческой лицензии JetBrains (jetbrains.com/student, нужна университетская почта или GitHub Student Developer Pack). Если лицензии нет, хватит бесплатного PyCharm.
- **Дизайнер, питчер, исследователь:** IDE не нужна. Правьте `docs/` прямо на github.com (иконка карандаша) или в GitHub Desktop.

### Открыть проект в PyCharm / IntelliJ IDEA
1. **Open** → корневая папка `Lalafo-LalaAssistant` (не `backend`).
2. Интерпретатор: Settings → Project → Python Interpreter → **Add Interpreter** → Virtualenv → New, базовый Python 3.11+, папка `backend/.venv`.
3. Терминал внутри IDE:
   ```bash
   cd backend
   pip install -r requirements-dev.txt
   ```
4. Правый клик по папке `backend` → **Mark Directory as** → **Sources Root** (чтобы работал импорт `app`).
5. **Запуск:** Run → Edit Configurations → + → **Python** → Module: `uvicorn`, Parameters: `app.main:app --reload`, Working directory: `backend`. Откройте http://localhost:8000 — это и интерфейс, и API (документация на `/docs`).
6. **Демо-данные заново:** в терминале `python -m app.seed --reset` из папки `backend`.
7. **Тесты:** правый клик по `backend/tests` → **Run 'pytest in tests'**. Перед каждым пушем все тесты должны быть зелёными.
8. **Фронтенд** лежит в `frontend/` и обновляется без сборки: сохранили файл — обновите страницу.

## 5. Каждый день

```
Fetch origin → Pull     (забрать чужие изменения)
Current Branch → New Branch → feat/моя-задача
...работаете, коммитите...
Publish branch → Create Pull Request на github.com → смёрж после зелёного CI
```
Правила коммитов и задачи по ролям — в [TEAM.md](TEAM.md).
