import os
import json
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List
from dotenv import load_dotenv
from supabase import create_client


# Load env vars
load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in .env")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

app = FastAPI(
    title="Parking Tracker API",
    description="API for tracking parking lot availability",
    version="0.0.1",
)

# ----------------------------
# MODELS
# ----------------------------
class ParkingLot(BaseModel):
    id: int
    code: str
    name: str
    type: str
    capacity: int
    available: int

class UpdateRequest(BaseModel):
    change: int  # +1 or -1

class EventRequest(BaseModel):
    event_type: str  # "in" or "out"
# ----------------------------
# ROUTES
# ----------------------------
@app.get("/availability", response_model=List[ParkingLot])
def get_availability():
    try:
        response = supabase.table("parking_lots").select("id, code, name, type, capacity, available").order("id").execute()

    except Exception as e:
            raise HTTPException(status_code=500, detail=e)
    else:
        return response.data


# @app.post("/update/{lot_id}")
# def update_availability(lot_id: int, req: UpdateRequest):
#     if req.change not in (-1, 1):
#         raise HTTPException(status_code=400, detail="Change must be +1 or -1")

#     # Fetch current row
#     response = (
#         supabase.table("parking_lots")
#         .select("capacity, available, name, type")
#         .eq("id", lot_id)
#         .single()
#         .execute()
#     )
#     row = json.loads(json.dumps(response.data))
#     if not row:
#         raise HTTPException(status_code=404, detail="Parking lot not found")

#     new_value = row["available"] + req.change

#     if new_value < 0 or new_value > row["capacity"]:
#         raise HTTPException(status_code=400, detail="Update would exceed bounds")

#     # Update availability
#     supabase.table("parking_lots").update(
#         {"available": new_value}
#     ).eq("id", lot_id).execute()

#     # Insert into lot_updates
#     supabase.table("lot_updates").insert(
#         {
#             "lot_id": lot_id,
#             "change": req.change,
#             "prev_available": row["available"],
#             "new_available": new_value,
#         }
#     ).execute()

#     return {"lot_id": lot_id, "available": new_value, "name": row.get("name"), "type": row.get("type")}


@app.post("/parking_events/{lot_id}")
def enqueue_event(lot_id: int, req: EventRequest):
    if req.event_type not in ("in", "out"):
        raise HTTPException(status_code=400, detail="event_type must be 'in' or 'out'")

    # Ensure lot exists and get capacity/availability
    response = (
        supabase.table("parking_lots")
        .select("id, name, capacity, available")
        .eq("id", lot_id)
        .single()
        .execute()
    )
    lot = response.data
    if not lot:
        raise HTTPException(status_code=404, detail="Parking lot not found")

    # Validation rules
    if req.event_type == "in" and lot["available"] <= 0:
        raise HTTPException(status_code=400, detail="Lot is full, cannot add more vehicles")
    if req.event_type == "out" and lot["available"] >= lot["capacity"]:
        raise HTTPException(status_code=400, detail="Lot is empty, cannot remove vehicles")

    # Insert event
    try:
        supabase.table("parking_events").insert(
            {"lot_id": lot_id, "event_type": req.event_type}
        ).execute()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {"status": "queued", "lot_id": lot_id, "event_type": req.event_type}


@app.post("/refresh")
def refresh_events():
    try:
        # Call Postgres function
        supabase.rpc("process_parking_events").select("*").execute()

        # Return latest availability
        response = supabase.table("parking_lots").select(
            "id, code, name, type, capacity, available"
        ).order("id").execute()

        return {"status": "ok", "lots": response.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))