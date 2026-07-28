import os
import sys
import io
import re
import json
import time
import trace
import logging
import threading
import subprocess
import requests
from typing import Dict, Any, List
from fastapi import FastAPI, Response
from fastapi.responses import PlainTextResponse
import uvicorn

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# Environment variables
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")
MODEL_NAME = os.getenv("MODEL_NAME", "gpt-4o-mini")
HOST_URL = os.getenv("HOST_URL", "http://localhost:8000").rstrip("/")

app = FastAPI(title="TDS Data Analyst Telegram Bot")

# Storage for agent execution logs
session_logs: List[Dict[str, Any]] = []
log_lock = threading.Lock()

def record_log(event_type: str, data: Any):
    with log_lock:
        entry = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "type": event_type,
            "data": data
        }
        session_logs.append(entry)

@app.get("/health")
def health_check():
    return {"status": "ok", "time": time.time()}

@app.get("/run.jsonl", response_class=PlainTextResponse)
def get_run_logs():
    with log_lock:
        lines = [json.dumps(log) for log in session_logs]
        return "\n".join(lines)

def run_python_code(code: str) -> str:
    """Executes python code safely and captures stdout/stderr."""
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    
    sys.stdout = stdout_buf
    sys.stderr = stderr_buf
    
    global_env = {
        "__builtins__": __builtins__,
        "requests": requests,
        "json": json,
        "re": re,
        "os": os,
        "sys": sys,
        "time": time,
    }
    
    # Try importing common data science libraries
    try:
        import pandas as pd
        global_env["pd"] = pd
        global_env["pandas"] = pd
    except ImportError:
        pass
        
    try:
        import numpy as np
        global_env["np"] = np
        global_env["numpy"] = np
    except ImportError:
        pass

    try:
        from bs4 import BeautifulSoup
        global_env["BeautifulSoup"] = BeautifulSoup
    except ImportError:
        pass

    try:
        exec(code, global_env)
        output = stdout_buf.getvalue()
        errors = stderr_buf.getvalue()
    except Exception as e:
        output = stdout_buf.getvalue()
        errors = f"Execution Error: {type(e).__name__}: {str(e)}"
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr

    result = output
    if errors:
        result += f"\n[Errors/Stderr]:\n{errors}"
    
    return result if result.strip() else "[Code executed successfully with no output]"

def call_llm(messages: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Call OpenAI compatible API with python execution tool."""
    tools = [
        {
            "type": "function",
            "function": {
                "name": "run_python",
                "description": "Execute Python code to fetch, clean, process, or analyze data. Code stdout is returned.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "code": {
                            "type": "string",
                            "description": "Python code to execute."
                        }
                    },
                    "required": ["code"]
                }
            }
        }
    ]

    headers = {
        "Authorization": f"Bearer {OPENAI_API_KEY}",
        "Content-Type": "application/json"
    }

    payload = {
        "model": MODEL_NAME,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "temperature": 0.1
    }

    url = f"{OPENAI_BASE_URL}/chat/completions"
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    return resp.json()

SYSTEM_PROMPT = """You are a Data Analyst AI Bot answering automated grading questions.
Your goal is to solve the user's data question accurately by running Python code when necessary.

CRITICAL FORMATTING INSTRUCTIONS:
1. You must answer the message accurately.
2. Your FINAL output message MUST be a single raw valid JSON object.
3. The JSON object MUST contain the key "answer" with the requested answer payload (matching the exact schema, types, and key names requested by the question).
4. Put a placeholder URL in "log_url" (e.g. "LOG_URL_PLACEHOLDER").
5. DO NOT output any prose, commentary, intro text, markdown block fences (```json ... ```), or extra characters outside the JSON object.
6. If a message is a multi-turn setup (e.g. "I will send data next"), reply immediately with {"answer": "ready", "log_url": "LOG_URL_PLACEHOLDER"}.
"""

def process_message(chat_id: int, user_text: str, chat_history: List[Dict[str, Any]]) -> str:
    record_log("user_message", {"chat_id": chat_id, "text": user_text})
    
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(chat_history)
    messages.append({"role": "user", "content": user_text})

    max_steps = 10
    step = 0
    final_raw_output = ""

    while step < max_steps:
        step += 1
        try:
            res = call_llm(messages)
            choice = res["choices"][0]["message"]
            messages.append(choice)

            tool_calls = choice.get("tool_calls", [])
            if tool_calls:
                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    fn_args = json.loads(tc["function"]["arguments"])
                    call_id = tc["id"]

                    if fn_name == "run_python":
                        code = fn_args.get("code", "")
                        record_log("tool_call", {"step": step, "code": code})
                        tool_out = run_python_code(code)
                        record_log("tool_output", {"step": step, "output": tool_out[:1000]})

                        messages.append({
                            "role": "tool",
                            "tool_call_id": call_id,
                            "name": fn_name,
                            "content": tool_out
                        })
            else:
                final_raw_output = choice.get("content", "").strip()
                break
        except Exception as e:
            logger.error(f"Error in agent step {step}: {e}")
            final_raw_output = json.dumps({"answer": f"Error during processing: {str(e)}", "log_url": "LOG_URL_PLACEHOLDER"})
            break

    # Parse and enforce strict JSON shape
    clean_json = extract_or_wrap_json(final_raw_output)
    clean_json["log_url"] = f"{HOST_URL}/run.jsonl"
    
    formatted_reply = json.dumps(clean_json)
    record_log("bot_response", {"chat_id": chat_id, "response": formatted_reply})
    return formatted_reply

def extract_or_wrap_json(text: str) -> Dict[str, Any]:
    """Extracts first valid JSON object from string or wraps string as answer."""
    text_clean = re.sub(r"^```json\s*", "", text, flags=re.IGNORECASE)
    text_clean = re.sub(r"^```\s*", "", text_clean)
    text_clean = re.sub(r"\s*```$", "", text_clean).strip()

    try:
        parsed = json.loads(text_clean)
        if isinstance(parsed, dict):
            if "answer" not in parsed:
                return {"answer": parsed}
            return parsed
    except Exception:
        pass

    # Search for balanced JSON object {...}
    match = re.search(r"(\{.*\})", text, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(1))
            if isinstance(parsed, dict):
                if "answer" not in parsed:
                    return {"answer": parsed}
                return parsed
        except Exception:
            pass

    return {"answer": text}

def send_telegram_message(chat_id: int, text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
    except Exception as e:
        logger.error(f"Failed to send Telegram message to {chat_id}: {e}")

def telegram_poller():
    logger.info("Starting Telegram long-polling loop...")
    offset = 0
    chat_histories: Dict[int, List[Dict[str, Any]]] = {}

    while True:
        if not TELEGRAM_BOT_TOKEN:
            logger.warning("TELEGRAM_BOT_TOKEN not set. Polling paused...")
            time.sleep(10)
            continue

        try:
            url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
            params = {"offset": offset, "timeout": 20}
            resp = requests.get(url, params=params, timeout=30)
            
            if resp.status_code == 200:
                data = resp.json()
                for update in data.get("result", []):
                    offset = update["update_id"] + 1
                    msg = update.get("message")
                    if msg and "text" in msg:
                        chat_id = msg["chat"]["id"]
                        user_text = msg["text"]
                        
                        history = chat_histories.get(chat_id, [])
                        reply = process_message(chat_id, user_text, history)
                        
                        history.append({"role": "user", "content": user_text})
                        history.append({"role": "assistant", "content": reply})
                        chat_histories[chat_id] = history[-10:] # keep last 10 turns
                        
                        send_telegram_message(chat_id, reply)
        except Exception as e:
            logger.error(f"Error in telegram_poller: {e}")
            time.sleep(5)

def self_ping_loop():
    """Self ping to keep free web services active."""
    while True:
        time.sleep(600) # Every 10 minutes
        try:
            if HOST_URL and "localhost" not in HOST_URL:
                requests.get(f"{HOST_URL}/health", timeout=5)
        except Exception:
            pass

@app.on_event("startup")
def startup_event():
    t_poll = threading.Thread(target=telegram_poller, daemon=True)
    t_poll.start()
    
    t_ping = threading.Thread(target=self_ping_loop, daemon=True)
    t_ping.start()

if __name__ == "__main__":
    port = int(os.getenv("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
