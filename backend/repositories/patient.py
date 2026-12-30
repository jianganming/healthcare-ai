# from datetime import datetime  # 未使用
from typing import Optional  # Any、Literal 未使用，已注释掉

from sqlalchemy import text  # Integer、inspect 未使用，已注释掉
from backend.repositories.hospital import HospitalRepository,row_dict


def get_patient(hr:HospitalRepository, patient_id: int) -> Optional[dict]:
    with hr.engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM patients WHERE id = :patient_id"),
            {"patient_id": patient_id}
        ).fetchone()
        return row_dict(row) if row else None

def list_patients(hr:HospitalRepository, keyword: str = "", department: str = "", status: str = "") -> list[dict]:
     sql = """
                SELECT id, name, gender, age, department, status
                FROM patients
                WHERE (:keyword = '' OR name LIKE :like_keyword OR CAST(id AS CHAR) = :keyword)
                  AND (:department = '' OR department = :department)
                  AND (:status = '' OR status = :status)
                ORDER BY id DESC
            """
     # 从连接池借用连接，退出范围后归还。
     with hr.engine.connect() as conn:
         # 执行预先构造的 SQL，并绑定参数值。
         rows = conn.execute(
             text(sql),
             {
                 "keyword": keyword,
                 "like_keyword": f"%{keyword}%",
                 "department": department,
                 "status": status,
             },
         ).fetchall()
     # 把数据库 Row 转为可序列化字典。
     # 逐条整理查询记录，返回页面可用的数据。
     return [row_dict(row) for row in rows]

def page_patients(hr:HospitalRepository, keyword: str = "", department: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
    # 构建筛选条件与对应参数。
    where, params = _build_patient_filters(keyword, department, status)
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 查过滤后的总条数、分页数据与全局指标摘要。
        total = _count_patients(conn, where, params)
        rows = _page_patient_rows(conn, where, params, page, page_size)
        summary = _patient_summary(conn)
    # 组装返回结构。
    return _patient_page_result(rows, total, page, page_size, summary)

# 构建患者分页的筛选条件与参数，条件与 list_patients 保持一致，仅在此处追加分页。
def _build_patient_filters(keyword: str, department: str, status: str) -> tuple:
    where = """
                WHERE (:keyword = '' OR name LIKE :like_keyword OR CAST(id AS CHAR) = :keyword)
                  AND (:department = '' OR department = :department)
                  AND (:status = '' OR status = :status)
            """
    params = {
        "keyword": keyword,
        "like_keyword": f"%{keyword}%",
        "department": department,
        "status": status,
    }
    return where, params

# 查过滤后的总条数，供前端分页显示。
def _count_patients(conn, where: str, params: dict) -> int:
    return int(conn.execute(text("SELECT COUNT(*) FROM patients" + where), params).scalar_one())

# 查当前页患者数据。
def _page_patient_rows(conn, where: str, params: dict, page: int, page_size: int) -> list:
    return conn.execute(
        text("SELECT id, name, gender, age, department, status FROM patients" + where + " ORDER BY id DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()

# 指标卡使用全局聚合，与搜索、筛选条件无关；四条计数合并为一条 SQL 的标量子查询。
def _patient_summary(conn) -> dict:
    row = conn.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM patients) AS patients,
          (SELECT COUNT(DISTINCT department) FROM patients) AS departments,
          (SELECT COUNT(*) FROM patients WHERE status = '候诊中') AS waiting,
          (SELECT COUNT(*) FROM patients WHERE status = '住院中') AS inpatients
    """)).one()
    # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
    return {key: int(value) for key, value in row._mapping.items()}

# 组装分页返回结构。
def _patient_page_result(rows: list, total: int, page: int, page_size: int, summary: dict) -> dict:
    pages = (total + page_size - 1) // page_size
    return {
        "items": [row_dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": summary,
    }

def create_patient(hr:HospitalRepository, data: dict) -> dict:
    # 用默认值补齐新患者可选字段。
    values = {key: data.get(key, default) for key, default in {
        "name": "", "gender": "未说明", "age": 0, "department": "待分诊",
        "status": "待就诊", "phone": None, "id_card": None}.items()}
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 统一插入并在提交前回读记录。
        return hr._insert(conn, "patients", "id", values)

def delete_patient(hr:HospitalRepository, patient_id: int) -> bool:
    with hr.engine.begin() as conn:
        result = conn.execute(
            text("DELETE FROM patients WHERE id = :patient_id and department='待分诊' and status='待就诊'"),
            {"patient_id": patient_id},
        )
        return result.rowcount > 0

def patient_stats(hr:HospitalRepository) -> dict:
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        rows = conn.execute(
            text("SELECT department, COUNT(*) AS total FROM patients GROUP BY department")
        ).fetchall()
    # 读取指定业务表的记录总数。
    # 把数据库 Row 转为可序列化字典。
    # 逐条整理查询记录，返回页面可用的数据。
    return {"total": hr._count("patients"), "by_department": [row_dict(row) for row in rows]}
