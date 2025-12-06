from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from dotenv import load_dotenv
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, ConfigDict, EmailStr
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, timedelta
from passlib.context import CryptContext
import jwt
import os
import logging
from pathlib import Path
from emergentintegrations.llm.chat import LlmChat, UserMessage
import asyncio

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

# Security
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer()
JWT_SECRET = os.environ.get('JWT_SECRET')
JWT_ALGORITHM = os.environ.get('JWT_ALGORITHM', 'HS256')
JWT_EXPIRATION_HOURS = int(os.environ.get('JWT_EXPIRATION_HOURS', 720))

# Create the main app
app = FastAPI()
api_router = APIRouter(prefix="/api")

# Pydantic Models
class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: str
    role: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    email: str
    full_name: str
    role: str
    created_at: str

class AircraftCreate(BaseModel):
    tail_number: str
    aircraft_type: str
    squadron: str
    base: str

class AircraftResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    tail_number: str
    aircraft_type: str
    squadron: str
    base: str
    status: str
    created_at: str

class MaintenanceLogCreate(BaseModel):
    aircraft_id: str
    technician_id: str
    description: str
    maintenance_type: str

class MaintenanceLogResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    aircraft_id: str
    technician_id: str
    description: str
    maintenance_type: str
    status: str
    created_at: str

class MissionCreate(BaseModel):
    aircraft_id: str
    pilot_id: str
    mission_type: str
    scheduled_time: str
    description: Optional[str] = None

class MissionResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    aircraft_id: str
    pilot_id: str
    mission_type: str
    scheduled_time: str
    description: Optional[str] = None
    status: str
    created_at: str

class EmergencyCreate(BaseModel):
    type: str
    location: str
    description: str
    reporter_id: str

class EmergencyResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    type: str
    location: str
    description: str
    status: str
    reporter_id: str
    created_at: str

class EmergencyEventCreate(BaseModel):
    emergency_id: str
    event_type: str
    description: str
    user_id: str

class TrainingModuleCreate(BaseModel):
    title: str
    description: str
    content: str

class TrainingModuleResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    title: str
    description: str
    content: str
    created_at: str

class WelfareResourceCreate(BaseModel):
    title: str
    category: str
    description: str
    contact_info: Optional[str] = None

class WelfareResourceResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: str
    title: str
    category: str
    description: str
    contact_info: Optional[str] = None
    created_at: str

class DocumentCreate(BaseModel):
    title: str
    role_tags: List[str]
    content: str
    document_type: str

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None

class ChatResponse(BaseModel):
    response: str
    session_id: str

# Helper Functions
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(hours=JWT_EXPIRATION_HOURS)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)
    return encoded_jwt

async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise HTTPException(status_code=401, detail="Invalid authentication credentials")
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token has expired")
    except jwt.JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if user is None:
        raise HTTPException(status_code=401, detail="User not found")
    return user

# Initialize default data
async def init_default_data():
    admin = await db.users.find_one({"email": "admin@airbase.mil"}, {"_id": 0})
    if not admin:
        from uuid import uuid4
        admin_id = str(uuid4())
        admin_data = {
            "id": admin_id,
            "email": "admin@airbase.mil",
            "password": hash_password("admin123"),
            "full_name": "System Administrator",
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        await db.users.insert_one(admin_data)
        
        sample_users = [
            {"email": "pilot@airbase.mil", "password": "pilot123", "full_name": "John Pilot", "role": "pilot"},
            {"email": "tech@airbase.mil", "password": "tech123", "full_name": "Mike Technician", "role": "technician"},
            {"email": "commander@airbase.mil", "password": "cmd123", "full_name": "Gen. Commander", "role": "commander"},
            {"email": "ops@airbase.mil", "password": "ops123", "full_name": "Ops Officer", "role": "ops_officer"},
            {"email": "emergency@airbase.mil", "password": "emer123", "full_name": "Emergency Team", "role": "emergency"},
            {"email": "trainee@airbase.mil", "password": "train123", "full_name": "New Trainee", "role": "trainee"},
            {"email": "family@airbase.mil", "password": "family123", "full_name": "Family Member", "role": "family"},
        ]
        
        for user in sample_users:
            user_id = str(uuid4())
            user_data = {
                "id": user_id,
                "email": user["email"],
                "password": hash_password(user["password"]),
                "full_name": user["full_name"],
                "role": user["role"],
                "created_at": datetime.now(timezone.utc).isoformat()
            }
            await db.users.insert_one(user_data)
        
        for i in range(3):
            aircraft_id = str(uuid4())
            await db.aircraft.insert_one({
                "id": aircraft_id,
                "tail_number": f"FA-{100 + i}",
                "aircraft_type": "F-16 Fighting Falcon" if i % 2 == 0 else "F-35 Lightning II",
                "squadron": f"Squadron {i + 1}",
                "base": "Main Air Base",
                "status": "READY",
                "created_at": datetime.now(timezone.utc).isoformat()
            })
        
        docs = [
            {"title": "Pilot Flight Manual", "role_tags": ["pilot", "all"], "content": "Standard flight procedures...", "document_type": "manual"},
            {"title": "Maintenance Guide", "role_tags": ["technician", "all"], "content": "Aircraft maintenance procedures...", "document_type": "manual"},
            {"title": "Emergency Response SOP", "role_tags": ["emergency", "commander", "pilot", "all"], "content": "Emergency response standard operating procedures...", "document_type": "sop"},
            {"title": "Training Manual", "role_tags": ["trainee", "all"], "content": "Basic aviation training content...", "document_type": "training"},
            {"title": "Welfare Guide", "role_tags": ["family", "all"], "content": "Family welfare resources and information...", "document_type": "welfare"},
        ]
        
        for doc in docs:
            doc_id = str(uuid4())
            doc["id"] = doc_id
            doc["created_at"] = datetime.now(timezone.utc).isoformat()
            await db.documents.insert_one(doc)

@app.on_event("startup")
async def startup_event():
    await init_default_data()

# Authentication Routes
@api_router.post("/auth/register", response_model=UserResponse)
async def register(user: UserCreate):
    from uuid import uuid4
    existing = await db.users.find_one({"email": user.email}, {"_id": 0})
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    user_id = str(uuid4())
    user_data = {
        "id": user_id,
        "email": user.email,
        "password": hash_password(user.password),
        "full_name": user.full_name,
        "role": user.role,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.users.insert_one(user_data)
    
    return UserResponse(
        id=user_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        created_at=user_data["created_at"]
    )

@api_router.post("/auth/login")
async def login(credentials: UserLogin):
    user = await db.users.find_one({"email": credentials.email}, {"_id": 0})
    if not user or not verify_password(credentials.password, user["password"]):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    
    token = create_access_token({"sub": user["id"], "role": user["role"]})
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user["id"],
            "email": user["email"],
            "full_name": user["full_name"],
            "role": user["role"]
        }
    }

@api_router.get("/auth/me", response_model=UserResponse)
async def get_me(current_user: dict = Depends(get_current_user)):
    return UserResponse(**current_user)

@api_router.get("/aircraft", response_model=List[AircraftResponse])
async def get_aircraft(current_user: dict = Depends(get_current_user)):
    aircraft_list = await db.aircraft.find({}, {"_id": 0}).to_list(100)
    return aircraft_list

@api_router.post("/aircraft", response_model=AircraftResponse)
async def create_aircraft(aircraft: AircraftCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin", "ops_officer"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    aircraft_id = str(uuid4())
    aircraft_data = {
        "id": aircraft_id,
        **aircraft.model_dump(),
        "status": "READY",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.aircraft.insert_one(aircraft_data)
    return AircraftResponse(**aircraft_data)

@api_router.patch("/aircraft/{aircraft_id}/status")
async def update_aircraft_status(aircraft_id: str, status: str, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin", "technician", "ops_officer"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    result = await db.aircraft.update_one(
        {"id": aircraft_id},
        {"$set": {"status": status}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Aircraft not found")
    return {"message": "Status updated"}

@api_router.get("/maintenance", response_model=List[MaintenanceLogResponse])
async def get_maintenance_logs(current_user: dict = Depends(get_current_user)):
    logs = await db.maintenance_logs.find({}, {"_id": 0}).to_list(100)
    return logs

@api_router.post("/maintenance", response_model=MaintenanceLogResponse)
async def create_maintenance_log(log: MaintenanceLogCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin", "technician"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    log_id = str(uuid4())
    log_data = {
        "id": log_id,
        **log.model_dump(),
        "status": "IN_PROGRESS",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.maintenance_logs.insert_one(log_data)
    
    await db.aircraft.update_one(
        {"id": log.aircraft_id},
        {"$set": {"status": "IN_MAINTENANCE"}}
    )
    
    return MaintenanceLogResponse(**log_data)

@api_router.patch("/maintenance/{log_id}/status")
async def update_maintenance_status(log_id: str, status: str, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin", "technician"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    result = await db.maintenance_logs.update_one(
        {"id": log_id},
        {"$set": {"status": status}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Log not found")
    
    if status == "COMPLETED":
        log = await db.maintenance_logs.find_one({"id": log_id}, {"_id": 0})
        await db.aircraft.update_one(
            {"id": log["aircraft_id"]},
            {"$set": {"status": "READY"}}
        )
    
    return {"message": "Status updated"}

@api_router.get("/missions", response_model=List[MissionResponse])
async def get_missions(current_user: dict = Depends(get_current_user)):
    missions = await db.missions.find({}, {"_id": 0}).to_list(100)
    return missions

@api_router.post("/missions", response_model=MissionResponse)
async def create_mission(mission: MissionCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin", "ops_officer"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    mission_id = str(uuid4())
    mission_data = {
        "id": mission_id,
        **mission.model_dump(),
        "status": "PLANNED",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.missions.insert_one(mission_data)
    return MissionResponse(**mission_data)

@api_router.patch("/missions/{mission_id}/status")
async def update_mission_status(mission_id: str, status: str, current_user: dict = Depends(get_current_user)):
    result = await db.missions.update_one(
        {"id": mission_id},
        {"$set": {"status": status}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Mission not found")
    return {"message": "Status updated"}

@api_router.get("/emergencies", response_model=List[EmergencyResponse])
async def get_emergencies(current_user: dict = Depends(get_current_user)):
    emergencies = await db.emergencies.find({}, {"_id": 0}).to_list(100)
    return emergencies

@api_router.post("/emergencies", response_model=EmergencyResponse)
async def create_emergency(emergency: EmergencyCreate, current_user: dict = Depends(get_current_user)):
    from uuid import uuid4
    emergency_id = str(uuid4())
    emergency_data = {
        "id": emergency_id,
        **emergency.model_dump(),
        "status": "ACTIVE",
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.emergencies.insert_one(emergency_data)
    
    event_id = str(uuid4())
    event_data = {
        "id": event_id,
        "emergency_id": emergency_id,
        "event_type": "CREATED",
        "description": "Emergency reported",
        "user_id": emergency.reporter_id,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.emergency_events.insert_one(event_data)
    
    return EmergencyResponse(**emergency_data)

@api_router.patch("/emergencies/{emergency_id}/status")
async def update_emergency_status(emergency_id: str, status: str, current_user: dict = Depends(get_current_user)):
    result = await db.emergencies.update_one(
        {"id": emergency_id},
        {"$set": {"status": status}}
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Emergency not found")
    
    from uuid import uuid4
    event_id = str(uuid4())
    event_data = {
        "id": event_id,
        "emergency_id": emergency_id,
        "event_type": "STATUS_UPDATE",
        "description": f"Status changed to {status}",
        "user_id": current_user["id"],
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.emergency_events.insert_one(event_data)
    
    return {"message": "Status updated"}

@api_router.get("/emergencies/{emergency_id}/events")
async def get_emergency_events(emergency_id: str, current_user: dict = Depends(get_current_user)):
    events = await db.emergency_events.find({"emergency_id": emergency_id}, {"_id": 0}).to_list(100)
    return events

@api_router.get("/training", response_model=List[TrainingModuleResponse])
async def get_training_modules(current_user: dict = Depends(get_current_user)):
    modules = await db.training_modules.find({}, {"_id": 0}).to_list(100)
    return modules

@api_router.post("/training", response_model=TrainingModuleResponse)
async def create_training_module(module: TrainingModuleCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    module_id = str(uuid4())
    module_data = {
        "id": module_id,
        **module.model_dump(),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.training_modules.insert_one(module_data)
    return TrainingModuleResponse(**module_data)

@api_router.get("/welfare", response_model=List[WelfareResourceResponse])
async def get_welfare_resources(current_user: dict = Depends(get_current_user)):
    resources = await db.welfare_resources.find({}, {"_id": 0}).to_list(100)
    return resources

@api_router.post("/welfare", response_model=WelfareResourceResponse)
async def create_welfare_resource(resource: WelfareResourceCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    resource_id = str(uuid4())
    resource_data = {
        "id": resource_id,
        **resource.model_dump(),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.welfare_resources.insert_one(resource_data)
    return WelfareResourceResponse(**resource_data)

@api_router.post("/documents")
async def create_document(doc: DocumentCreate, current_user: dict = Depends(get_current_user)):
    if current_user["role"] not in ["admin"]:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    from uuid import uuid4
    doc_id = str(uuid4())
    doc_data = {
        "id": doc_id,
        **doc.model_dump(),
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    await db.documents.insert_one(doc_data)
    return {"id": doc_id, "message": "Document created"}

@api_router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest, current_user: dict = Depends(get_current_user)):
    try:
        user_role = current_user["role"]
        
        docs = await db.documents.find({
            "$or": [
                {"role_tags": user_role},
                {"role_tags": "all"}
            ]
        }, {"_id": 0}).to_list(100)
        
        context = f"You are an AI assistant for an aviation base management system. The user is a {user_role}.\n\n"
        context += "Available information from knowledge base:\n"
        for doc in docs:
            context += f"\n{doc['title']}:\n{doc['content']}\n"
        
        session_id = request.session_id or f"{current_user['id']}_{datetime.now(timezone.utc).timestamp()}"
        
        emergent_key = os.environ.get('EMERGENT_LLM_KEY')
        chat_instance = LlmChat(
            api_key=emergent_key,
            session_id=session_id,
            system_message=context
        ).with_model("openai", "gpt-4o-mini")
        
        user_message = UserMessage(text=request.message)
        response = await chat_instance.send_message(user_message)
        
        from uuid import uuid4
        log_id = str(uuid4())
        await db.chat_logs.insert_one({
            "id": log_id,
            "user_id": current_user["id"],
            "session_id": session_id,
            "message": request.message,
            "response": response,
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        
        return ChatResponse(response=response, session_id=session_id)
    except Exception as e:
        logging.error(f"Chat error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Chat error: {str(e)}")

@api_router.get("/weather")
async def get_weather(current_user: dict = Depends(get_current_user)):
    return {
        "temperature": 22,
        "condition": "Clear",
        "wind_speed": 15,
        "wind_direction": "NW",
        "visibility": 10,
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

@api_router.get("/runway-status")
async def get_runway_status(current_user: dict = Depends(get_current_user)):
    return {
        "runway_1": "OPEN",
        "runway_2": "OPEN",
        "updated_at": datetime.now(timezone.utc).isoformat()
    }

@api_router.get("/stats/dashboard")
async def get_dashboard_stats(current_user: dict = Depends(get_current_user)):
    total_aircraft = await db.aircraft.count_documents({})
    ready_aircraft = await db.aircraft.count_documents({"status": "READY"})
    active_missions = await db.missions.count_documents({"status": "PLANNED"})
    active_emergencies = await db.emergencies.count_documents({"status": "ACTIVE"})
    
    return {
        "total_aircraft": total_aircraft,
        "ready_aircraft": ready_aircraft,
        "active_missions": active_missions,
        "active_emergencies": active_emergencies
    }

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
