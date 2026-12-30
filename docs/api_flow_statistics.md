# statistics.py 接口调用流程文档

对应文件：`backend/api/routers/statistics.py`，统计分析模块，路由前缀 `/api/statistics`。

`HospitalRepository` 由 `Depends(get_repository)` 参数注入（图中不画）。
本模块特点是：路由层自己实现了各模块的指标统计函数，先从仓储层全量拉数据，再在内存里算分布和样例。

---

## 1. GET /api/statistics/overview —— 统计总览

```mermaid
flowchart TD
    A["GET /api/statistics/overview<br/>overview()<br/>统计总览接口入口"] --> B["_overview_data(repository)<br/>汇总概览页四路数据源"]
    B --> C["repository.dashboard_summary()<br/>hospital.py 内实现<br/>标量子查询一次算出<br/>患者/挂号/医嘱/医护等汇总"]
    B --> D["repository.patient_stats()<br/>转发到 patient.py 的 patient_stats()<br/>患者状态/科室分布统计"]
    B --> E["_group(repository.list_queue())<br/>按科室统计候诊分布"]
    E --> E1["repository.list_queue()<br/>转发到 registration.py 的 list_queue()<br/>SELECT 当前队列记录"]
    E --> E2["_group()<br/>内存循环按 department 字段<br/>计数组装 name+value 列表"]
    B --> F["_group(repository.list_orders(), 'status')<br/>按状态统计医嘱分布"]
    F --> F1["repository.list_orders()<br/>转发到 orders.py 的 list_orders()<br/>SELECT 全部医嘱记录"]
    F --> F2["_group()<br/>内存循环按 status 字段<br/>计数组装 name+value 列表"]
    A --> G["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. `_overview_data()` 依次取四路数据：总览汇总、患者统计、候诊队列按科室分布、医嘱按状态分布。
2. `dashboard_summary()` 来自 hospital.py 的标量子查询实现；`patient_stats()` 转发到 `patient.py` 查询患者状态与科室分布。
3. `list_queue()`、`list_orders()` 分别转发到 `registration.py`、`orders.py` 全量拉取，再由本文件的 `_group()` 在内存里按指定字段（科室 / 状态）计数，组装成 `name+value` 的分布列表。
4. 四路数据打包后由 `ok()` 包装返回。

---

## 2. GET /api/statistics/detail/{module} —— 模块指标明细

```mermaid
flowchart TD
    A["GET /api/statistics/detail/{module}<br/>module_detail(module)<br/>模块指标明细接口入口"] --> B{"module == 'queue'？"}
    B -- 是 --> C["改名 registration<br/>统一模块键"]
    B -- 否 --> D["_MODULE_METRICS.get(module)<br/>查模块分发表"]
    C --> D
    D --> E{"模块存在？"}
    E -- 否 --> F["raise HTTPException(404)<br/>不支持的统计模块"]
    E -- 是 --> G["getattr(repository, list_method)()<br/>按分发表调用对应仓储方法<br/>list_patients / list_staff / list_queue<br/>list_records / list_orders / list_wards / list_users"]
    G --> H["转发到对应模块文件<br/>SELECT 全量记录"]
    H --> I["build_metrics(rows)<br/>调用模块专属统计函数"]
    I --> I1["_metric()<br/>组装单个指标：<br/>value + _group() 分布<br/>+ _sample() 样例行"]
    I --> I2["_count()<br/>按列组合去重计数<br/>算涉及患者/科室/医生数"]
    I --> I3["_sample()<br/>截取前10条明细弹窗样例<br/>只保留指定列"]
    I --> J{"模块是 wards？"}
    J -- 是 --> K["_ward_metrics() 内先把病区<br/>逐床展开成 flat 列表再统计"]
    J -- 否 --> L["其他模块直接按<br/>状态/类型筛选子集统计"]
    I --> M["补齐 _MODULE_KEYS 中<br/>未返回的指标项<br/>空明细保底"]
    A --> N["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 先处理别名：`queue` 改成 `registration`，再用 `_MODULE_METRICS` 分发表查模块，查不到抛 404「不支持的统计模块」——这是本接口唯一的真实判断分支。
2. 分发表里每个模块对应一个专属统计函数和一个仓储方法名，`getattr(repository, list_method)()` 转发到 `patient.py / staff.py / registration.py / medical_records.py / orders.py / wards.py / user.py` 的 `list_xxx()` 全量拉取。
3. `build_metrics()` 内部反复调用三个通用函数：`_metric()`（组装 value + 分布 + 样例）、`_group()`（按字段计数分布）、`_sample()`（截前 10 行保指定列）；`_count()` 负责按列组合去重计数。
4. 病区模块特殊，`_ward_metrics()` 会先把病区逐床展开成 flat 列表再统计；其余模块按状态/角色筛出子集（候诊中、住院中、医生、护士、待审核等）分别算指标。
5. 最后按 `_MODULE_KEYS` 补齐前端要用但未返回的指标项（空明细保底），由 `ok()` 包装返回。
