from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from ...models.schemas import RegistrationCreate, RegistrationUpdate, RegistrationPageQuery
from ...repositories.hospital import HospitalRepository
from ...services.hospital_service import HospitalService
from ..deps import get_hospital_service, get_repository
from ..response import ok

router = APIRouter(tags=["挂号分诊"])

@router.get("/api/registrations")
def list_registrations(
    query: Annotated[RegistrationPageQuery, Query()],
    repository: HospitalRepository = Depends(get_repository),
):
    # 用统一成功响应包装业务数据。
    # 按科室、状态或关键字分页查询队列。
    return ok(repository.page_registrations(query.keyword, query.department, query.status, query.page, query.page_size))

@router.post("/api/registrations")
def create_registration(payload: RegistrationCreate, service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 保存挂号并联动患者状态。
        # 把请求模型转为业务层字典。
        return ok(service.create_registration(payload.model_dump()), "挂号成功")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.put("/api/registrations/{reg_id}")
def update_registration(reg_id: int, payload: RegistrationUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 更新挂号记录并处理结束后的患者状态。
    # 仅提取请求实际提交的字段，避免默认值覆盖原记录。
    item = repository.update_registration(reg_id, payload.model_dump(exclude_unset=True))
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="挂号记录不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "挂号记录已更新")

@router.delete("/api/registrations/{reg_id}")
def delete_registration(reg_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 删除方法返回未找到记录时，接口返回 404。
    # 删除指定挂号记录。
    if not repository.delete_registration(reg_id):
        raise HTTPException(status_code=404, detail="挂号记录不存在")
    # 用统一成功响应包装业务数据。
    return ok(None, "挂号记录已取消")

@router.post("/api/queue/call")
def call_queue(department: str = "", service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 选取队列下一人并更新接诊状态。
        return ok(service.call_next(department), "已叫号")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc