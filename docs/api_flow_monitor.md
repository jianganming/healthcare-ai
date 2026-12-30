# monitor.py 接口调用流程文档

对应文件：`backend/api/routers/monitor.py`，系统监控模块，路由前缀 `/api/monitor`。

接口的 `HospitalRepository` 由 `Depends(get_repository)` 参数注入（图中不画）；
`_health_with_cache()` 是各接口共用的小工具，对数据库健康检查结果做 2 秒进程内缓存（前端会轮询，避免每次请求都做数据库往返）。
仓储层的健康检查与日志读取在 `backend/repositories/hospital.py` 内实现。

---

## 1. GET /api/monitor/health —— 数据库健康检查

```mermaid
flowchart TD
    A["GET /api/monitor/health<br/>health()<br/>健康检查接口入口"] --> B["_health_with_cache()<br/>带缓存的健康检查"]
    B --> C{"缓存未过期？<br/>2 秒 TTL"}
    C -- 命中 --> D["直接返回缓存结果"]
    C -- 过期 --> E["repository.health()<br/>hospital.py 内实现"]
    E --> F["mysql_health()<br/>SELECT 1 连通检查"]
    E --> G["mongo_health()<br/>MongoDB ping"]
    F --> H{"两者都正常？"}
    G --> H
    H -- 某一失败 --> I["记录该库 error 信息<br/>继续检查另一库"]
    H -- 完成 --> J["更新缓存时间戳"]
    A --> K["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 该接口在免登录白名单里，常用于探活。
2. `_health_with_cache()` 先看 2 秒内的缓存，命中直接用。
3. 过期时 `repository.health()` 分别执行 `mysql_health()`（SELECT 1）与 `mongo_health()`（ping），单库失败会记录 error 并继续检查另一个库，最终汇总两者的 ok 状态。
4. 结果写入缓存并由 `ok()` 包装返回。

---

## 2. GET /api/monitor/department 与 /status —— 字典项列表

```mermaid
flowchart TD
    A["GET /api/monitor/department 或 /status<br/>department() / status()<br/>字典项接口入口"] --> B["返回内置常量列表<br/>科室 / 状态枚举"]
    A --> C["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 两个接口都不查数据库，直接返回代码里写死的科室 / 状态字符串列表，供前端下拉框使用。
2. 由 `ok()` 包装返回。

---

## 3. GET /api/monitor/runtime —— 运行时信息

```mermaid
flowchart TD
    A["GET /api/monitor/runtime<br/>runtime()<br/>运行时信息接口入口"] --> B["组装本进程信息<br/>datetime.now() 时间<br/>Python 版本 / 进程号"]
    B --> C["_health_with_cache()<br/>带缓存的健康检查"]
    C --> D{"缓存未过期？"}
    D -- 命中 --> E["返回缓存结果"]
    D -- 过期 --> F["repository.health()<br/>mysql_health() + mongo_health()"]
    F --> G["更新缓存时间戳"]
    A --> H["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 前端监控页轮询此接口。
2. 组装当前时间、Python 版本、进程号，再通过 `_health_with_cache()` 拿带缓存的数据库健康状态（逻辑同 health 接口）。
3. 由 `ok()` 包装返回。

---

## 4. GET /api/monitor/audits —— 审计日志

```mermaid
flowchart TD
    A["GET /api/monitor/audits<br/>audits()<br/>审计日志接口入口"] --> B["limit 夹取<br/>max(1, min(limit, 200))<br/>限制在 1~200"]
    B --> C["repository.list_audits()<br/>hospital.py 内实现"]
    C --> D["MongoDB audit_logs 集合<br/>find() + sort(created_at 倒序)<br/>+ limit()"]
    A --> E["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 接收 `limit` 查询参数，夹在 1~200 之间防止一次拉取过多。
2. `repository.list_audits()` 从 MongoDB 的 audit_logs 集合按创建时间倒序读取指定条数。
3. 由 `ok()` 包装返回。

---

## 5. GET /api/monitor/tasks —— 任务列表

```mermaid
flowchart TD
    A["GET /api/monitor/tasks<br/>tasks()<br/>任务列表接口入口"] --> B["repository.list_tasks()<br/>hospital.py 内实现"]
    B --> C["MongoDB tasks 集合<br/>find(status 可选)<br/>sort(created_at 倒序)"]
    A --> D["ok()<br/>统一成功响应包装"]
```

**代码运行过程：**

1. 接收 `status` 查询参数（可为空表示全部），`repository.list_tasks()` 从 MongoDB tasks 集合按条件查询并倒序排序。
2. 由 `ok()` 包装返回。
