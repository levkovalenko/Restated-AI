# Restated AI

**Know exactly what you've signed.**

Restated AI is an open-source contract management application that automatically parses, tracks, and visualizes changes across amended & restated agreements using AI-powered analysis.

![Restated AI Dashboard](https://img.shields.io/badge/status-open%20source-success)
![License](https://img.shields.io/badge/license-MIT-blue)
![Python](https://img.shields.io/badge/python-3.11+-blue.svg)
![Next.js](https://img.shields.io/badge/next.js-14-black)

## Why Restated AI?

Managing amended contracts is painful. You receive an amendment, but what's actually changed? Which clauses are still active? What did the original say?

Restated AI solves this by:
- 🤖 **Automatically parsing** contracts using AI
- 🎨 **Color-coding changes** so you instantly see what's modified
- 📚 **Tracking full history** of every clause across all amendments
- 📄 **Generating clean PDFs** with all changes incorporated

Perfect for legal teams, contract managers, and anyone who needs clarity in their agreements.

## Features

- 📄 **AI-Powered Parsing**: Extracts clauses, metadata, and structure using an external OpenAI-compatible LLM service or Google Gemini
- 🔍 **Change Tracking**: Visual highlighting of added, modified, and eliminated clauses across amendments
- 📝 **Side Letter Support**: Identifies and tracks side letter modifications
- 📊 **Version History**: Complete timeline showing how each clause evolved over time
- 🎨 **Clean UI**: Modern, elegant interface built with Next.js and Tailwind CSS
- 📥 **PDF Export**: Generate clean, formatted amended & restated agreements
- 💡 **AI Summaries**: Get instant key points for each agreement

## Tech Stack

### Backend
- **FastAPI** - Modern Python web framework
- **SQLAlchemy** - ORM for database management
- **OpenAI-compatible LLM API / Google Gemini** - AI-powered contract parsing
- **ReportLab** - PDF generation
- **SQLite** - Lightweight database

### Frontend
- **Next.js 14** - React framework with TypeScript
- **Tailwind CSS** - Utility-first styling
- **Cormorant & DM Sans** - Premium typography

## Запуск через Docker Compose с вашим LLM-сервисом

Нужны только Docker Engine / Docker Desktop и Docker Compose v2+. Python,
Node.js и зависимости на компьютере устанавливать не требуется: они находятся
в образах бэкенда и фронтенда. LLM работает на вашем существующем сервере.

### 1. Заполните `.env`

Из корня репозитория:

```bash
cp .env.example .env
```

В `.env` задайте параметры своего OpenAI-совместимого сервиса:

```dotenv
LLM_PROVIDER=openai
LLM_BASE_URL=https://llm.your-company.example
LLM_ENDPOINT=/v1/chat/completions
LLM_API_KEY='ваш-ключ'
LLM_MODEL=точный-id-модели-на-вашем-сервере
LLM_TIMEOUT_SECONDS=300
LLM_MAX_TOKENS=8192
```

| Поле | Что указать |
| --- | --- |
| `LLM_BASE_URL` | Протокол, адрес и при необходимости порт/префикс вашего сервиса, без завершающего `/` |
| `LLM_ENDPOINT` | Путь Chat Completions; обычно `/v1/chat/completions` |
| `LLM_API_KEY` | Только ключ: бэкенд сам добавляет `Authorization: Bearer`. Если сервер не требует авторизации, оставьте пустым |
| `LLM_MODEL` | Точный идентификатор развёрнутой Qwen-4, который принимает ваш сервер в поле `model` |
| `LLM_TIMEOUT_SECONDS` | Таймаут одного запроса к LLM в секундах |
| `LLM_MAX_TOKENS` | Максимальное число токенов ответа; должно соответствовать ограничениям сервера |

Адрес запроса — это `LLM_BASE_URL + LLM_ENDPOINT`. Например, если полный адрес
`https://ai.company.example:8443/inference/v1/chat/completions`, заполните:

```dotenv
LLM_BASE_URL=https://ai.company.example:8443
LLM_ENDPOINT=/inference/v1/chat/completions
```

Не дублируйте `/v1` в обоих полях. Имя модели берите из конфигурации сервера
или его `GET /v1/models`, если этот endpoint доступен. Человекочитаемое название
модели может отличаться от идентификатора API.

Сервис должен принимать `POST` с `model`, `messages`, `temperature`, `max_tokens`,
`stream: false`, `response_format: {"type": "json_object"}` и возвращать JSON-текст
в `choices[0].message.content`. Схема требуемого JSON включается в системный промпт,
ответ проверяется бэкендом. Все LLM-функции приложения используют эти настройки.
В режиме `openai` ключ Google не нужен, запросы идут только по заданному адресу.
Ключ доступен бэкенду и не включается в сборку фронтенда.

### 2. Дайте контейнеру сетевой доступ к сервису

Для отдельного сервера используйте его доступный из Docker DNS-адрес или IP.
В firewall / reverse proxy разрешите обращения от компьютера, на котором работает Docker,
к нужному порту. При VPN убедитесь, что маршрут доступен контейнерам.

Если ваш сервис работает на этом же компьютере, используйте, например:

```dotenv
LLM_BASE_URL=http://host.docker.internal:9000
LLM_ENDPOINT=/v1/chat/completions
```

`localhost` внутри бэкенда обозначает сам контейнер. Для доступа к хосту в Compose
уже добавлен `host.docker.internal`. На Linux сервис на хосте должен слушать адрес,
доступный из Docker bridge, а не только `127.0.0.1`. Для сервиса в другой Docker-сети
нужно обеспечить общую сеть или доступ через опубликованный порт хоста.

### 3. Соберите и запустите

```bash
docker compose up -d --build
docker compose ps
```

- Фронтенд: http://localhost:3000
- Бэкенд / Swagger: http://localhost:8000/docs
- Проверка бэкенда: http://localhost:8000/health

Порты опубликованы на `127.0.0.1`. Бэкенд запускается и без работающей LLM:
`/health` проверяет приложение, а подключение к модели проверяется отдельной командой.

```bash
docker compose exec backend python -m app.check_llm
```

Она отправляет небольшой реальный запрос с вашим ключом и именем модели и проверяет
структурированный ответ. При успехе выведет `LLM connection OK`.
Далее откройте фронтенд, нажмите **New Agreement** и загрузите PDF, включая скан.
Страницы без текстового слоя автоматически распознаются внутри контейнера через
Tesseract на русском и английском. Предварительно выполнять OCR не требуется.
Нажмите **Continue to Amendments** и дождитесь распознавания и анализа. Затем добавьте
допсоглашения либо выберите **No Amendments** — оригинал тоже появится в списке.

Внешней LLM передаётся текст PDF с исходными номерами страниц. Большой исходный договор
разбирается последовательными частями: по умолчанию до `LLM_DOCUMENT_CHUNK_CHARS=12000`
символов текста на запрос. Для каждой части контекстное окно сервера должно вмещать
также инструкции и ответ. При применении поправок договор делится на группы пунктов
по `LLM_AMENDMENT_CONTEXT_CHARS=48000` символов, а PDF поправки — на части по
`LLM_DOCUMENT_CHUNK_CHARS`. Каждая часть сравнивается со всеми группами; текст пунктов
не обрезается. Один отдельный очень большой пункт остаётся целым и может требовать
большего контекстного окна. Прогресс виден как `LLM: amendment fragment …, contract batch …`.
Результаты сравнений сохраняются для повторной попытки. Пустой список изменений не
считается ошибкой отдельного сравнения, но если изменений не найдено во всём документе,
сервис сообщает об этом и не добавляет запись о применённой поправке.

Название и дата поправки извлекаются из начала и конца PDF (до 24 тысяч символов);
это ограничение относится только к метаданным. Для поиска изменений обрабатывается
весь текст. При превышении контекста сервером сервис показывает причину напрямую;
можно уменьшить размер групп. Ошибки LLM не подменяются фиктивной датой поправки.
При обрезанном ответе увеличьте `LLM_MAX_TOKENS` или уменьшите размер части.

OCR работает постранично; скан на 138 страниц может обрабатываться несколько минут
или дольше в зависимости от качества страниц и ресурсов Docker. Во время обработки
оставьте окно загрузки открытым. Прогресс виден в логах:

```bash
docker compose logs -f backend
```

`OCR: recognizing page 12/138` — распознавание страницы, `LLM: parsing document part 2/20`
— анализ очередной части. Распознанный текст кешируется в volume базы, поэтому повторная
обработка того же PDF не запускает OCR заново. Исходные PDF сохраняются без изменения.
Сквозное качество распознавания зависит от читаемости скана; сверяйте результат с оригиналом.

Дополнительные настройки в `.env`:

```dotenv
OCR_LANGUAGES=rus+eng
OCR_DPI=200
OCR_PAGE_TIMEOUT_SECONDS=120
LLM_DOCUMENT_CHUNK_CHARS=12000
```

Они уже имеют значения по умолчанию; менять `.env` для включения OCR не нужно.
OCR и вызовы LLM выполняются в рабочих потоках, чтобы длительный разбор не блокировал
проверку доступности бэкенда. Ошибка обработки отображается в окне загрузки.

Разобранные части документа сохраняются в volume базы. После ошибки повторная загрузка
того же PDF использует сохранённые результаты частей; в логах появится
`LLM: reusing saved document part`. Смена модели, адреса API или инструкций разбора
создаёт отдельный кеш. Эта возможность действует для разборов после её установки;
результаты частей, обработанных прежней версией без сохранения, восстановить нельзя.

Если модель возвращает пустой ответ для таблицы, приложения или ненумерованного текста,
сервис повторяет запрос с инструкциями для приложений. После повторного пустого или
непригодного ответа текст страницы сохраняется как `OCR text (review required)`.
В просмотре договора показывается предупреждение: такие страницы нужно сверять с PDF,
особенно числа в таблицах. Сетевые ошибки по-прежнему останавливают обработку,
сохраняя уже разобранные части для следующей попытки.

### Перезапуск, логи и данные

После изменения параметров LLM в `.env` пересоздайте бэкенд:

```bash
docker compose up -d --force-recreate backend
docker compose logs -f backend frontend
```

`NEXT_PUBLIC_API_URL` — адрес бэкенда, доступный **браузеру**, по умолчанию
`http://localhost:8000`. Он встраивается в JavaScript при сборке, поэтому после
его изменения выполните `docker compose up -d --build frontend`.
При изменении `FRONTEND_PORT` или `BACKEND_PORT` обновите также `CORS_ORIGINS`
и `NEXT_PUBLIC_API_URL` в `.env`.

SQLite и загруженные PDF сохраняются в отдельных Docker volumes `database` и `uploads`.
Существующие локальные `contracts.db` и файлы из `app/static/uploads` автоматически
не переносятся: первый запуск Compose создаёт отдельную пустую базу.

```bash
docker compose down
```

Эта команда останавливает сервисы, сохраняя данные. `docker compose down -v`
удаляет volumes вместе с базой и загруженными PDF.

### Проверки только в Docker

Сборка фронтенда выполняет `next build`. Тесты бэкенда можно запустить в отдельном
одноразовом контейнере с базой в памяти; подключения к настоящей LLM им не нужны:

```bash
docker compose build
docker compose run --rm --no-deps -e DATABASE_URL=sqlite:///:memory: -e OCR_CACHE_DIR=/tmp/ocr-tests -v /srv/app/static/uploads -v ./tests:/srv/tests:ro backend python -m pytest -p no:cacheprovider tests/
```

Если Docker сообщает `Cannot connect to the Docker daemon`, сначала запустите
Docker Engine / Docker Desktop. При HTTP 401/403 проверьте ключ и права, при HTTP 404 —
полный адрес endpoint и идентификатор модели. При ошибке соединения проверьте DNS,
порт, firewall и доступность сервиса именно из контейнера. TLS-проверка сертификата
включена; для внутреннего CA добавьте доверенный сертификат в образ бэкенда.

## Manual installation (optional, without Docker)

### Prerequisites

- Python 3.11+
- Node.js 18+
- Google Gemini API key

## Installation

### 1. Clone the Repository

\`\`\`bash
git clone https://github.com/Flosters/Restated-AI.git
cd Restated-AI
\`\`\`

### 2. Set Up Backend

\`\`\`bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\\Scripts\\activate

# Install dependencies
pip install -r requirements.txt

# Create .env file
cp .env.example .env
\`\`\`

For the external service, use the LLM settings described above. To use the original
Gemini backend instead, edit `.env` and set:
\`\`\`bash
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.5-flash
GOOGLE_API_KEY=your_api_key_here

# Optional: configure if deploying beyond localhost
CORS_ORIGINS=http://localhost:3000
NEXT_PUBLIC_API_URL=http://localhost:8000
\`\`\`

**Get your free API key**:
1. Go to [Google AI Studio](https://ai.google.dev/)
2. Click "Get API Key"
3. Create a new API key or use an existing one
4. Copy and paste it into your `.env` file

**Note**: The free tier allows 5 requests per minute. The app includes automatic retry logic with backoff for rate limits, so it will work on the free tier — just slower with multiple amendments. For faster processing, enable billing on your Google Cloud project.

### 3. Set Up Frontend

\`\`\`bash
cd frontend
npm install
\`\`\`

### 4. Run the Application

**Terminal 1 - Backend:**
\`\`\`bash
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
\`\`\`

**Terminal 2 - Frontend:**
\`\`\`bash
cd frontend
npm run dev
\`\`\`

Open http://localhost:3000 in your browser.

## Usage

### First Time Setup
1. Enter your name and company when prompted
2. This helps identify counterparties in your agreements

### Uploading Contracts
1. Click **"New Agreement"**
2. Upload the original contract PDF
3. Optionally upload amendment or side letter PDFs
4. Click **"Generate Amended & Restated Agreement"**

### Viewing Contracts
- **Star icon** - View AI-generated key points
- **Eye icon** - Open the agreement viewer
- **Download icon** - Export as PDF

### Contract Viewer Features
- Click any colored clause to see its version history
- **Blue** = Added clauses
- **Red** = Modified terms
- **Green** = Eliminated clauses
- **Purple** = Side letter modifications
- Toggle the **Smart Legend** to see color meanings
- Click **Overview** to see document timeline and sources

## Project Structure

\`\`\`
restated/
├── app/                      # Backend (FastAPI)
│   ├── main.py              # API endpoints
│   ├── models.py            # Database models
│   ├── schemas.py           # Pydantic schemas
│   ├── gemini_parser.py     # AI parsing logic
│   ├── amendment.py         # Amendment application
│   ├── export.py            # PDF generation
│   └── static/              # Uploaded files
├── frontend/                 # Frontend (Next.js)
│   ├── app/                 # Pages and layouts
│   ├── components/          # React components
│   ├── lib/                 # API client
│   └── types/               # TypeScript types
├── tests/                    # Test suite (pytest)
├── .env.example             # Environment template
├── requirements.txt         # Python dependencies
└── README.md               # This file
\`\`\`

## Troubleshooting

### Missing `GOOGLE_API_KEY` in Gemini mode
Make sure you:
1. Created a `.env` file in the root directory (copy from `.env.example`)
2. Added your API key: `GOOGLE_API_KEY=your_actual_key_here`
3. Restarted the backend server

For your own OpenAI-compatible service, use `LLM_PROVIDER=openai` and fill the
`LLM_*` connection settings instead.

### PDFs not parsing correctly
- Scanned PDFs are recognized automatically in the backend Docker container.
- Check `docker compose logs -f backend` for OCR page progress or an LLM error.
- If a scan is unreadable, try `OCR_DPI=300` and recreate the backend container.
- The bundled OCR languages are Russian and English; other languages require their Tesseract data in the image.

### Frontend can't connect to backend
- Make sure the backend is running on port 8000
- Check that no other service is using port 8000
- Verify `http://localhost:8000/docs` loads in your browser

## Security Notes

⚠️ **IMPORTANT**: This application is for internal use. Never expose it to the public internet without proper authentication and security measures.

- Keep your `.env` file private (already in `.gitignore`)
- Never commit API keys to version control
- The database contains your contract data - keep it secure
- Use HTTPS in production environments
- Consider adding authentication if deploying to a server

## Development

### Running Tests
\`\`\`bash
pytest tests/
\`\`\`

### Code Style
- Python: Follow PEP 8
- TypeScript/React: Follow Airbnb style guide
- Use meaningful variable names
- Comment complex logic

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (\`git checkout -b feature/amazing-feature\`)
3. Commit your changes (\`git commit -m 'Add amazing feature'\`)
4. Push to the branch (\`git push origin feature/amazing-feature\`)
5. Open a Pull Request

## Roadmap

- [ ] Multi-user support with authentication
- [ ] Export to Word/DOCX format
- [x] OCR support for scanned PDFs
- [ ] Batch upload for multiple contracts
- [ ] Custom clause templates
- [ ] Integration with DocuSign/HelloSign
- [ ] API for programmatic access

Want to contribute to any of these? Open an issue to discuss!

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

You're free to use, modify, and distribute this software for both personal and commercial purposes.

## Acknowledgments

- Built with [Google Gemini](https://ai.google.dev/)
- UI design inspired by legal document aesthetics
- Typography: [Cormorant](https://github.com/CatharsisFonts/Cormorant) & [DM Sans](https://fonts.google.com/specimen/DM+Sans)

## Support

For issues, questions, or contributions, please open an issue on GitHub.

---

Made with precision for legal professionals who need clarity in their contracts.
