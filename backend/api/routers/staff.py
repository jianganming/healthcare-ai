from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from ...models.schemas import StaffCreate, StaffUpdate, StaffPageQuery
from ...repositories.hospital import HospitalRepository
from ..deps import get_repository
from ..response import ok

router = APIRouter(prefix="/api/staff", tags=["医护人员"])

@router.get("")
def list_staff(
    query: Annotated[StaffPageQuery, Query()],
    repository: HospitalRepository = Depends(get_repository),
):
    # 用统一成功响应包装业务数据。
    # 按科室或关键字分页查询医护资料。
    return ok(repository.page_staff(query.keyword, query.department, query.page, query.page_size))

@router.get("/doctors")
def list_doctors(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 读取医生名录，供病历、医嘱等模块的接诊医生下拉选择。
    return ok(repository.list_doctors())

@router.post("")
def create_staff(payload: StaffCreate, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 新增医护资料并回读。
    # 把请求模型转为业务层字典。
    return ok(repository.create_staff(payload.model_dump()), "医护人员已创建")

@router.get("/{staff_id}")
def get_staff(staff_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 按编号读取医护资料。
    item = repository.get_staff(staff_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医护人员不存在")
    # 用统一成功响应包装业务数据。
    return ok(item)

@router.put("/{staff_id}")
def update_staff(staff_id: int, payload: StaffUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 更新指定医护资料。
    # 仅提取请求实际提交的字段，避免默认值覆盖原记录。
    item = repository.update_staff(staff_id, payload.model_dump(exclude_unset=True))
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医护人员不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "医护人员信息已更新")

@router.delete("/{staff_id}")
def delete_staff(staff_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 删除方法返回未找到记录时，接口返回 404。
    # 检查关联记录后删除医护资料。
    if not repository.delete_staff(staff_id):
        raise HTTPException(status_code=404, detail="医护人员不存在")
    # 用统一成功响应包装业务数据。
    return ok(None, "医护人员已删除")