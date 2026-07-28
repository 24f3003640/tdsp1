from fastapi.testclient import TestClient
from main import app, extract_or_wrap_json

client = TestClient(app)

def test_health():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

def test_run_logs():
    res = client.get("/run.jsonl")
    assert res.status_code == 200

def test_extract_json():
    # Plain text wrapping
    out1 = extract_or_wrap_json("Hello world")
    assert out1 == {"answer": "Hello world"}
    
    # Valid json in block
    out2 = extract_or_wrap_json('```json\n{"answer": {"count": 42}}\n```')
    assert out2 == {"answer": {"count": 42}}

    # Raw json
    out3 = extract_or_wrap_json('{"answer": "ready"}')
    assert out3 == {"answer": "ready"}

if __name__ == "__main__":
    test_health()
    test_run_logs()
    test_extract_json()
    print("All local bot unit tests passed successfully!")
