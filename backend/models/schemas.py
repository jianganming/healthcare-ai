from typing import Optional, Literal  # Any 未使用，已注释掉
from pydantic import BaseModel, Field,model_validator
from .page import PageQuery


class PatientCreate(BaseModel):
    # 患者姓名。
    name: str = Field(min_length=1, max_length=50)
    # 性别，未提供时使用默认值。
    gender: str = Field(default="未说明", max_length=10)
    # 患者年龄，按周岁记录。
    age: int = Field(default=0, ge=0, le=150)
    # 所属或推荐科室。
    department: str = Field(default="待分诊", max_length=50)
    # 联系电话，可不填写。
    phone: Optional[str] = Field(default=None, max_length=30)
    # 证件号码；以字符串保存，保留前导零；可不提供。
    id_card: Optional[str] = Field(default=None, max_length=30)

class PatientUpdate(BaseModel):
    # 患者姓名；未提交时由 exclude_unset 保留原值。
    name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    # 性别；未提交时由 exclude_unset 保留原值。
    gender: Optional[str] = Field(default=None, max_length=10)
    # 患者年龄，按周岁记录；未提交时由 exclude_unset 保留原值。
    age: Optional[int] = Field(default=None, ge=0, le=150)
    # 所属或推荐科室；未提交时由 exclude_unset 保留原值。
    department: Optional[str] = Field(default=None, max_length=50)
    # 当前业务状态，决定可用操作；未提交时由 exclude_unset 保留原值。
    status: Optional[str] = Field(default=None, max_length=20)
    # 联系电话；未提交时保留原值，显式 null 可清空。
    phone: Optional[str] = Field(default=None, max_length=30)
    # 证件号码；以字符串保存，保留前导零；未提交时由 exclude_unset 保留原值。
    id_card: Optional[str] = Field(default=None, max_length=30)

class PatientPageQuery(PageQuery):
    # 姓名或编号关键字；留空为全部。
    keyword: str = Field(default="", max_length=50)
    # 所属科室过滤；留空为全部。
    department: str = Field(default="", max_length=50)
    # 当前业务状态过滤；留空为全部。
    status: str = Field(default="", max_length=20)

class StaffPageQuery(PageQuery):
    # 姓名、岗位或编号关键字；留空为全部。
    keyword: str = Field(default="", max_length=50)
    # 所属科室过滤；留空为全部。
    department: str = Field(default="", max_length=50)

class RegistrationPageQuery(PageQuery):
    # 患者姓名或编号关键字；留空为全部。
    keyword: str = Field(default="", max_length=50)
    # 就诊科室过滤；留空为全部。
    department: str = Field(default="", max_length=50)
    # 当前业务状态过滤；留空为全部。
    status: str = Field(default="", max_length=20)

class RecordPageQuery(PageQuery):
    # 患者姓名、医生、诊断或编号关键字；留空为全部。
    keyword: str = Field(default="", max_length=50)

class OrderPageQuery(PageQuery):
    # 患者姓名、医生、医嘱内容或编号关键字；留空为全部。
    keyword: str = Field(default="", max_length=100)
    # 当前业务状态过滤；留空为全部。
    status: str = Field(default="", max_length=20)

class StaffCreate(BaseModel):
    # 医护姓名。
    name: str = Field(min_length=1, max_length=50)
    # 性别，未提供时使用默认值。
    gender: str = Field(default="未说明", max_length=10)
    # 所属或推荐科室。
    department: str = Field(default="全科", max_length=50)
    # 医护人员类型，如医生、护士。
    type: str = Field(default="医生", max_length=20)
    # 医护职称，如主治医师。
    title: str = Field(default="医师", max_length=50)
    # 医护等级，如初级、中级。
    level: str = Field(default="初级", max_length=50)
    # 医护岗位名称，用于人员检索和展示。
    role: str = Field(default="医生", max_length=50)

class StaffUpdate(BaseModel):
    # 医护姓名；未提交时由 exclude_unset 保留原值。
    name: Optional[str] = Field(default=None, min_length=1, max_length=50)
    # 性别；未提交时由 exclude_unset 保留原值。
    gender: Optional[str] = Field(default=None, max_length=10)
    # 所属或推荐科室；未提交时由 exclude_unset 保留原值。
    department: Optional[str] = Field(default=None, max_length=50)
    # 医护人员类型，如医生、护士；未提交时由 exclude_unset 保留原值。
    type: Optional[str] = Field(default=None, max_length=20)
    # 医护职称，如主治医师；未提交时由 exclude_unset 保留原值。
    title: Optional[str] = Field(default=None, max_length=50)
    # 医护等级，如初级、中级；未提交时由 exclude_unset 保留原值。
    level: Optional[str] = Field(default=None, max_length=50)
    # 医护岗位名称，用于人员检索和展示；未提交时由 exclude_unset 保留原值。
    role: Optional[str] = Field(default=None, max_length=50)

class UserCreate(BaseModel):
    # 登录账号名称。
    username: str = Field(min_length=1, max_length=50, pattern=r'^[a-zA-Z0-9_.-]+$')
    # 账号显示姓名。
    name: str = Field(min_length=1, max_length=50)
    # 账号角色：admin、doctor、nurse 或 user。
    role: Literal['admin', 'doctor', 'nurse', 'user'] = 'doctor'
    # 登录密码；当前实现尚未使用密码哈希。
    password: str = Field(min_length=6, max_length=100)

class UserUpdate(BaseModel):
    # 账号显示姓名。
    name: str = Field(min_length=1, max_length=50)
    # 账号角色：admin、doctor、nurse 或 user。
    role: Literal['admin', 'doctor', 'nurse', 'user']
    # 新密码；不填写则保留原密码，填写后会注销已有会话。
    password: Optional[str] = Field(default=None, min_length=6, max_length=100)

class LoginRequest(BaseModel):
    # 登录账号名称。
    username: str = Field(min_length=1, max_length=50)
    # 登录密码；当前实现尚未使用密码哈希。
    password: str = Field(min_length=1, max_length=100)

class RegistrationCreate(BaseModel):
    # 关联患者主档的编号。
    patient_id: int
    # 所属或推荐科室。
    department: str = Field(min_length=1, max_length=50)
    # 患者自述症状，用于挂号记录或分诊分析。
    symptoms: str = Field(default="", max_length=500)
    # 就诊优先级，用于队列排序或分诊建议。
    priority: str = Field(default="普通", max_length=20)
    # 关联医护编号；为空表示尚未指定医生；可不提供。
    doctor_id: Optional[int] = None

class RegistrationUpdate(BaseModel):
    # 所属或推荐科室；未提交时由 exclude_unset 保留原值。
    department: Optional[str] = Field(default=None, max_length=50)
    # 患者自述症状，用于挂号记录或分诊分析；未提交时由 exclude_unset 保留原值。
    symptoms: Optional[str] = Field(default=None, max_length=500)
    # 就诊优先级，用于队列排序或分诊建议；未提交时由 exclude_unset 保留原值。
    priority: Optional[str] = Field(default=None, max_length=20)
    # 当前业务状态，决定可用操作；未提交时由 exclude_unset 保留原值。
    status: Optional[str] = Field(default=None, max_length=20)

class RecordCreate(BaseModel):
    # 关联患者主档的编号。
    patient_id: int
    # 医生记录的诊断内容。
    diagnosis: str = Field(default="", max_length=3000)
    # 用药记录，包括药物及使用说明。
    medications: str = Field(default="", max_length=3000)
    # 检查项目或结果。
    examinations: str = Field(default="", max_length=3000)
    # 处置及治疗记录。
    treatment: str = Field(default="", max_length=3000)
    # 医生姓名文本，属于业务记录中的姓名快照。
    doctor: str = Field(default="", max_length=50)

class RecordUpdate(BaseModel):
    # 医生记录的诊断内容；未提交时由 exclude_unset 保留原值。
    diagnosis: Optional[str] = Field(default=None, max_length=3000)
    # 用药记录，包括药物及使用说明；未提交时由 exclude_unset 保留原值。
    medications: Optional[str] = Field(default=None, max_length=3000)
    # 检查项目或结果；未提交时由 exclude_unset 保留原值。
    examinations: Optional[str] = Field(default=None, max_length=3000)
    # 处置及治疗记录；未提交时由 exclude_unset 保留原值。
    treatment: Optional[str] = Field(default=None, max_length=3000)
    # 医生姓名文本，属于业务记录中的姓名快照；未提交时由 exclude_unset 保留原值。
    doctor: Optional[str] = Field(default=None, max_length=50)

class OrderCreate(BaseModel):
    # 关联患者主档的编号。
    patient_id: int
    # 医嘱类型，如用药、检查。
    order_type: str = Field(default="用药", max_length=20)
    # 医嘱正文。
    content: str = Field(min_length=1, max_length=3000)
    # 医生姓名文本，属于业务记录中的姓名快照。
    doctor: str = Field(default="", max_length=50)
    # 扩展说明，可保存额外业务信息；可不提供。
    extra: Optional[str] = Field(default=None, max_length=2000)

class OrderStatusUpdate(BaseModel):
    # 当前业务状态，决定可用操作。
    status: str = Field(pattern="^(待审核|已审核|已执行|已取消|已驳回)$")

class OrderUpdate(BaseModel):
    # 医嘱类型，如用药、检查。
    order_type: str = Field(min_length=1, max_length=20)
    # 医嘱正文。
    content: str = Field(min_length=1, max_length=3000)
    # 医生姓名文本，属于业务记录中的姓名快照。
    doctor: str = Field(default="", max_length=50)

class WardCreate(BaseModel):
    # 病区名称。
    name: str = Field(min_length=1, max_length=50)
    # 所属或推荐科室。
    department: str = Field(min_length=1, max_length=50)
    # 病区床位总数。
    capacity: int = Field(ge=1, le=500)

class WardAction(BaseModel):
    # 关联患者主档的编号。
    patient_id: int
    # 指定床号；为空时按业务规则选择空床；可不提供。
    bed_no: Optional[str] = Field(default=None, max_length=20)

class TriageRequest(BaseModel):
    # 患者自述症状，用于挂号记录或分诊分析。
    symptoms: str = Field(min_length=1, max_length=2000)
    # 关联患者主档的编号；可不提供。
    patient_id: Optional[int] = None

class RecordAnalysisRequest(BaseModel):
    # 关联患者主档的编号；可不提供。
    patient_id: Optional[int] = None
    # 待分析的病历原文。
    content: str = Field(min_length=1, max_length=6000)

# 未使用：助手对话统一走 ConversationRequest（/api/ai/conversations/stream）。
# class AssistantRequest(BaseModel):
#     # 本轮用户输入的自然语言问题。
#     message: str = Field(min_length=1, max_length=2000)
#     # 对话会话编号，用于保存和恢复多轮上下文。
#     session_id: str = Field(default="default", max_length=100)
#     # 关联患者主档的编号；可不提供。
#     patient_id: Optional[int] = None

class ConversationRequest(BaseModel):
    # 咨询能力标识，选择分诊、病历、审核、知识或助手流程。
    workflow: Literal['triage', 'record', 'review', 'knowledge', 'assistant']
    # 本轮用户输入的自然语言问题。
    message: str = Field(min_length=1, max_length=6000)
    # 对话会话编号，用于保存和恢复多轮上下文。
    session_id: str = Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9_-]+$')
    # 关联患者主档的编号；可不提供。
    patient_id: Optional[int] = Field(default=None, ge=1)
    # 关联医嘱编号；可不提供。
    order_id: Optional[int] = Field(default=None, ge=1)

    @model_validator(mode='after')
    def validate_conversation(self):
        self.message = self.message.strip()
        # 此分支拒绝继续处理：请输入咨询内容。
        if not self.message:
            raise ValueError('请输入咨询内容')
        # 此分支拒绝继续处理：请先选择要审核的医嘱。
        if self.workflow == 'review' and self.order_id is None:
            raise ValueError('请先选择要审核的医嘱')
        # 此分支拒绝继续处理：只有医嘱审核对话可以关联医嘱。
        if self.workflow != 'review' and self.order_id is not None:
            raise ValueError('只有医嘱审核对话可以关联医嘱')
        return self

class OrderDecision(BaseModel):
    # 人工审核决定：approved 为批准，rejected 为驳回。
    decision: str = Field(pattern="^(approved|rejected)$")
    # 执行人工审核的人员名称。
    reviewer: str = Field(default="值班医生", max_length=50)
    # 审核说明；驳回时必须填写原因。
    comment: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def require_rejection_reason(self):
        self.comment = self.comment.strip()
        # 此分支拒绝继续处理：驳回医嘱时必须填写原因。
        if self.decision == "rejected" and not self.comment:
            raise ValueError("驳回医嘱时必须填写原因")
        return self