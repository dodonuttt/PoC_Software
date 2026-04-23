from ultralytics import YOLO
from fastapi import FastAPI, WebSocket
from datetime import timedelta
import cv2
import time
import os
import base64
import asyncio
import json

from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from backend.config.db import get_connection
from backend.config.minio_client import get_minio_client, BUCKET_NAME

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

model = YOLO("yolov8n.pt")

os.makedirs("temp", exist_ok=True)

last_detect_time = 0
detected = False


# --- แก้ไขฟังก์ชัน handle_detection ---
def handle_detection(frame, confidence):
    global last_detect_time
    if time.time() - last_detect_time < 5:
        return None # คืนค่า None ถ้ายังไม่ถึงเวลาตรวจจับใหม่

    last_detect_time = time.time()
    filename = f"{int(time.time())}.jpg"
    filepath = f"temp/{filename}"
    cv2.imwrite(filepath, frame)

    # ... (ส่วน MinIO เหมือนเดิม) ...
    minio_client = get_minio_client()
    object_name = f"camera-1/{filename}"
    minio_client.fput_object(BUCKET_NAME, object_name, filepath)
    url = minio_client.presigned_get_object(BUCKET_NAME, object_name, expires=timedelta(hours=1))

    conn = get_connection()
    cur = conn.cursor()
    # ใช้ RETURNING เพื่อเอาข้อมูลกลับมาสร้าง JSON
    cur.execute("""
        INSERT INTO events (event_type, confidence, image_url)
        VALUES (%s, %s, %s)
        RETURNING id, event_type, confidence, image_url, creates_at
    """, ("Bottle", confidence, url))
    
    new_event = cur.fetchone() # ดึงค่าที่เพิ่ง Insert
    conn.commit()
    cur.close()
    conn.close()

    return {
        "id": new_event[0],
        "type": new_event[1],
        "confidence": float(new_event[2]),
        "image_url": new_event[3],
        "time": new_event[4].strftime("%d/%m/%Y %H:%M:%S")
    }


@app.websocket("/ws/live")
async def websocket_stream(websocket: WebSocket):
    global detected

    is_detected_locally = False
    await websocket.accept()
    
    # --- ดึง path จาก frontend (เช่น 0, 1 หรือ rtsp) ---
    params = websocket.query_params
    camera_path = params.get("path", "0")
    try:
        source = int(camera_path) # ถ้าเป็นตัวเลขให้แปลงเป็น int
    except ValueError:
        source = camera_path # ถ้าเป็น rtsp ให้ใช้ string
        
    cap = cv2.VideoCapture(source)
    print(f"CAM OPEN: {cap.isOpened()} on source: {source}")
    # --- เพิ่มการตรวจสอบว่าเปิดกล้องได้จริงไหม ---
    if not cap.isOpened():
        print(f"ERROR: Could not open camera source {source}")
        # ส่งข้อความบอก Frontend ก่อนปิด (ถ้าต้องการ)
        await websocket.send_text(json.dumps({"error": "Camera Busy or Not Found"}))
        await websocket.close()
        return

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            found_bottle = False
            conf = 0.0
            results = model(frame, classes=[39], verbose=False)

            for r in results:
                for box in r.boxes:
                    conf = float(box.conf[0])
                    if conf > 0.5:
                        found_bottle = True

            # --- แก้ไขตรงนี้: ประกาศตัวแปรรับค่าจาก handle_detection ---
            event_data = None
            if found_bottle and not detected:
                # ต้องแก้ไข handle_detection ให้ return ค่าด้วย (ดูโค้ดด้านล่าง)
                event_data = handle_detection(frame, conf)
                detected = True

            if not found_bottle:
                detected = False

            annotated = results[0].plot()
            annotated = cv2.resize(annotated, (640, 480))
            _, buffer = cv2.imencode(".jpg", annotated)
            jpg_as_text = base64.b64encode(buffer).decode("utf-8")

            # --- แก้ไขการส่งข้อมูล: ส่งเป็น JSON Payload ---
            payload = {
                "frame": jpg_as_text,
                "event": event_data # จะเป็น None ถ้าไม่มีการตรวจจับใหม่
            }
            await websocket.send_text(json.dumps(payload))

            await asyncio.sleep(0.03)

    except Exception as e:
        print("WebSocket error:", e)
    finally:
        cap.release()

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
            "creates_at": row[4].strftime("%d/%m/%Y %H:%M:%S")
        })
    return results

class CameraCreate(BaseModel):
    name: str
    location: str
    source: str

@app.get("/cameras")
def get_cameras():
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT id, name, location, source FROM cameras ORDER BY id ASC")
    rows = cur.fetchall()

    cur.close()
    conn.close()

     #JSON
    results = []
    for row in rows:
        results.append({
            "id": row[0],
            "name": row[1],
            "location": row[2],
            "source": row[3]
        })
    return results

# API Add new cameras
@app.post("/cameras")
def add_camera(cam: CameraCreate):
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("INSERT INTO cameras (name, location, source) VALUES (%s, %s, %s)",
                (cam.name, cam.location, cam.source)
                )
    conn.commit()
    cur.close()
    conn.close()
    return {"message": "Camera added successfully"}