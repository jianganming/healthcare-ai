from typing import Optional

from sqlalchemy import text
from backend.repositories.hospital import HospitalRepository, row_dict


def get_staff(hr: HospitalRepository, staff_id: int) -> Optional[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text("SELECT * FROM staff WHERE id = :id"), {"id": staff_id}).fetchone()
    # 查到记录才转为字典，未命中返回 None。
    # 把数据库 Row 转为可序列化字典。
    return row_dict(row) if row else None


def list_staff(hr: HospitalRepository, department: str = "", keyword: str = "") -> list[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        rows = conn.execute(
            text(
                """
                SELECT * FROM staff
                WHERE (:department = '' OR department = :department)
                  AND (:keyword = '' OR name LIKE :like_keyword OR role LIKE :like_keyword)
                ORDER BY id
                """
            ),
            {
                "department": department,
                "keyword": keyword,
                "like_keyword": f"%{keyword}%",
            },
        ).fetchall()
    # 把数据库 Row 转为可序列化字典。
    # 逐条整理查询记录，返回页面可用的数据。
    return [row_dict(row) for row in rows]


def list_doctors(hr: HospitalRepository) -> list[dict]:
    # 只读医生名录（type='医生'），供病历、医嘱的接诊医生下拉选择。
    with hr.engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, name, title, department FROM staff WHERE type = '医生' ORDER BY id")
        ).fetchall()
    # 把数据库 Row 转为可序列化字典。
    return [row_dict(row) for row in rows]


def page_staff(hr: HospitalRepository, keyword: str = "", department: str = "", page: int = 1, page_size: int = 10) -> dict:
    # 构建筛选条件与对应参数。
    where, params = _build_staff_filters(keyword, department)
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 查过滤后的总条数、分页数据与全局指标摘要。
        total = _count_staff(conn, where, params)
        rows = _page_staff_rows(conn, where, params, page, page_size)
        summary = _staff_summary(conn)
    # 组装返回结构。
    return _staff_page_result(rows, total, page, page_size, summary)

# 构建医护分页的筛选条件与参数，条件与 list_staff 保持一致，仅在此处追加分页。
def _build_staff_filters(keyword: str, department: str) -> tuple:
    where = """
                WHERE (:department = '' OR department = :department)
                  AND (:keyword = '' OR name LIKE :like_keyword OR role LIKE :like_keyword OR CAST(id AS CHAR) = :keyword)
            """
    params = {
        "department": department,
        "keyword": keyword,
        "like_keyword": f"%{keyword}%",
    }
    return where, params

# 查过滤后的总条数，供前端分页显示。
def _count_staff(conn, where: str, params: dict) -> int:
    return int(conn.execute(text("SELECT COUNT(*) FROM staff" + where), params).scalar_one())

# 查当前页医护数据。
def _page_staff_rows(conn, where: str, params: dict, page: int, page_size: int) -> list:
    return conn.execute(
        text("SELECT * FROM staff" + where + " ORDER BY id LIMIT :limit OFFSET :offset"),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()

# 指标卡使用全局聚合，与搜索、筛选条件无关；四条计数合并为一条 SQL 的标量子查询。
def _staff_summary(conn) -> dict:
    row = conn.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM staff) AS staff,
          (SELECT COUNT(DISTINCT department) FROM staff) AS departments,
          (SELECT COUNT(*) FROM staff WHERE type = '医生') AS doctors,
          (SELECT COUNT(*) FROM staff WHERE type = '护士') AS nurses
    """)).one()
    # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
    return {key: int(value) for key, value in row._mapping.items()}

# 组装分页返回结构。
def _staff_page_result(rows: list, total: int, page: int, page_size: int, summary: dict) -> dict:
    pages = (total + page_size - 1) // page_size
    return {
        "items": [row_dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": summary,
    }


def create_staff(hr: HospitalRepository, data: dict) -> dict:
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 统一插入并在提交前回读记录。
        return hr._insert(conn, "staff", "id", {**data, "patients_seen": 0, "extra": data.get("extra", "")})


def update_staff(hr: HospitalRepository, staff_id: int, data: dict) -> Optional[dict]:
    data["id"] = staff_id
    with hr.engine.begin() as conn:
        return hr._update(conn, "staff", "id", data)


def delete_staff(hr: HospitalRepository, staff_id: int) -> bool:
    # 按编号读取医护资料。
    staff = get_staff(hr, staff_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not staff:
        return False
    with hr.engine.begin() as conn:
        # 两条关联记录计数合并为一条 SQL 的标量子查询，避免逐表往返。
        count = conn.execute(
            text("SELECT (SELECT COUNT(*) FROM medical_records WHERE doctor = :name) + (SELECT COUNT(*) FROM orders WHERE doctor = :name)"),
            {"name": staff["name"]},
        ).scalar_one()
        # 此分支拒绝继续处理：该医护人员已关联诊疗记录，不能删除。
        if count:
            raise ValueError("该医护人员已关联诊疗记录，不能删除")
            # 按限定条件删除记录。
        conn.execute(text("DELETE FROM staff WHERE id = :id"), {"id": staff_id})
    return True
