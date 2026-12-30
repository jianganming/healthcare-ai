from datetime import datetime
from typing import Optional  # Any、Literal 未使用，已注释掉

from sqlalchemy import text  # Integer、inspect 未使用，已注释掉
from backend.repositories.hospital import HospitalRepository,row_dict

# 新增完成后需要读取实际保存结果。
def get_record(hr:HospitalRepository, record_id: int) -> Optional[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text("SELECT * FROM medical_records WHERE record_id = :id"), {"id": record_id}).fetchone()
    # 查到记录才转为字典，未命中返回 None。
    # 把数据库 Row 转为可序列化字典。
    return row_dict(row) if row else None

# patient_id 为空查询全部；统计与列表调用方不使用长文本列 medications/examinations/treatment，显式列清单避免全量 TEXT 拉取。
def list_records(hr:HospitalRepository, patient_id: Optional[int] = None) -> list[dict]:
    sql = """
        SELECT record_id, patient_id, patient_name, diagnosis, doctor, visit_date
        FROM medical_records
        WHERE (:patient_id IS NULL OR patient_id = :patient_id)
        ORDER BY record_id DESC
    """
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行预先构造的 SQL，并绑定参数值。
        rows = conn.execute(text(sql), {"patient_id": patient_id}).fetchall()
    # 把数据库 Row 转为可序列化字典。
    # 逐条整理查询记录，返回页面可用的数据。
    return [row_dict(row) for row in rows]

def page_records(hr:HospitalRepository, keyword: str = "", page: int = 1, page_size: int = 10) -> dict:
    # 构建筛选条件与对应参数。
    where, params = _build_record_filters(keyword)
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 查过滤后的总条数、分页数据与全局指标摘要。
        total = _count_records(conn, where, params)
        rows = _page_record_rows(conn, where, params, page, page_size)
        summary = _record_summary(conn)
    # 组装返回结构。
    return _record_page_result(rows, total, page, page_size, summary)

# 构建病历分页的筛选条件与参数：列表页不按患者过滤，仅按关键字检索病历正文、医生与患者姓名。
def _build_record_filters(keyword: str) -> tuple:
    where = """
                WHERE (:keyword = '' OR patient_name LIKE :like_keyword OR doctor LIKE :like_keyword OR diagnosis LIKE :like_keyword OR CAST(record_id AS CHAR) = :keyword)
            """
    params = {
        "keyword": keyword,
        "like_keyword": f"%{keyword}%",
    }
    return where, params

# 查过滤后的总条数，供前端分页显示。
def _count_records(conn, where: str, params: dict) -> int:
    return int(conn.execute(text("SELECT COUNT(*) FROM medical_records" + where), params).scalar_one())

# 查当前页病历数据。
def _page_record_rows(conn, where: str, params: dict, page: int, page_size: int) -> list:
    return conn.execute(
        text("SELECT * FROM medical_records" + where + " ORDER BY record_id DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()

# 指标卡使用全局聚合，与搜索、筛选条件无关；四条计数合并为一条 SQL 的标量子查询。
def _record_summary(conn) -> dict:
    row = conn.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM medical_records) AS records,
          (SELECT COUNT(DISTINCT patient_id) FROM medical_records) AS patients,
          (SELECT COUNT(DISTINCT doctor) FROM medical_records) AS doctors,
          (SELECT COUNT(*) FROM medical_records WHERE diagnosis IS NOT NULL AND diagnosis <> '') AS diagnosed
    """)).one()
    # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
    return {key: int(value) for key, value in row._mapping.items()}

# 组装分页返回结构。
def _record_page_result(rows: list, total: int, page: int, page_size: int, summary: dict) -> dict:
    pages = (total + page_size - 1) // page_size
    return {
        "items": [row_dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": summary,
    }

def create_record(hr:HospitalRepository, data: dict) -> dict:
    # 按患者编号读取主档。
    patient = hr.get_patient(data["patient_id"])
    # 此分支拒绝继续处理：患者不存在。
    if not patient:
        raise ValueError("患者不存在")
    # 按病历字段白名单收集保存值。
    values = {key: data.get(key, "") for key in ("diagnosis", "medications", "examinations", "treatment", "doctor")}
    values.update(patient_id=data["patient_id"], patient_name=patient["name"],
                  visit_date=datetime.now().strftime("%Y-%m-%d"))
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 统一插入并在提交前回读记录。
        result = hr._insert(conn, "medical_records", "record_id", values)
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        conn.execute(text("UPDATE patients SET status = '已接诊' WHERE id = :id"), {"id": data["patient_id"]})
        return result

def update_record(hr:HospitalRepository, record_id: int, data: dict) -> Optional[dict]:
    # 逐个检查输入字段的存在性与长度。
    values = {k: v for k, v in data.items() if
              k in hr._columns("medical_records").keys() and v is not None}
    if not values:
        # 读取指定病历。
        return hr.get_record(record_id)
    values["record_id"] = record_id
    with hr.engine.begin() as conn:
        return hr._update(conn, "medical_records", "record_id", values)
