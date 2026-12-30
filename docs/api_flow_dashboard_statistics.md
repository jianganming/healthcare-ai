# dashboard.py 接口调用流程文档

对应文件：`backend/api/routers/dashboard.py`，工作台模块，路由前缀 `/api/dashboard`。

`HospitalService` 由 `Depends(get_hospital_service)` 参数注入（图中不画），
汇聚工作台统计、候诊队列和病区床位三路数据。

---

## 1. GET /api/dashboard/summary —— 工作台汇总

```mermaid
flowchart TD
    A["GET /api/dashboard/summary<br/>summary()<br/>工作台汇总接口入口"] --> B["service.dashboard()<br/>HospitalService 内方法<br/>组合工作台三路数据"]
    B --> C["repository.dashboard_summary()<br/>hospital.py 内实现<br/>标量子查询统计"]
    C --> C1["engine.connect()<br/>单次连接执行一条 SQL"]
    C1 --> C2["SELECT 标量子查询<br/>患者数/今日挂号/在诊/住院<br/>医嘱待审/医护数/病区数…<br/>一次取回全部汇总"]
    B --> D["repository.list_queue()<br/>转发到 registration.py 的 list_queue()<br/>status=待叫号, limit=8"]
    D --> D1["conn.execute()<br/>SELECT 挂号记录<br/>按 queue_number 升序<br/>LIMIT 8 候诊队列"]
    B --> E["repository.list_wards()<br/>转发到 wards.py 的 list_wards()"]
    E --> E1["conn.execute()<br/>SELECT * FROM wards"]
    E1 --> E2["_ward_item()<br/>row_dict() 转字典<br/>parse_json() 解析床位<br/>计算占用/空闲床数"]
    B --> F["datetime.now()<br/>记录汇总生成时间"]
    A --> G["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `service.dashboard()` 在业务层组合工作台数据，分别向仓储层取三路信息并记录 `datetime.now()` 时间。
2. `repository.dashboard_summary()` 用单连接一条 SQL 的标量子查询，一次算出患者总数、今日挂号、在诊/住院人数、待审核医嘱、医护数量、病区数等全部汇总值。
3. `repository.list_queue(status="待叫号", limit=8)` 转发到 `registration.py` 的 `list_queue()`，按排队号升序读前 8 条候诊队列。
4. `repository.list_wards()` 转发到 `wards.py` 的 `list_wards()`，读取全部病区并经 `_ward_item()`（`row_dict()` 转字典、`parse_json()` 解析床位、计算占用/空闲床数）处理后返回。
5. 三路数据组装成汇总结果，由 `ok()` 包装返回。
