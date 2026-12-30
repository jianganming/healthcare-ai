from datetime import datetime
from typing import Optional

from sqlalchemy import text
from backend.repositories.hospital import HospitalRepository, row_dict

def get_registration(hr:HospitalRepository, reg_id: int) -> Optional[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text("SELECT * FROM registrations WHERE reg_id = :id"), {"id": reg_id}).fetchone()
    # 查到记录才转为字典，未命中返回 None。
    # 把数据库 Row 转为可序列化字典。
    return row_dict(row) if row else None

def list_queue(
        hr:HospitalRepository,
        department: str = "",
        status: str = "",
        patient_id: Optional[int] = None,
        limit: Optional[int] = None,
) -> list[dict]:
    # limit 为 None 时不截断，保持原全量行为。
    limit_sql = "" if limit is None else " LIMIT :limit_count"
    sql = """
        SELECT * FROM registrations
        WHERE (:department = '' OR department = :department)
          AND (:status = '' OR status = :status)
          AND (:patient_id IS NULL OR patient_id = :patient_id)
        ORDER BY
          CASE priority WHEN '急诊' THEN 1 WHEN '优先' THEN 2 ELSE 3 END,
          reg_date, queue_number
    """ + limit_sql
    # 绑定参数：仅在指定上限时追加计数参数。
    params = {"department": department, "status": status, "patient_id": patient_id}
    if limit is not None:
        params["limit_count"] = limit
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行预先构造的 SQL，并绑定参数值。
        rows = conn.execute(
            text(sql),
            params,
        ).fetchall()
    # 把数据库 Row 转为可序列化字典。
    # 逐条整理查询记录，返回页面可用的数据。
    return [row_dict(row) for row in rows]

def page_registrations(hr:HospitalRepository, keyword: str = "", department: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
    # 构建筛选条件与对应参数。
    where, params = _build_registration_filters(keyword, department, status)
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 查过滤后的总条数、分页数据与全局指标摘要。
        total = _count_registrations(conn, where, params)
        rows = _page_registration_rows(conn, where, params, page, page_size)
        summary = _registration_summary(conn)
    # 组装返回结构。
    return _registration_page_result(rows, total, page, page_size, summary)

# 构建挂号分页的筛选条件与参数，条件与 list_queue 保持一致（列表页不含患者过滤）。
def _build_registration_filters(keyword: str, department: str, status: str) -> tuple:
    # 查询条件与 list_queue 保持一致（列表页不含患者过滤），仅在此处追加分页。
    where = """
                WHERE (:department = '' OR department = :department)
                  AND (:status = '' OR status = :status)
                  AND (:keyword = '' OR patient_name LIKE :like_keyword OR CAST(reg_id AS CHAR) = :keyword OR CAST(queue_number AS CHAR) = :keyword)
            """
    params = {
        "department": department,
        "status": status,
        "keyword": keyword,
        "like_keyword": f"%{keyword}%",
    }
    return where, params

# 查过滤后的总条数，供前端分页显示。
def _count_registrations(conn, where: str, params: dict) -> int:
    return int(conn.execute(text("SELECT COUNT(*) FROM registrations" + where), params).scalar_one())

# 查当前页挂号数据，按状态与优先级排序。
def _page_registration_rows(conn, where: str, params: dict, page: int, page_size: int) -> list:
    return conn.execute(
        text(
            "SELECT * FROM registrations" + where +
            " ORDER BY CASE status WHEN '待叫号' THEN 0 WHEN '就诊中' THEN 1 ELSE 2 END,"
            " CASE priority WHEN '急诊' THEN 1 WHEN '优先' THEN 2 ELSE 3 END, reg_date, queue_number"
            " LIMIT :limit OFFSET :offset"
        ),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()

# 指标卡使用全局聚合，与搜索、筛选条件无关；四条计数合并为一条 SQL 的标量子查询。
def _registration_summary(conn) -> dict:
    row = conn.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM registrations) AS registrations,
          (SELECT COUNT(*) FROM registrations WHERE status = '待叫号') AS waiting,
          (SELECT COUNT(*) FROM registrations WHERE status = '就诊中') AS visiting,
          (SELECT COUNT(*) FROM registrations WHERE status = '已完成') AS completed
    """)).one()
    # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
    return {key: int(value) for key, value in row._mapping.items()}

# 组装分页返回结构。
def _registration_page_result(rows: list, total: int, page: int, page_size: int, summary: dict) -> dict:
    pages = (total + page_size - 1) // page_size
    return {
        "items": [row_dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": summary,
    }

# 按科室与挂号日期生成下一个队列号。
def _next_queue_number(conn, department: str, reg_date: str) -> int:
    # 执行参数化查询，读取当前连接可见的数据。
    return int(conn.execute(text("SELECT COALESCE(MAX(queue_number), 0) + 1 FROM registrations WHERE department = :department AND reg_date = :reg_date"),
                            {"department": department, "reg_date": reg_date}).scalar_one())

# 组装新挂号记录的默认值；校验指定医护人员存在，返回挂号写入值。
def _registration_values(conn, hr:HospitalRepository, data: dict, patient: dict, queue_no: int, today: str) -> dict:
    values = {"patient_id": data["patient_id"], "patient_name": patient["name"],
              "department": data["department"], "symptoms": data.get("symptoms", ""),
              "priority": data.get("priority", "普通"), "status": "待叫号",
              "queue_number": queue_no, "reg_date": today, "doctor_id": data.get("doctor_id")}
    # 此分支拒绝继续处理：指定医护人员不存在。
    # 执行参数化查询，读取当前连接可见的数据。
    if values["doctor_id"] is not None and not conn.execute(text("SELECT 1 FROM staff WHERE id = :id"), {"id": values["doctor_id"]}).first():
        raise ValueError("指定医护人员不存在")
    return values

# 挂号创建后联动患者主档：更新科室并置为候诊中。
def _sync_patient_on_create(conn, patient_id: int, department: str) -> None:
    # 按编号或条件更新记录，参数值与 SQL 分开传入。
    conn.execute(text("UPDATE patients SET department = :department, status = '候诊中' WHERE id = :id"), {"department": department, "id": patient_id})

def create_registration(hr:HospitalRepository, data: dict) -> dict:
        # 按患者编号读取主档。
        patient = hr.get_patient(data["patient_id"])
        # 此分支拒绝继续处理：患者不存在。
        if not patient:
            raise ValueError("患者不存在")
        today = datetime.now().strftime("%Y-%m-%d")
        # 进入资源写入范围，协调同类写入并管理事务。
        with hr.engine.begin() as conn:
            # 生成当日科室内的下一个队列号。
            queue_no = _next_queue_number(conn, data["department"], today)
            # 组装挂号写入值并校验医护存在。
            values = _registration_values(conn, hr, data, patient, queue_no, today)
            # 统一插入并在提交前回读记录。
            result = hr._insert(conn, "registrations", "reg_id", values)
            # 插入挂号后联动患者主档。
            _sync_patient_on_create(conn, data["patient_id"], data["department"])
            return result

# 校验挂号更新的业务规则：记录存在、状态可改、目标状态合法、不允许转科。
def _check_update_rules(hr:HospitalRepository, reg_id: int, data: dict) -> Optional[dict]:
    # 读取指定挂号记录。
    current = hr.get_registration(reg_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not current:
        return None
    # 此分支拒绝继续处理：该挂号已结束，不能继续修改。
    if current["status"] not in {"待叫号", "就诊中"}:
        raise ValueError("该挂号已结束，不能继续修改")
    # 此分支拒绝继续处理：请通过叫号功能接诊；这里只能完成或取消挂号。
    if data.get("status") and data["status"] not in {"已完成", "已取消"}:
        raise ValueError("请通过叫号功能接诊；这里只能完成或取消挂号")
    # 此分支拒绝继续处理：挂号后不能直接转科，请取消后重新挂号。
    if data.get("department") and data["department"] != current["department"]:
        raise ValueError("挂号后不能直接转科，请取消后重新挂号")
    return current

# 构建挂号更新的 SQL 与参数，并核对字段存在性与长度。
def _build_registration_update(hr:HospitalRepository, reg_id: int, data: dict) -> Optional[tuple]:
    # 逐个检查输入字段的存在性与长度。
    values = {k: v for k, v in data.items() if k in {"department", "symptoms", "priority", "status"} and v is not None}
    # 没有有效修改字段时直接返回当前记录。
    if not values:
        return None
    values["reg_id"] = reg_id
    # 按同一字段顺序生成列名与参数占位符。
    assignments = ", ".join(f"`{key}` = :{key}" for key in values if key != "reg_id")
    # 核对字段是否存在及长度是否超限。
    # 逐项组织允许更新的列及参数。
    hr._checked_values( "registrations", {k: v for k, v in values.items() if k != "reg_id"})
    return assignments, values

# 挂号结束或取消后联动患者主档；没有其他活动挂号时才更新，避免覆盖另一次就诊。
def _sync_patient_on_finish(conn, current: dict, data: dict) -> None:
    # 挂号结束或取消后，再判断患者是否还有其他活动挂号。
    if data.get("status") in {"已完成", "已取消"}:
        # 执行参数化查询，读取当前连接可见的数据。
        other = conn.execute(
            text("SELECT COUNT(*) FROM registrations WHERE patient_id = :pid AND status IN ('待叫号', '就诊中')"),
            {"pid": current["patient_id"]}).scalar_one()
        # 没有其他活动挂号时才联动主档状态，避免覆盖另一次就诊。
        if not other:
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            # 区分接诊完成与取消挂号对应的患者状态。
            conn.execute(
                text("UPDATE patients SET status = :status WHERE id = :pid AND status IN ('候诊中', '就诊中')"),
                {"status": "已接诊" if data["status"] == "已完成" else "待就诊", "pid": current["patient_id"]})

def update_registration(hr:HospitalRepository, reg_id: int, data: dict) -> Optional[dict]:
    # 校验业务规则，返回待更新的挂号记录。
    current = _check_update_rules(hr, reg_id, data)
    if not current:
        return None
    # 构建更新 SQL，没有有效修改字段时直接返回当前记录。
    built = _build_registration_update(hr, reg_id, data)
    if not built:
        # 读取指定挂号记录。
        return current
    assignments, values = built
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        result = conn.execute(text(f"UPDATE registrations SET {assignments} WHERE reg_id = :reg_id"), values)
        # 挂号结束后联动患者主档状态。
        _sync_patient_on_finish(conn, current, data)
    # 只有数据库确实影响记录时才继续后续更新。
    # 读取指定挂号记录。
    return hr.get_registration(reg_id) if result.rowcount else None

def call_next(hr:HospitalRepository, department: str = "") -> Optional[dict]:
        # 用 SQL 排序规则直接取待叫号队列第一条，避免全表拉取；排序与 list_queue 保持一致。
        sql = """
            SELECT * FROM registrations
            WHERE (:department = '' OR department = :department)
              AND status = '待叫号'
            ORDER BY
              CASE priority WHEN '急诊' THEN 1 WHEN '优先' THEN 2 ELSE 3 END,
              reg_date, queue_number
            LIMIT 1
        """
        # 从连接池借用连接，退出范围后归还。
        with hr.engine.connect() as conn:
            # 执行预先构造的 SQL，并绑定参数值。
            item = conn.execute(text(sql), {"department": department}).fetchone()
        # 没有待叫号记录时返回空结果，由服务层给出提示。
        if not item:
            return None
        # 在同一事务内执行写入，异常时回滚。
        with hr.engine.begin() as conn:
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            conn.execute(
                text("UPDATE registrations SET status = '就诊中' WHERE reg_id = :id"),
                {"id": item["reg_id"]},
            )
            # 按编号或条件更新记录，参数值与 SQL 分开传入。
            conn.execute(
                text("UPDATE patients SET status = '就诊中' WHERE id = :id"),
                {"id": item["patient_id"]},
            )
        # 读取指定挂号记录。
        return hr.get_registration(item["reg_id"])