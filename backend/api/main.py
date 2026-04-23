from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
# from config.db import get_connection
from backend.config.db import get_connection
from backend.config.minio_client import get_minio_client, BUCKET_NAME
import asyncio

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.websocket("/ws/live")
async def websocket_stream(websocket: WebSocket):
    await websocket.accept()
    print("WS connected")

    try:
        while True:
            await websocket.send_text("test")

            await asyncio.sleep(0.1)
    
    except Exception as e:
        print("WS error:",e)

    finally:
        print("WS disconnected")

#root test
@app.get("/events")
def get_events(limit: int = 50):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        SELECT id, event_type, confidence, image_url, creates_at
        FROM events
                ORDER BY creates_at DESC
                LIMIT %s
                """, (limit,))
    
    rows = cur.fetchall()

    cur.close()
    conn.close()

    #JSON
    results = []
    for row in rows:
        results.append({
            "id": row[0],
            "event_type": row[1],
            "confidence": float(row[2]),
            "image_url": f"http://10.21.100.31:9000/{row[3]}",
            "creates_at": str(row[4])
        })
    return results
