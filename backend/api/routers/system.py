from fastapi import APIRouter, Depends, Request, HTTPException

from ...models.schemas import UserCreate, UserUpdate
from ...repositories.hospital import HospitalRepository
from ..deps import get_repository
from ..response import ok

router = APIRouter(prefix="/api/system", tags=["系统管理"])

# 静态模块目录配置：(分组, 前端路由键, 页面标识, 名称, 描述)。
_MODULE_ENTRIES = [
    ("业务", "dashboard", "dashboard", "工作台", "业务概览与常用操作"),
    ("业务", "patients", "patients", "患者管理", "患者建档与就诊全景"),
    ("业务", "staff", "staff", "医护人员", "团队资料与岗位维护"),
    ("业务", "registrations", "registration", "挂号分诊", "挂号、优先级与候诊安排"),
    ("业务", "queue", "queue", "排队叫号", "叫号接诊与完成就诊"),
    ("业务", "records", "record", "病历管理", "诊疗记录与病历维护"),
    ("业务", "orders", "order", "医嘱管理", "医嘱开立、审核与执行"),
    ("业务", "wards", "ward", "病区床位", "床位管理、入住与出院"),
    ("分析", "statistics", "statistics", "统计分析", "科室分布与业务状态概览"),
    ("运维", "monitor", "monitor", "系统监控", "连接检查、操作审计与任务记录"),
    ("运维", "users", "users", "用户管理", "账号资料与角色维护"),
    ("AI 辅助", "ai_triage", "ai_triage", "AI 智能分诊", "症状咨询与分诊建议"),
    ("AI 辅助", "ai_record", "ai_record", "AI 病历分析", "病历讨论与结构化建议"),
    ("AI 辅助", "ai_order_review", "ai_order_review", "AI 医嘱审核", "风险讨论与人工决定"),
    ("AI 辅助", "ai_knowledge", "ai_knowledge", "医疗知识库", "知识问答与参考来源"),
    ("AI 辅助", "ai", "ai_agent", "医疗助手 Agent", "对话与只读业务查询"),
    ("系统", "system", "system", "系统设置", "模块目录与服务配置说明"),
]


def _module_items() -> list[dict]:
    # 把模块目录配置转换为页面可展示的条目。
    return [{"key": key, "page": page, "name": name, "group": group,
             "description": description, "enabled": True}
            for group, key, page, name, description in _MODULE_ENTRIES]


def _revoke_user_sessions(request: Request, user_id: str) -> None:
    # 密码变更后注销该账号的全部已有会话。
    request.app.state.auth.revoke_user(user_id)


@router.get("/modules")
def modules():
    # 用统一成功响应包装业务数据。
    return ok(_module_items())

@router.post("/users")
def create_user(payload: UserCreate, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 按是否有编号选择新增或编辑账号。
    # 把请求模型转为业务层字典。
    return ok(repository.save_user(payload.model_dump()), "账号已创建")

@router.put("/users/{user_id}")
def edit_user(user_id: str, payload: UserUpdate, request: Request, repository: HospitalRepository = Depends(get_repository)):
    # 按是否有编号选择新增或编辑账号。
    # 把请求模型转为业务层字典。
    result = repository.save_user(payload.model_dump(), user_id)
    # 只有提交了新密码才注销该账号的已有会话。
    if payload.password:
        _revoke_user_sessions(request, user_id)
    # 用统一成功响应包装业务数据。
    return ok(result, "账号已更新")


@router.delete("/users/{user_id}")
def delete_user(user_id: str, repository: HospitalRepository = Depends(get_repository)):
    # 删除方法返回未找到记录时，接口返回 404。
    # 检查管理员保留规则后删除账号。
    if not repository.delete_user(user_id):
        raise HTTPException(status_code=404, detail="账号不存在")
    # 用统一成功响应包装业务数据。
    return ok(None, "账号已删除")


@router.get("/users")
def users(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 查询可展示账号信息，排除密码字段。
    return ok(repository.list_users())

@router.get("/data-contract")
def data_contract(repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 读取前端可用字段及症状长度上限。
    return ok(repository.data_contract())
