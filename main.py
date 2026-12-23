import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(
    title="Rekha API",
    description="Clean FastAPI service ready for Render deployment and Swagger UI testing.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class EchoRequest(BaseModel):
    message: str = Field(..., min_length=1, description="Text to process")
    metadata: Optional[Dict[str, Any]] = None


class ItemCreate(BaseModel):
    name: str = Field(..., min_length=1)
    value: Optional[str] = None


ITEMS_STORE: Dict[int, Dict[str, Any]] = {}
NEXT_ITEM_ID: int = 1


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": "Rekha-",
        "docs": "/docs",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/health")
def health_check() -> Dict[str, str]:
    return {"status": "healthy"}


@app.post("/echo")
def echo_message(payload: EchoRequest) -> Dict[str, Any]:
    try:
        cleaned = payload.message.strip()
        if not cleaned:
            raise ValueError("Message cannot be empty.")
        return {
            "received": cleaned,
            "metadata": payload.metadata or {},
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Internal processing error.") from exc


@app.get("/items")
def list_items() -> Dict[str, Any]:
    return {"count": len(ITEMS_STORE), "items": list(ITEMS_STORE.values())}


@app.post("/items", status_code=201)
def create_item(item: ItemCreate) -> Dict[str, Any]:
    global NEXT_ITEM_ID
    record = {
        "id": NEXT_ITEM_ID,
        "name": item.name.strip(),
        "value": item.value,
    }
    ITEMS_STORE[NEXT_ITEM_ID] = record
    NEXT_ITEM_ID += 1
    return record


@app.get("/items/{item_id}")
def get_item(item_id: int) -> Dict[str, Any]:
    if item_id not in ITEMS_STORE:
        raise HTTPException(status_code=404, detail="Item not found.")
    return ITEMS_STORE[item_id]


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=False)
