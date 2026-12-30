# wards.py 接口调用流程文档

对应文件：`backend/api/routers/wards.py`，病区床位模块，路由前缀 `/api/wards`。

查询/建区/编辑/删除直接走 `HospitalRepository`；入住和退床走 `HospitalService`
（均由 `Depends(...)` 参数注入，图中不画）。仓储实现位于 `backend/repositories/wards.py`；业务层 `ValueError` 转 400。

---

## 1. GET /api/wards —— 病区列表

```mermaid
flowchart TD
    A["GET /api/wards<br/>list_wards()<br/>病区列表接口入口"] --> B["repository.list_wards()<br/>转发到 wards.py 的 list_wards()"]
    B --> C["conn.execute()<br/>SELECT * FROM wards ORDER BY ward_id"]
    C --> D["_ward_item()<br/>row_dict() 转字典<br/>parse_json() 解析床位 JSON<br/>计算占用/空闲床数"]
    A --> E["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 调用 `repository.list_wards()` 读取全部病区行。
2. 每行经 `_ward_item()` 处理：转字典、`parse_json()` 解析 beds_json、计算 `occupied` 与 `available`（容量 - 占用，最小 0）。
3. 结果由 `ok()` 包装返回。

---

## 2. POST /api/wards —— 新建病区

```mermaid
flowchart TD
    A["POST /api/wards<br/>create_ward()<br/>新建病区接口入口"] --> B["repository.create_ward()<br/>转发到 wards.py 的 create_ward()"]
    B --> C["hr._insert('wards')<br/>事务内插入病区<br/>beds_json 初始为空数组"]
    C --> D["按容量生成床位<br/>bed_no = 病区号-序号<br/>status=available"]
    D --> E["UPDATE wards SET beds_json<br/>把床位数组写回"]
    A --> F["ok()<br/>统一成功响应包装<br/>提示「病区已创建」"]
```

**代码运行过程：**

1. 请求体解析为 `WardCreate`，转字典（参数转换，图中不画）后调用 `repository.create_ward()`。
2. 事务内先 `hr._insert()` 插入病区（床位 JSON 初始为空），再按容量生成「病区号-两位序号」的空床位并 UPDATE 写回 beds_json。
3. 由 `ok()` 包装，提示「病区已创建」。

---

## 3. POST /api/wards/{ward_id}/occupy —— 患者入住

```mermaid
flowchart TD
    A["POST /api/wards/{ward_id}/occupy<br/>occupy_ward()<br/>入住接口入口"] --> B["service.occupy_bed()<br/>入住业务流程"]
    B --> C["repository.get_patient()<br/>按患者编号读取主档"]
    B --> D["repository.list_wards()<br/>读取病区床位"]
    B --> E["_validate_for_occupy()<br/>校验患者存在且未入住"]
    E --> F{"校验通过？"}
    F -- 否 --> G["raise ValueError<br/>→ HTTPException(400)<br/>患者不存在/已入住"]
    F -- 是 --> H["_select_bed()<br/>定位病区并挑选空床"]
    H --> I{"空床存在？"}
    I -- 否/病区不存在 --> J["raise ValueError<br/>→ HTTPException(400)<br/>病区不存在/没有可用床位"]
    I -- 是 --> K["_apply_occupancy()<br/>床位标记 occupied"]
    K --> L["repository.update_ward()<br/>事务内 UPDATE beds_json<br/>get_ward() 回读"]
    K --> M["repository.update_patient()<br/>hr._update() 患者状态<br/>改为住院中"]
    K --> N["repository.save_audit()<br/>MongoDB 审计日志<br/>ward.occupied"]
    L --> O["ok()<br/>统一成功响应包装<br/>提示「患者已安排床位」"]
```

**代码运行过程：**

1. 请求体解析为 `WardAction`（患者编号 + 可选床位号），调用 `service.occupy_bed()`。
2. 业务层先 `repository.get_patient()` 取患者、`repository.list_wards()` 取全部病区，`_validate_for_occupy()` 校验患者存在且未入住其他床位。
3. `_select_bed()` 定位目标病区并挑选空床（指定床号时需匹配），失败抛 `ValueError` 转 400。
4. `_apply_occupancy()` 把床位标记为 occupied 后：`repository.update_ward()`（事务内写回 beds_json 并经 `get_ward()` 回读）、`repository.update_patient()`（患者状态改住院中）、`repository.save_audit()`（MongoDB 审计 ward.occupied）。
5. 最后由 `ok()` 包装，提示「患者已安排床位」。

---

## 4. POST /api/wards/{ward_id}/release —— 退床出院

```mermaid
flowchart TD
    A["POST /api/wards/{ward_id}/release<br/>release_ward()<br/>退床接口入口"] --> B["service.release_bed()<br/>退床业务流程"]
    B --> C["repository.list_wards()<br/>读取病区床位"]
    B --> D["_locate_ward()<br/>定位目标病区"]
    D --> E{"病区存在？"}
    E -- 否 --> F["raise ValueError<br/>→ HTTPException(400)<br/>病区不存在"]
    E -- 是 --> G["_release_patient_beds()<br/>逐床释放该患者床位"]
    G --> H{"找到患者床位？"}
    H -- 否 --> I["raise ValueError<br/>→ HTTPException(400)<br/>没有找到该患者的床位"]
    H -- 是 --> J["_persist_release()<br/>完成持久化"]
    J --> K["repository.update_ward()<br/>UPDATE beds_json 回读病区"]
    J --> L["repository.update_patient()<br/>患者状态改为已出院"]
    J --> M["repository.save_audit()<br/>MongoDB 审计日志<br/>ward.released"]
    K --> N["ok()<br/>统一成功响应包装<br/>提示「床位已释放」"]
```

**代码运行过程：**

1. 调用 `service.release_bed()`：先 `repository.list_wards()` 取病区，`_locate_ward()` 定位病区（不存在抛 `ValueError` 转 400）。
2. `_release_patient_beds()` 把该患者的床位逐床恢复为 available，一个都没找到时抛 `ValueError` 转 400。
3. `_persist_release()` 依次 `repository.update_ward()`（写回并回读）、`repository.update_patient()`（状态改已出院）、`repository.save_audit()`（审计 ward.released），由 `ok()` 包装，提示「床位已释放」。

---

## 5. PUT /api/wards/{ward_id} —— 编辑病区

```mermaid
flowchart TD
    A["PUT /api/wards/{ward_id}<br/>edit_ward()<br/>病区编辑接口入口"] --> B["repository.edit_ward()<br/>转发到 wards.py 的 edit_ward()"]
    B --> C["get_ward()<br/>按编号单行读取病区"]
    C --> D{"查到病区？"}
    D -- 否 --> E["raise HTTPException(404)<br/>病区不存在"]
    D -- 是 --> F["_check_bed_occupation()<br/>缩减范围内有占用床位？<br/>是→ValueError"]
    F --> G["_calculate_beds()<br/>截断床位并为扩容部分<br/>追加新空床"]
    G --> H["事务内 UPDATE<br/>名称/科室/容量/beds_json"]
    H --> I["get_ward()<br/>回读最新病区数据"]
    I --> J["ok()<br/>统一成功响应包装<br/>提示「病区已更新」"]
```

**代码运行过程：**

1. 调用 `repository.edit_ward()`：先 `get_ward()` 单行读病区，不存在返回 None → 404。
2. `_check_bed_occupation()` 校验容量缩减范围内没有占用床位，否则抛 `ValueError`；`_calculate_beds()` 截断床位并为扩容部分追加空床。
3. 事务内 UPDATE 病区字段和床位 JSON，回读最新数据由 `ok()` 包装，提示「病区已更新」。

---

## 6. DELETE /api/wards/{ward_id} —— 删除病区

```mermaid
flowchart TD
    A["DELETE /api/wards/{ward_id}<br/>delete_ward()<br/>病区删除接口入口"] --> B["repository.delete_ward()<br/>转发到 wards.py 的 delete_ward()"]
    B --> C["get_ward()<br/>按编号读取病区"]
    C --> D{"查到病区？"}
    D -- 否 --> E["raise HTTPException(404)<br/>病区不存在"]
    D -- 是 --> F{"仍有占用床位？"}
    F -- 是 --> G["raise ValueError<br/>→ 400<br/>病区仍有住院患者，不能删除"]
    F -- 否 --> H["事务内 DELETE FROM wards"]
    H --> I["ok()<br/>统一成功响应包装<br/>提示「病区已删除」"]
```

**代码运行过程：**

1. 调用 `repository.delete_ward()`：`get_ward()` 读病区，不存在返回 False → 404。
2. 仍有床位被占用时抛 `ValueError`（转 404）；否则事务内删除，成功由 `ok()` 包装，提示「病区已删除」。
