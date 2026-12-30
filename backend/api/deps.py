from fastapi import Request
from backend.repositories.hospital import HospitalRepository
from backend.services.hospital_service import HospitalService
from backend.services.ai_service import MedicalAIService

def get_repository(request: Request) -> HospitalRepository:
    return request.app.state.repository

def get_hospital_service(request: Request) -> HospitalService:
    return request.app.state.hospital_service

def get_ai_service(request: Request) -> MedicalAIService:
    return request.app.state.medical_aIService
