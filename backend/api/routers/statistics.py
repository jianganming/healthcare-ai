from fastapi import APIRouter, Depends, HTTPException
from ...repositories.hospital import HospitalRepository
from ..deps import get_repository
from ..response import ok

router = APIRouter(prefix="/api/statistics", tags=["统计分析"])

# 各模块指标卡的展示顺序，前端按键取值时使用。
_MODULE_KEYS = {
    "patients": ["全部患者", "涉及科室", "候诊人数", "住院人数"],
    "staff": ["全部医护", "涉及科室", "医生", "护士"],
    "queue": ["全部挂号", "待叫号", "就诊中", "已完成"],
    "records": ["全部病历", "涉及患者", "接诊医生", "已填写诊断"],
    "orders": ["全部医嘱", "待审核", "待执行", "已执行"],
}

# 依赖参数由 FastAPI 注入；返回值交给响应序列化处理。
def _group(items: list[dict], field: str = "department") -> list[dict]:
    values: dict[str, int] = {}
    # 逐项统计或渲染当前业务列表。
    for item in items:
        key = item.get(field) or "未分类"
        values[key] = values.get(key, 0) + 1
    # 逐项组织允许更新的列及参数。
    return [{"name": key, "value": value} for key, value in values.items()]


def _sample(rows: list[dict], columns: list[str], limit: int = 10) -> list[dict]:
    # 从全量记录中截取明细弹窗使用的样例行，仅保留指定列。
    return [{name: row.get(name) for name in columns} for row in rows[:limit]]


def _metric(rows: list[dict], value: int, group_field: str, columns: list[str]) -> dict:
    # 组装单个指标的明细：分布统计 + 样例记录。
    return {"value": value, "distribution": _group(rows, group_field), "samples": _sample(rows, columns)}


def _count(rows: list[dict], *columns: str) -> int:
    # 按指定列组合去重计数，用于统计涉及的患者、科室、医生数量。
    return len({tuple(row.get(c) for c in columns) for row in rows if all(row.get(c) for c in columns)})


def _overview_data(repository: HospitalRepository) -> dict:
    # 汇总概览页所需的四路数据源：总量、患者分布、候诊队列、医嘱状态。
    summary = repository.dashboard_summary()
    return {
        "summary": summary,
        "patients": repository.patient_stats(),
        "queue_by_department": _group(repository.list_queue()),
        "orders_by_status": _group(repository.list_orders(), "status"),
    }


def _patient_metrics(rows: list[dict]) -> dict:
    # 患者模块指标：全部、涉及科室、候诊、住院。
    waiting = [r for r in rows if r.get("status") == "候诊中"]
    admitted = [r for r in rows if r.get("status") == "住院中"]
    metrics = {
        "全部患者": _metric(rows, len(rows), "department", ["id", "name", "gender", "age", "department", "status"]),
        "涉及科室": _metric(rows, _count(rows, "department"), "department", ["id", "name", "department", "status"]),
        "候诊人数": _metric(waiting, len(waiting), "department", ["id", "name", "department", "status"]),
        "住院人数": _metric(admitted, len(admitted), "department", ["id", "name", "department", "status"]),
    }
    return metrics


def _staff_metrics(rows: list[dict]) -> dict:
    # 医护模块指标：全部、涉及科室、医生、护士。
    doctors = [r for r in rows if r.get("type") == "医生"]
    nurses = [r for r in rows if r.get("type") == "护士"]
    metrics = {
        "全部医护": _metric(rows, len(rows), "department", ["id", "name", "department", "type", "title"]),
        "涉及科室": _metric(rows, _count(rows, "department"), "department", ["id", "name", "department", "type"]),
        "医生": _metric(doctors, len(doctors), "department", ["id", "name", "department", "title"]),
        "护士": _metric(nurses, len(nurses), "department", ["id", "name", "department", "title"]),
    }
    return metrics


def _registration_metrics(rows: list[dict]) -> dict:
    # 挂号排队模块指标：全部、待叫号、就诊中、已完成。
    pending = [r for r in rows if r.get("status") == "待叫号"]
    in_visit = [r for r in rows if r.get("status") == "就诊中"]
    finished = [r for r in rows if r.get("status") == "已完成"]
    metrics = {
        "全部挂号": _metric(rows, len(rows), "status", ["reg_id", "queue_number", "patient_name", "department", "status", "reg_date"]),
        "待叫号": _metric(pending, len(pending), "department", ["reg_id", "queue_number", "patient_name", "department", "priority"]),
        "就诊中": _metric(in_visit, len(in_visit), "department", ["reg_id", "patient_name", "department", "reg_date"]),
        "已完成": _metric(finished, len(finished), "department", ["reg_id", "patient_name", "department", "reg_date"]),
    }
    return metrics


def _record_metrics(rows: list[dict]) -> dict:
    # 病历模块指标：全部、涉及患者、接诊医生、已填写诊断。
    diagnosed = [r for r in rows if (r.get("diagnosis") or "").strip()]
    metrics = {
        "全部病历": _metric(rows, len(rows), "doctor", ["record_id", "patient_name", "diagnosis", "doctor", "visit_date"]),
        "涉及患者": _metric(rows, _count(rows, "patient_id"), "patient_name", ["record_id", "patient_name", "diagnosis", "visit_date"]),
        "接诊医生": _metric(rows, _count(rows, "doctor"), "doctor", ["record_id", "patient_name", "doctor", "visit_date"]),
        "已填写诊断": _metric(diagnosed, len(diagnosed), "doctor", ["record_id", "patient_name", "diagnosis", "doctor"]),
    }
    return metrics


def _order_metrics(rows: list[dict]) -> dict:
    # 医嘱模块指标：全部、待审核、待执行、已执行。
    reviewing = [r for r in rows if r.get("status") == "待审核"]
    approved = [r for r in rows if r.get("status") == "已审核"]
    executed = [r for r in rows if r.get("status") == "已执行"]
    metrics = {
        "全部医嘱": _metric(rows, len(rows), "status", ["order_id", "patient_name", "order_type", "content", "doctor", "status"]),
        "待审核": _metric(reviewing, len(reviewing), "order_type", ["order_id", "patient_name", "content", "doctor"]),
        "待执行": _metric(approved, len(approved), "order_type", ["order_id", "patient_name", "content", "doctor"]),
        "已执行": _metric(executed, len(executed), "order_type", ["order_id", "patient_name", "content", "doctor"]),
    }
    return metrics


def _ward_metrics(rows: list[dict]) -> dict:
    # 病区床位模块指标：病区数量、总床位、空闲床位、住院人数。
    flat = [{"ward": w.get("name"), "department": w.get("department"), **bed, "patient_name": bed.get("patient_name") } for w in rows for bed in w.get("beds", [])]
    free_beds = [b for b in flat if b.get("status") == "available"]
    occupied_beds = [b for b in flat if b.get("status") == "occupied"]
    metrics = {
        "病区数量": _metric(rows, len(rows), "department", ["ward_id", "name", "department", "capacity", "occupied", "available"]),
        "总床位": _metric(flat, len(flat), "ward", ["bed_no", "ward", "department", "patient_name"]),
        "空闲床位": _metric(free_beds, len(free_beds), "ward", ["bed_no", "ward", "department"]),
        "住院人数": _metric(occupied_beds, len(occupied_beds), "ward", ["bed_no", "ward", "patient_name"]),
    }
    return metrics


def _user_metrics(rows: list[dict]) -> dict:
    # 系统账号模块指标：全部账号与各角色数量。
    admins = [r for r in rows if r.get("role") == "admin"]
    doctors = [r for r in rows if r.get("role") == "doctor"]
    nurses = [r for r in rows if r.get("role") == "nurse"]
    metrics = {
        "全部账号": _metric(rows, len(rows), "role", ["user_id", "username", "name", "role"]),
        "管理员": _metric(admins, len(admins), "role", ["user_id", "username", "name"]),
        "医生账号": _metric(doctors, len(doctors), "role", ["user_id", "username", "name"]),
        "护士账号": _metric(nurses, len(nurses), "role", ["user_id", "username", "name"]),
    }
    return metrics


# 各模块对应的统计函数，路由函数按模块名分发。
_MODULE_METRICS = {
    "patients": (_patient_metrics, "list_patients"),
    "staff": (_staff_metrics, "list_staff"),
    "registration": (_registration_metrics, "list_queue"),
    "records": (_record_metrics, "list_records"),
    "orders": (_order_metrics, "list_orders"),
    "wards": (_ward_metrics, "list_wards"),
    "users": (_user_metrics, "list_users"),
}


@router.get("/overview")
def overview(repository: HospitalRepository = Depends(get_repository)):
    return ok(_overview_data(repository))


@router.get("/detail/{module}")
def module_detail(module: str, repository: HospitalRepository = Depends(get_repository)):
    # 指标卡明细：每个指标给出分布与样例记录，前端点击统计区域时读取。
    if module == "queue":
        module = "registration"
    builder = _MODULE_METRICS.get(module)
    if builder is None:
        raise HTTPException(status_code=404, detail="不支持的统计模块")
    build_metrics, list_method = builder
    # 全量读取对应仓储数据后交给模块专属统计函数计算。
    metrics = build_metrics(getattr(repository, list_method)())
    # 未在明细映射中的指标项以空明细补齐，保证前端按键取值不缺项。
    return ok({"module": module, "metrics": {name: metrics.get(name, {"value": 0, "distribution": [], "samples": []}) for name in _MODULE_KEYS.get(module, [])} or metrics})
