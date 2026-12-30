from fastapi import APIRouter, Depends, HTTPException
from ...models.schemas import WardAction, WardCreate
from ...repositories.hospital import HospitalRepository
from ...services.hospital_service import HospitalService
from ..deps import get_hospital_service, get_repository
from ..response import ok

router = APIRouter(prefix="/api/wards", tags=["病区床位"])

@router.get("")
def list_wards(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 读取病区并计算空床数和占用数。
    return ok(repository.list_wards())

# 依赖参数由 FastAPI 注入；返回值交给响应序列化处理。
@router.post("")
def create_ward(payload: WardCreate, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 创建病区及初始空床数组。
    # 把请求模型转为业务层字典。
    return ok(repository.create_ward(payload.model_dump()), "病区已创建")

# 依赖参数由 FastAPI 注入；返回值交给响应序列化处理。
@router.post("/{ward_id}/occupy")
def occupy_ward(ward_id: int, payload: WardAction, service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 选择空床、记录入住并更新患者状态。
        return ok(service.occupy_bed(ward_id, payload.patient_id, payload.bed_no), "患者已安排床位")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

# 依赖参数由 FastAPI 注入；返回值交给响应序列化处理。
@router.post("/{ward_id}/release")
def release_ward(ward_id: int, payload: WardAction, service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 释放患者床位并记录出院状态。
        return ok(service.release_bed(ward_id, payload.patient_id), "床位已释放")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.put("/{ward_id}")
def edit_ward(ward_id: int, payload: WardCreate, repository: HospitalRepository = Depends(get_repository)):
    # 修改病区信息并校验容量调整。
    # 把请求模型转为业务层字典。
    item = repository.edit_ward(ward_id, payload.model_dump())
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="病区不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "病区已更新")

@router.delete("/{ward_id}")
def delete_ward(ward_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 删除方法返回未找到记录时，接口返回 404。
    # 检查占用情况后删除病区。
    if not repository.delete_ward(ward_id):
        raise HTTPException(status_code=404, detail="病区不存在")
    # 用统一成功响应包装业务数据。
    return ok(None, "病区已删除")