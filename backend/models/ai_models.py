import json
from typing import Literal

from pydantic import BaseModel, Field, field_validator

class DialogueAnswer(BaseModel):
    # 面向用户的自然语言答复。
    answer: str = Field(
        min_length=1,
        max_length=8000,
        description="面向用户的中文答复，用自然语言和短段落，禁止 JSON、代码块或内部推理",
    )


    @field_validator('answer')
    @classmethod
    def require_prose(cls, value):
        value = value.strip()
        # 此分支拒绝继续处理：模型答复必须是自然语言。
        if not value or value.startswith('```') or '<think>' in value:
            raise ValueError('模型答复必须是自然语言')
        try:
            parsed = json.loads(value)
        # 不能解析成 JSON 时按普通自然语言正文返回。
        except ValueError:
            return value
        # 能解析成对象或数组说明正文仍是原始 JSON，拒绝直接展示给用户。
        if isinstance(parsed, (dict, list)):
            raise ValueError('模型不能将接口对象作为面向用户的回答')
        return value

class TriageAnswer(DialogueAnswer):
    # 风险等级，具体取值受模型枚举约束。
    risk_level: Literal['高风险', '一般风险', '需进一步评估']
    # 就诊优先级，用于队列排序或分诊建议。
    priority: Literal['急诊', '优先', '普通', '待确认']
    # 所属或推荐科室。
    department: str = Field(max_length=100, description="推荐科室；资料不足写待确认")
    # 基于已提供资料的简要依据，不是内部推理过程。
    reason: str = Field(max_length=1500, description="引用用户提供的信息简要说明依据，不提供内部推理")
    # 可供参考的下一步行动建议。
    suggested_actions: list[str] = Field(max_length=6)

class RecordSections(BaseModel):
    # 患者本次就诊的主要不适或原因。
    主诉: str = Field(default='', max_length=2000)
    # 从原文整理的症状描述，缺失时留空。
    症状: str = Field(default='', max_length=2000)
    # 原文中已有的检查信息，不补造未做检查。
    检查: str = Field(default='', max_length=2000)
    # 原文中的用药信息，不把建议写成已执行。
    用药: str = Field(default='', max_length=2000)

class RecordAnswer(DialogueAnswer):
    # 病历摘要，概括已有信息。
    summary: str = Field(max_length=2000)
    # 病历四项结构：主诉、症状、检查、用药。
    sections: RecordSections
    # 病历复核提示：需要医生复核、常规或资料不足。
    risk_hint: Literal['需要医生复核', '常规', '资料不足']
    # 影响判断但尚未提供的信息清单。
    missing_information: list[str] = Field(max_length=6)


class ReviewAnswer(DialogueAnswer):
    # 风险等级，具体取值受模型枚举约束。
    risk_level: Literal['高风险', '低风险', '待评估']
    # 基于已提供资料的简要依据，不是内部推理过程。
    reason: str = Field(max_length=2000)
    # 医嘱中需要人工核实的风险事项。
    concerns: list[str] = Field(max_length=8)
    # 影响判断但尚未提供的信息清单。
    missing_information: list[str] = Field( max_length=6)

class KnowledgeAnswer(DialogueAnswer):
    # 实际引用的资料编号，对应本轮检索结果。
    source_ids: list[int] = Field( max_length=5, description="实际用到的资料序号，只能从提供的资料编号中选择")