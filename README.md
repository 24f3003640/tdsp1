# Q5 — Data-Analyst Telegram Bot (37.5 Marks)

Complete production-ready implementation of the TDS Data-Analyst Telegram Bot.

---

## 1. Environment Setup

Set the following environment variables in your deployment environment or `.env`:

- `TELEGRAM_BOT_TOKEN`: Token obtained from Telegram `@BotFather`
- `OPENAI_API_KEY`: API key for OpenAI / Gemini / AIProxy
- `OPENAI_BASE_URL`: Optional API endpoint (default: `https://api.openai.com/v1`)
- `HOST_URL`: The public base URL of your deployed service (e.g. `https://my-databot.onrender.com`)

---

## 2. Deploying to Free Web Hosts

### Option A: Render.com
1. Create a new **Web Service** on Render connected to your Git repository.
2. Select **Python 3** environment.
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `python main.py`
5. Add environment variables: `TELEGRAM_BOT_TOKEN`, `OPENAI_API_KEY`, `HOST_URL` (set `HOST_URL` to your Render app URL).

### Option B: Koyeb
1. Deploy Dockerfile or Python web service.
2. Port: `8000`.
3. Set environment variables.

---

## 3. Local Verification

To run locally and test with Telegram:

```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="your-bot-token"
export OPENAI_API_KEY="your-api-key"
export HOST_URL="http://localhost:8000"
python main.py
```

Test `/health` endpoint:
```bash
curl http://localhost:8000/health
```

Test `/run.jsonl` endpoint:
```bash
curl http://localhost:8000/run.jsonl
```
