import os
from fastapi import FastAPI

app = FastAPI(title="Rekha Service")

@app.get("/")
def home():
    return {"status": "ok", "service": "rekha"}

@app.get("/health")
def health():
    return {"healthy": True}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run(app, host="0.0.0.0", port=port)
  
