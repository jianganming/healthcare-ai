# from datetime import datetime  # 未使用
from typing import Optional  # Any、Literal 未使用，已注释掉

from sqlalchemy import text  # Integer、inspect 未使用，已注释掉
from backend.repositories.hospital import HospitalRepository,row_dict,parse_json


def list_wards(hr:HospitalRepository) -> list[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        rows = conn.execute(text("SELECT * FROM wards ORDER BY ward_id")).fetchall()
    result = []
    # 逐条整理查询记录，返回页面可用的数据。
    for row in rows:
        result.append(_ward_item(row))
    return result

# 单行病区数据整理：解析床位 JSON 并计算占用/空闲，与 list_wards 的字段计算保持一致。
def _ward_item(row) -> dict:
    # 把数据库 Row 转为可序列化字典。
    item = row_dict(row)
    # 解析床位 JSON，格式异常时使用默认值。
    item["beds"] = parse_json(item.pop("beds_json", None), [])
    # 检查涉及的床位是否入住，防止删除或缩容影响患者。
    item["occupied"] = sum(1 for bed in item["beds"] if bed.get("status") == "occupied")
    item["available"] = max(int(item.get("capacity", 0)) - item["occupied"], 0)
    return item

# 单行查询病区，未命中返回 None；替代反复全表 list_wards 找单行的旧访问方式。
def get_ward(hr, ward_id: int) -> Optional[dict]:
    # 从连接池借用连接，退出范围后归还。
    with hr.engine.connect() as conn:
        # 执行参数化查询，读取当前连接可见的数据。
        row = conn.execute(text("SELECT * FROM wards WHERE ward_id = :id"), {"id": ward_id}).fetchone()
    # 查到记录才整理字段，未命中返回 None。
    return _ward_item(row) if row else None

def create_ward(hr:HospitalRepository, data: dict) -> dict:
    import json
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 统一插入并在提交前回读记录。
        result = hr._insert(conn, "wards", "ward_id", {**data, "beds_json": "[]"})
        ward_id = result["ward_id"]
        # 按容量生成床号与空闲床位对象。
        beds = [{"bed_no": f"{ward_id}-{index:02d}", "status": "available", "patient_id": None} for index in
                range(1, data["capacity"] + 1)]
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        conn.execute(text("UPDATE wards SET beds_json = :beds WHERE ward_id = :id"),
                     {"id": ward_id, "beds": json.dumps(beds, ensure_ascii=False)})
        result.pop("beds_json", None)
        return {**result, "beds": beds, "occupied": 0, "available": data["capacity"]}

# 后面的入住、出院服务都复用这一写入方法。
def update_ward(hr:HospitalRepository, ward_id: int, beds: list[dict]) -> Optional[dict]:
    import json

    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        result = conn.execute(
            text("UPDATE wards SET beds_json = :beds_json WHERE ward_id = :ward_id"),
            {"ward_id": ward_id, "beds_json": json.dumps(beds, ensure_ascii=False)},
        )
    # 未更新到记录时按目标不存在处理。
    if not result.rowcount:
        return None
    # 基于已写入的床位数组装配返回，不再二次全表读取病区。
    occupied = sum(1 for bed in beds if bed.get("status") == "occupied")
    item = {"ward_id": ward_id, "beds": beds, "occupied": occupied,
            "available": max(len(beds) - occupied, 0)}
    # 补齐病区其余字段，保持与 list_wards 返回结构一致。
    ward = get_ward(hr, ward_id)
    return {**ward, **item} if ward else None

# 占用校验：检查缩减范围内是否仍有占用床位。
def _check_bed_occupation(beds: list, capacity: int) -> None:
    # 此分支拒绝继续处理：缩减范围内仍有占用床位，请先调整入住。
    # 检查涉及的床位是否入住，防止删除或缩容影响患者。
    if any(b["status"] == "occupied" for b in beds[capacity:]):
        raise ValueError("缩减范围内仍有占用床位，请先调整入住")

# 床位数组计算：截断到目标容量并为扩容部分追加新的空床。
def _calculate_beds(ward_id: int, beds: list, capacity: int) -> list:
    beds = beds[:capacity]
    # 只为扩容部分追加新的空床。
    beds += [{"bed_no": f"{ward_id}-{i:02d}", "status": "available", "patient_id": None} for i in
             range(len(beds) + 1, capacity + 1)]
    return beds

def edit_ward(hr:HospitalRepository, ward_id: int, data: dict) -> Optional[dict]:
    import json
    # 按编号读取目标病区，不再全表遍历。
    ward = get_ward(hr, ward_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not ward:
        return None
    capacity = data["capacity"]
    # 检查缩减范围内是否有占用床位。
    _check_bed_occupation(ward["beds"], capacity)
    # 计算编辑后的床位数组。
    beds = _calculate_beds(ward_id, ward["beds"], capacity)
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按编号或条件更新记录，参数值与 SQL 分开传入。
        conn.execute(text(
            "UPDATE wards SET name = :name, department = :department, capacity = :capacity, beds_json = :beds WHERE ward_id = :id"),
                     {**data, "beds": json.dumps(beds, ensure_ascii=False), "id": ward_id})
    # 单行读取最新病区数据。
    return get_ward(hr, ward_id)

def delete_ward(hr:HospitalRepository, ward_id: int) -> bool:
    # 按编号读取目标病区，不再全表遍历。
    ward = get_ward(hr, ward_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not ward:
        return False
    # 此分支拒绝继续处理：病区仍有住院患者，不能删除。
    if ward["occupied"]:
        raise ValueError("病区仍有住院患者，不能删除")
    # 在同一事务内执行写入，异常时回滚。
    with hr.engine.begin() as conn:
        # 按限定条件删除记录。
        conn.execute(text("DELETE FROM wards WHERE ward_id = :id"), {"id": ward_id})
    return True

