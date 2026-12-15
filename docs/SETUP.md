# Как запустить проект у себя

## 1. Опубликовать репозиторий (делает один человек)

1. Распакуйте `lala-admin.zip`. Папка `lala-admin` — это и есть репозиторий.
2. **GitHub Desktop** → File → **Add local repository** → выберите папку `lala-admin`.
   Desktop скажет, что это ещё не git-репозиторий → нажмите **create a repository** → **Create repository**.
3. Внизу слева появится первый коммит. Если не появился: введите в Summary `chore: initial commit` → **Commit to main**.
4. **Publish repository**. Снимите галочку **Keep this code private**: GitHub Pages на бесплатном аккаунте работает только для публичных репозиториев, и жюри нужен доступ к коду.

## 2. Пригласить команду

1. Откройте репозиторий на github.com → **Settings** → **Collaborators** → **Add people**.
2. Введите GitHub-логин или почту каждого из четверых → **Add … to this repository**.
3. Каждому придёт письмо и уведомление на GitHub: нужно нажать **Accept invitation**. Без этого пушить нельзя.
4. Участники: GitHub Desktop → File → **Clone repository** → вкладка GitHub.com → выбрать репозиторий.

> Чтобы коммиты засчитывались вам, в GitHub Desktop → Settings → Git должна стоять та же почта, что в вашем аккаунте GitHub.

## 3. Включить живое демо

1. Репозиторий → **Settings** → **Pages** → Source: **GitHub Actions**.
2. Вкладка **Actions** → дождитесь зелёной галочки у «Deploy frontend to GitHub Pages».
3. Ссылка: `https://<логин>.github.io/lala-admin/`. Без backend страница работает в демо-режиме.
4. Backend: render.com → New → **Blueprint** → этот репозиторий. Сгенерированный `HOST_TOKEN` берите в Environment и передавайте команде только личными сообщениями. После деплоя впишите адрес API в `frontend/config.js`, а адрес Pages — в `ALLOWED_ORIGINS` на Render.

## 4. IDE

**Берите PyCharm или IntelliJ IDEA, а не CLion.** CLion сделан для C и C++, а у нас Python (FastAPI) и обычный HTML/JS.

- **Backend и Frontend:** PyCharm Professional или IntelliJ IDEA Ultimate с плагином Python. Обе бесплатны по студенческой лицензии JetBrains (jetbrains.com/student, нужна университетская почта или GitHub Student Developer Pack). Если лицензии нет, хватит бесплатного PyCharm.
- **Дизайнер, питчер, PM:** IDE не нужна. Правьте `docs/` прямо на github.com (иконка карандаша) или в GitHub Desktop.

### Открыть проект в PyCharm / IntelliJ IDEA
1. **Open** → корневая папка `lala-admin` (не `backend`).
2. Интерпретатор: Settings → Project → Python Interpreter → **Add Interpreter** → Virtualenv → New, базовый Python 3.11+, папка `backend/.venv`.
3. Терминал внутри IDE:
   ```bash
   cd backend
   pip install -r requirements-dev.txt
   ```
4. Правый клик по папке `backend` → **Mark Directory as** → **Sources Root** (чтобы работал импорт `app`).
5. **Запуск API:** Run → Edit Configurations → + → **Python** → Module: `uvicorn`, Parameters: `app.main:app --reload`, Working directory: `backend`, Environment: `HOST_TOKEN=dev-secret`. Документация API: http://localhost:8000/docs
6. **Тесты:** правый клик по `backend/tests` → **Run 'pytest in tests'**. Все тесты должны быть зелёными перед каждым пушем.
7. **Фронт:** правый клик по `frontend/index.html` → Open In → Browser. Для работы с локальным API впишите `apiUrl: 'http://localhost:8000'` в `frontend/config.js`. **Не коммитьте это изменение**: на Pages должен стоять адрес Render.

## 5. Каждый день

```
Fetch origin → Pull     (забрать чужие изменения)
Current Branch → New Branch → feat/моя-задача
...работаете, коммитите...
Publish branch → Create Pull Request на github.com → смёрж после зелёного CI
```
Правила коммитов и задачи по ролям — в [TEAM.md](TEAM.md).
