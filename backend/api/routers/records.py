from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from ...models.schemas import RecordCreate, RecordUpdate, RecordPageQuery
from ...repositories.hospital import HospitalRepository
from ...services.hospital_service import HospitalService
from ..deps import get_hospital_service, get_repository
from ..response import ok

router = APIRouter(prefix="/api/records", tags=["病历管理"])

@router.get("")
def list_records(
    query: Annotated[RecordPageQuery, Query()],
    repository: HospitalRepository = Depends(get_repository),
):
    # 用统一成功响应包装业务数据。
    # 按关键字分页查询病历列表。
    return ok(repository.page_records(query.keyword, query.page, query.page_size))

@router.post("")
def create_record(payload: RecordCreate, service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 保存病历并处理接诊状态。
        # 把请求模型转为业务层字典。
        return ok(service.create_record(payload.model_dump()), "病历保存成功")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("/{record_id}")
def get_record(record_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 读取指定病历。
    item = repository.get_record(record_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="病历不存在")
    # 用统一成功响应包装业务数据。
    return ok(item)

@router.put("/{record_id}")
def update_record(record_id: int, payload: RecordUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 局部更新已有病历。
    # 仅提取请求实际提交的字段，避免默认值覆盖原记录。
    item = repository.update_record(record_id, payload.model_dump(exclude_unset=True))
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="病历不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "病历已更新")