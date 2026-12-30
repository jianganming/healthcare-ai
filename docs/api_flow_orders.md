# orders.py 接口调用流程文档

对应文件：`backend/api/routers/orders.py`，医嘱管理模块，路由前缀 `/api/orders`。

新建医嘱走 `HospitalService`（`ValueError` 转 400）；其余走 `HospitalRepository`。
两者由 `Depends(...)` 参数注入（图中不画）。仓储实现位于 `backend/repositories/orders.py`。

---

## 1. GET /api/orders —— 医嘱分页列表

```mermaid
flowchart TD
    A["GET /api/orders<br/>list_orders()<br/>医嘱列表接口入口"] --> B["repository.page_orders()<br/>转发到 orders.py 的 page_orders()"]
    B --> C["_build_order_filters()<br/>构建筛选条件与参数"]
    B --> D["_count_orders()<br/>查过滤后的总条数"]
    B --> E["_page_order_rows()<br/>查当前页医嘱数据<br/>按 order_id 倒序分页"]
    B --> F["_order_summary()<br/>标量子查询<br/>总量/待审核/已审核/已执行"]
    B --> G["_order_page_result()<br/>组装分页返回结构"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 查询参数解析为 `OrderPageQuery`（关键字、状态、页码、每页条数）。
2. `page_orders()` 构建筛选后依次查总条数、当前页、四项统计摘要（一次标量子查询）。
3. 组装分页结构后由 `ok()` 包装返回。

---

## 2. POST /api/orders —— 新建医嘱

```mermaid
flowchart TD
    A["POST /api/orders<br/>create_order()<br/>新建医嘱接口入口"] --> B["service.create_order()<br/>医嘱业务流程"]
    B --> C["repository.create_order()<br/>转发到 orders.py 的 create_order()"]
    C --> D["hr.get_patient()<br/>按患者编号读取主档"]
    D --> E{"患者存在？"}
    E -- 否 --> F["raise ValueError<br/>→ HTTPException(400)<br/>患者不存在"]
    E -- 是 --> G["hr._insert('orders')<br/>事务内插入<br/>状态=待审核，补患者姓名"]
    G --> H["repository.save_audit()<br/>MongoDB 写入审计日志<br/>order.created"]
    H --> I["ok()<br/>统一成功响应包装<br/>提示「医嘱创建成功」"]
```

**代码运行过程：**

1. 请求体解析为 `OrderCreate`，转字典（参数转换，图中不画）后调用 `service.create_order()`。
2. 仓储层先 `hr.get_patient()` 校验患者存在（否则 `ValueError` → 400），再事务内 `hr._insert()` 插入医嘱，状态置为「待审核」并写入患者姓名。
3. 业务层 `repository.save_audit()` 写审计日志（order.created），由 `ok()` 包装，提示「医嘱创建成功」。

---

## 3. GET /api/orders/{order_id} —— 医嘱详情

```mermaid
flowchart TD
    A["GET /api/orders/{order_id}<br/>get_order()<br/>医嘱详情接口入口"] --> B["repository.get_order()<br/>转发到 orders.py 的 get_order()"]
    B --> C["conn.execute()<br/>SELECT * FROM orders WHERE order_id"]
    C --> D{"查到医嘱？"}
    D -- 否 --> E["raise HTTPException(404)<br/>医嘱不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.get_order()` 按编号参数化查询，查不到抛 404，否则由 `ok()` 包装返回。

---

## 4. PATCH /api/orders/{order_id}/status —— 更新医嘱状态

```mermaid
flowchart TD
    A["PATCH /api/orders/{order_id}/status<br/>update_order_status()<br/>医嘱状态更新接口入口"] --> B["repository.update_order_status()<br/>转发到 orders.py"]
    B --> C["hr.get_order()<br/>读取医嘱当前状态"]
    C --> D{"状态转换合法？<br/>allowed 映射表校验"}
    D -- 否 --> E["raise ValueError<br/>当前状态不允许该操作"]
    D -- 是 --> F["事务内 UPDATE orders SET status"]
    F --> G["hr.get_order()<br/>回读最新记录"]
    G --> H["ok()<br/>统一成功响应包装<br/>提示「医嘱状态已更新」"]
    C -- 未查到 --> I["raise HTTPException(404)<br/>医嘱不存在"]
```

**代码运行过程：**

1. 请求体带目标状态，调用 `repository.update_order_status()`。
2. 仓储层先读取当前状态，用 `allowed` 映射表校验转换合法性（待审核→已审核/已驳回/已取消；已审核→已执行/已取消；已驳回→已取消），不合法抛 `ValueError`。
3. 合法则事务内 UPDATE 后回读最新记录，由 `ok()` 包装，提示「医嘱状态已更新」。

---

## 5. POST /api/orders/{order_id}/execute 与 /cancel —— 执行 / 取消医嘱

```mermaid
flowchart TD
    A["POST /api/orders/{order_id}/execute 或 /cancel<br/>execute_order() / cancel_order()<br/>医嘱执行/取消接口入口"] --> B["repository.update_order_status()<br/>状态固定更新为已执行/已取消"]
    B --> C["状态转换校验 + 事务 UPDATE<br/>同 PATCH /status 逻辑"]
    C --> D{"查到医嘱？"}
    D -- 否 --> E["raise HTTPException(404)<br/>医嘱不存在"]
    D -- 是 --> F["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 两个接口是 `update_order_status` 的快捷方式，分别把状态固定更新为「已执行」/「已取消」，内部同样经过状态转换合法性校验。
2. 非法转换（如未审核就执行）或医嘱不存在会抛错/404；成功由 `ok()` 包装，分别提示「医嘱已执行」/「医嘱已取消」。

---

## 6. PUT /api/orders/{order_id} —— 编辑医嘱

```mermaid
flowchart TD
    A["PUT /api/orders/{order_id}<br/>edit_order()<br/>医嘱编辑接口入口"] --> B["repository.edit_order()<br/>转发到 orders.py 的 edit_order()"]
    B --> C["hr.get_order()<br/>读取医嘱当前状态"]
    C --> D{"医嘱为待审核？"}
    D -- 否 --> E["raise ValueError<br/>只有待审核医嘱可以修改内容"]
    D -- 是 --> F["事务内 UPDATE<br/>order_type / content / doctor"]
    F --> G["hr.get_order()<br/>回读最新记录"]
    G --> H{"查到医嘱？"}
    H -- 否 --> I["raise HTTPException(404)<br/>医嘱不存在"]
    H -- 是 --> J["ok()<br/>统一成功响应包装<br/>提示「医嘱已更新」"]
```

**代码运行过程：**

1. 请求体解析为 `OrderUpdate`，转字典（参数转换，图中不画）后调用 `repository.edit_order()`。
2. 仓储层先读取医嘱，仅「待审核」状态可修改；否则抛 `ValueError`。
3. 事务内更新类型、正文、医生后回读记录，由 `ok()` 包装，提示「医嘱已更新」。
