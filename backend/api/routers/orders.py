from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Query
from ...models.schemas import OrderCreate, OrderStatusUpdate,OrderUpdate, OrderPageQuery
from ...repositories.hospital import HospitalRepository
from ...services.hospital_service import HospitalService
from ..deps import get_hospital_service, get_repository
from ..response import ok

router = APIRouter(prefix="/api/orders", tags=["医嘱管理"])

@router.get("")
def list_orders(
    query: Annotated[OrderPageQuery, Query()],
    repository: HospitalRepository = Depends(get_repository),
):
    # 用统一成功响应包装业务数据。
    # 按状态或关键字分页查询医嘱列表。
    return ok(repository.page_orders(query.keyword, query.status, query.page, query.page_size))

@router.post("")
def create_order(payload: OrderCreate, service: HospitalService = Depends(get_hospital_service)):
    try:
        # 用统一成功响应包装业务数据。
        # 创建待审核医嘱。
        # 把请求模型转为业务层字典。
        return ok(service.create_order(payload.model_dump()), "医嘱创建成功")
    # 把业务校验失败转换成明确的 HTTP 错误，供页面就地提示。
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("/{order_id}")
def get_order(order_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 读取数据库中的医嘱原文与当前状态。
    item = repository.get_order(order_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    return ok(item)

@router.patch("/{order_id}/status")
def update_order_status(order_id: int, payload: OrderStatusUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 按允许的状态转换更新医嘱。
    item = repository.update_order_status(order_id, payload.status)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "医嘱状态已更新")

@router.post("/{order_id}/execute")
def execute_order(order_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 按允许的状态转换更新医嘱。
    item = repository.update_order_status(order_id, "已执行")
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "医嘱已执行")

@router.post("/{order_id}/cancel")
def cancel_order(order_id: int, repository: HospitalRepository = Depends(get_repository)):
    # 按允许的状态转换更新医嘱。
    item = repository.update_order_status(order_id, "已取消")
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "医嘱已取消")

@router.put("/{order_id}")
def edit_order(order_id: int, payload: OrderUpdate, repository: HospitalRepository = Depends(get_repository)):
    # 编辑待审核医嘱的类型、正文和医生。
    # 把请求模型转为业务层字典。
    item = repository.edit_order(order_id, payload.model_dump())
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not item:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    return ok(item, "医嘱已更新")