from typing import Optional, Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from ...models.schemas import PatientCreate, PatientUpdate, PatientPageQuery
from ...repositories.hospital import HospitalRepository
from ..deps import get_repository
from ..response import ok

router = APIRouter(prefix="/api/patients", tags=["患者管理"])

@router.get("")
def list_patients(
    query: Annotated[PatientPageQuery, Query()],
    repository: HospitalRepository = Depends(get_repository),
):
    # 用统一成功响应包装业务数据。
    # 按查询条件与页码分页读取患者主档，减少全表传输。
    return ok(repository.page_patients(query.keyword, query.department, query.status, query.page, query.page_size))

@router.get("/stats")
def stats(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 按患者科室聚合人数。
    return ok(repository.patient_stats())

@router.post("")
def create_patient(payload: PatientCreate, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 保存患者主档并返回落库结果。
    # 把请求模型转为业务层字典。
    return ok(repository.create_patient(payload.model_dump()), "患者建档成功")

@router.get("/{patient_id}/profile")
def get_patient(patient_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 按患者编号读取主档。
    patient = repository.get_patient(patient_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not patient:
        raise HTTPException(status_code=404, detail="患者不存在")
    # 用统一成功响应包装业务数据。
    return ok(patient)

@router.get("/{patient_id}")
def get_patient_edit(patient_id: int, repository: HospitalRepository = Depends(get_repository)):
    return get_patient(patient_id,repository)

@router.put("/{patient_id}")
def update_patient(patient_id: int, payload: PatientUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 局部更新患者字段，未提交字段保留。
    # 仅提取请求实际提交的字段，避免默认值覆盖原记录。
    patient = repository.update_patient(patient_id, payload.model_dump(exclude_unset=True))
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not patient:
        raise HTTPException(status_code=404, detail="患者不存在")
    # 用统一成功响应包装业务数据。
    return ok(patient, "患者信息已更新")

@router.delete("/{patient_id}")
def delete_patient(patient_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 删除方法返回未找到记录时，接口返回 404。
    # 检查业务关联后删除患者。
    if not repository.delete_patient(patient_id):
        raise HTTPException(status_code=404, detail="此患者不能删除或者不存在")
    # 用统一成功响应包装业务数据。
    return ok(None, "患者已删除")