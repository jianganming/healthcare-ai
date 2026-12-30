from fastapi import APIRouter, Depends
from backend.repositories.hospital import HospitalRepository
from backend.api.deps import get_repository
from backend.api.response import ok
from datetime import datetime
import os
import time

router = APIRouter(prefix="/api/monitor", tags=["系统监控"])

# 健康检查结果的进程内缓存：/runtime 被前端轮询，
# 给 repository.health() 加 2 秒 TTL，避免每次请求都做两次数据库网络往返。
_HEALTH_TTL_SECONDS = 2
_health_cache = {"timestamp": 0.0, "result": None}


def _health_with_cache(repository: HospitalRepository) -> dict:
    # 未过期时直接返回上一次结果，未命中或已过期才重新检查。
    now = time.monotonic()
    if _health_cache["result"] is not None and now - _health_cache["timestamp"] < _HEALTH_TTL_SECONDS:
        return _health_cache["result"]
    # 汇总两个数据库各自的健康状态，检查逻辑保持 repository.health() 原样。
    result = repository.health()
    _health_cache["timestamp"] = now
    _health_cache["result"] = result
    return result


@router.get("/health")
def health(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 汇总两个数据库各自的健康状态。
    return ok(_health_with_cache(repository))

@router.get("/department")
def department():
    data = ["心内科","内科","外科","全科医学科","急诊科","妇科","儿科","待分诊"]
    return ok(data)

@router.get("/status")
def status():
    data = ["已接诊","待就诊","已出院","就诊中","候诊中","住院中","已完成","已取消","待叫号","待审核", "已审核", "已驳回", "已执行"]
    return ok(data)


@router.get("/runtime")
def runtime(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 汇总两个数据库各自的健康状态。
    return ok(
        {
            "time": datetime.now().isoformat(timespec="seconds"),
            "python": os.sys.version.split()[0],
            "pid": os.getpid(),
            "database": _health_with_cache(repository),
        }
    )


@router.get("/audits")
def audits(limit: int = 50, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 读取最近的审计日志。
    return ok(repository.list_audits(max(1, min(limit, 200))))


@router.get("/tasks")
def tasks(status: str = "", repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 按状态读取任务列表。
    return ok(repository.list_tasks(status))