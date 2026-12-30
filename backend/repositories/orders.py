# from datetime import datetime  # 未使用
from typing import Optional  # Any、Literal 未使用，已注释掉

from sqlalchemy import text  # Integer、inspect 未使用，已注释掉
from backend.repositories.hospital import HospitalRepository,row_dict

def get_order(hr:HospitalRepository, order_id: int) -> Optional[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text("SELECT * FROM orders WHERE order_id = :id"), {"id": order_id}).fetchone()
    # 查到记录才转为字典，未命中返回 None。
    # 把数据库 Row 转为可序列化字典。
    return row_dict(row) if row else None

# 统计与概览调用方不使用长文本列 extra，显式列清单避免全量 TEXT 拉取；content 被统计样例使用，予以保留。
# 列以调用方实际使用的字段为准，与 schema 无关的派生列（如 created_at）不在此列，避免旧库缺列报错。
def list_orders(hr:HospitalRepository, patient_id: Optional[int] = None, status: str = "") -> list[dict]:
    sql = """
        SELECT order_id, patient_id, patient_name, order_type, content, doctor, status
        FROM orders
        WHERE (:patient_id IS NULL OR patient_id = :patient_id)
          AND (:status = '' OR status = :status)
        ORDER BY order_id DESC
    """
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行预先构造的 SQL，并绑定参数值。
        rows = conn.execute(text(sql), {"patient_id": patient_id, "status": status}).fetchall()
    # 把数据库 Row 转为可序列化字典。
    # 逐条整理查询记录，返回页面可用的数据。
    return [row_dict(row) for row in rows]

def page_orders(hr:HospitalRepository, keyword: str = "", status: str = "", page: int = 1, page_size: int = 10) -> dict:
    # 构建筛选条件与对应参数。
    where, params = _build_order_filters(keyword, status)
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 查过滤后的总条数、分页数据与全局指标摘要。
        total = _count_orders(conn, where, params)
        rows = _page_order_rows(conn, where, params, page, page_size)
        summary = _order_summary(conn)
    # 组装返回结构。
    return _order_page_result(rows, total, page, page_size, summary)

# 构建医嘱分页的筛选条件与参数，条件与 list_orders 保持一致（列表页不含患者过滤），仅在此处追加分页。
def _build_order_filters(keyword: str, status: str) -> tuple:
    where = """
                WHERE (:status = '' OR status = :status)
                  AND (:keyword = '' OR patient_name LIKE :like_keyword OR doctor LIKE :like_keyword OR content LIKE :like_keyword OR CAST(order_id AS CHAR) = :keyword)
            """
    params = {
        "status": status,
        "keyword": keyword,
        "like_keyword": f"%{keyword}%",
    }
    return where, params

# 查过滤后的总条数，供前端分页显示。
def _count_orders(conn, where: str, params: dict) -> int:
    return int(conn.execute(text("SELECT COUNT(*) FROM orders" + where), params).scalar_one())

# 查当前页医嘱数据。
def _page_order_rows(conn, where: str, params: dict, page: int, page_size: int) -> list:
    return conn.execute(
        text("SELECT * FROM orders" + where + " ORDER BY order_id DESC LIMIT :limit OFFSET :offset"),
        {**params, "limit": page_size, "offset": (page - 1) * page_size},
    ).fetchall()

# 指标卡使用全局聚合，与搜索、筛选条件无关；四条计数合并为一条 SQL 的标量子查询。
def _order_summary(conn) -> dict:
    row = conn.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM orders) AS orders,
          (SELECT COUNT(*) FROM orders WHERE status = '待审核') AS pending_review,
          (SELECT COUNT(*) FROM orders WHERE status = '已审核') AS pending_exec,
          (SELECT COUNT(*) FROM orders WHERE status = '已执行') AS executed
    """)).one()
    # 把数据库 Row 转为可序列化字典，键与原实现逐一对应，值保持整数。
    return {key: int(value) for key, value in row._mapping.items()}

# 组装分页返回结构。
def _order_page_result(rows: list, total: int, page: int, page_size: int, summary: dict) -> dict:
    pages = (total + page_size - 1) // page_size
    return {
        "items": [row_dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "summary": summary,
    }

def create_order(hr:HospitalRepository, data: dict) -> dict:
    # 按患者编号读取主档。
    patient = hr.get_patient(data["patient_id"])
    # 此分支拒绝继续处理：患者不存在。
    if not patient:
        raise ValueError("患者不存在")
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 统一插入并在提交前回读记录。
        return hr._insert(conn, "orders", "order_id",
                            {**data, "patient_name": patient["name"], "status": "待审核",
                             "extra": data.get("extra", "")})

def update_order_status(hr:HospitalRepository, order_id: int, status: str) -> Optional[dict]:
    # 读取数据库中的医嘱原文与当前状态。
    order = hr.get_order(order_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not order:
        return None
    allowed = {"待审核": {"已审核", "已驳回", "已取消"}, "已审核": {"已执行", "已取消"}, "已驳回": {"已取消"}}
    # 此分支拒绝继续处理：医嘱当前状态不允许该操作；执行前需先完成人工审核。
    if status != order["status"] and status not in allowed.get(order["status"], set()):
        raise ValueError("医嘱当前状态不允许该操作；执行前需先完成人工审核")
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        result = conn.execute(
            text("UPDATE orders SET status = :status WHERE order_id = :id"),
            {"id": order_id, "status": status},
        )
    # 只有数据库确实影响记录时才继续后续更新。
    # 读取数据库中的医嘱原文与当前状态。
    return hr.get_order(order_id) if result.rowcount else None

def edit_order(hr:HospitalRepository, order_id: int, data: dict) -> Optional[dict]:
    # 读取数据库中的医嘱原文与当前状态。
    order = hr.get_order(order_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not order:
        return None
    # 此分支拒绝继续处理：只有待审核医嘱可以修改内容。
    if order["status"] != "待审核":
        raise ValueError("只有待审核医嘱可以修改内容")
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        conn.execute(text(
            "UPDATE orders SET order_type = :order_type, content = :content, doctor = :doctor WHERE order_id = :id"),
                     {**data, "id": order_id})
    # 读取数据库中的医嘱原文与当前状态。
    return hr.get_order(order_id)