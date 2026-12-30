from typing import Literal
from pydantic import BaseModel, Field, model_validator
from backend.models.ai_models import DialogueAnswer

class ReportRow(BaseModel):
    name: str = Field(max_length=100, description='报告中的项目原名')
    value: str = Field(default='', max_length=100, description='原始结果，不擅自转换单位')
    unit: str = Field(default='', max_length=50, description='原报告单位')
    reference: str = Field(default='', max_length=100, description='原报告参考范围')
    flag: str = Field(default='', max_length=50, description='原图高低标记；不清楚填写待核对')

class CitedAnswer(DialogueAnswer):
    source_ids: list[int] = Field( max_length=5, description='本次真正引用的资料序号')

class ReportReading(BaseModel):
    title: str = Field(max_length=100, description='报告类型或标题')
    date: str = Field(default='', max_length=50, description='报告日期，辨认不了留空')
    text: str = Field(max_length=18000, description='按原图顺序提取的正文，模糊处标待核对')
    rows: list[ReportRow] = Field( max_length=120, description='检验项目列表')
    uncertainties: list[str] = Field( max_length=20, description='需要用户核对的文字或缺页')

class AssetInput(BaseModel):
    asset_id: str = Field(min_length=1, max_length=64, description='当前账号上传的文件编号')

class ReportCorrection(BaseModel):
    reading: ReportReading

class ChatInput(BaseModel):
    message: str = Field(min_length=1, max_length=6000, description='本轮提问或已经核对的转写')
    session_id: str | None = Field(default=None, max_length=64, description='续聊编号，首次留空')
    mode: Literal['triage', 'record', 'assistant', 'knowledge', 'report'] = 'assistant'
    patient_id: int | None = Field(default=None, ge=1, description='关联现有患者，非必填')
    report_id: str | None = Field(default=None, max_length=64, description='报告对话对应的已确认报告')

    @model_validator(mode='after')
    def meaningful(self):
        """拒绝空白问题与缺少报告对象的报告咨询。"""
        self.message = self.message.strip()
        if not self.message or (self.mode == 'report' and not self.report_id):
            raise ValueError('请填写问题；报告咨询需要先选择并确认报告')
        return self

class SpeechInput(BaseModel):
    text: str = Field(min_length=1, max_length=3000, description='需要朗读的已确认文字')
    speed: float = Field(default=1.0, ge=0.5, le=2.0, description='语速倍数')

class PageReading(BaseModel):
    text: str = Field(max_length=20000, description='逐页文字、表格与图中步骤；保持医学原意')
    description: str = Field(max_length=3000, description='图示关系和可见内容，不补造结论')

class KnowledgeEdit(BaseModel):
    pages: list[str] = Field(min_length=1, max_length=12, description='按原页顺序核对后的文本')

class EducationPlan(BaseModel):
    title: str = Field(min_length=1, max_length=60, description='通俗的宣教标题')
    script: str = Field(min_length=1, max_length=1200, description='完整旁白，基于资料，不新增治疗方案')
    points: list[str] = Field(min_length=1, max_length=6, description='海报和字幕要点，每项不超过80字')
    visual_prompt: str = Field(min_length=1, max_length=1500, description='辅助插图与短片画面描述，不要求模型绘制医学文字')

    @model_validator(mode='after')
    def point_lengths(self):
        """限制要点长度，确保海报中的文字完整可读。"""
        if any(len(p) > 80 for p in self.points):
            raise ValueError('每个宣教要点不能超过 80 字')
        return self

class PlanInput(BaseModel):
    topic: str = Field(min_length=1, max_length=300, description='主题与目标受众')

class PlanEdit(BaseModel):
    plan: EducationPlan

class RenderInput(BaseModel):
    kind: Literal['poster', 'audio', 'video']  # 需要生成的媒体。
    video_mode: Literal['slides', 'generated', 'image_generated', 'uploaded'] = 'slides'
    asset_id: str | None = Field(default=None, max_length=64, description='图生视频参考图或上传视频')

