from fastapi import APIRouter, Depends
from ...services.hospital_service import HospitalService
from ..deps import get_hospital_service
from ..response import ok

router = APIRouter(prefix="/api/dashboard", tags=["工作台"])

@router.get("/summary")
def summary(service: HospitalService = Depends(get_hospital_service)):
    # 用统一成功响应包装业务数据。
    # 组合工作台统计、候诊和床位信息。
    return ok(service.dashboard())