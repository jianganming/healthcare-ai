import json
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from ...models.schemas import ConversationRequest, OrderDecision, RecordAnalysisRequest, TriageRequest  # AssistantRequest 未使用，已移除
from ...repositories.hospital import HospitalRepository
from ...services.ai_service import MedicalAIService, AIServiceError
from ..deps import get_ai_service, get_repository
from ..response import ok

router = APIRouter(prefix="/api/ai", tags=["AI 辅助"])

@router.post("/triage")
def triage(payload: TriageRequest, ai: MedicalAIService = Depends(get_ai_service)):
    # 用统一成功响应包装业务数据。
    # 进入分诊咨询流程。
    return ok(ai.triage(payload.symptoms, payload.patient_id), "分诊完成")

def event_response(events):
    def encode():
        try:
            # 逐条把服务事件转成 SSE 数据帧。
            for item in events:
                yield f"data: {json.dumps(item, ensure_ascii=False, default=str)}\n\n"
        # 捕获当前操作的异常，并交给上层按统一错误格式处理。
        except (AIServiceError, ValueError) as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"
        # 捕获当前操作的异常，并交给上层按统一错误格式处理。
        except Exception:
            # Do not expose DB addresses, model credentials or internal exception details.
            yield 'data: {"type":"error","message":"执行或保存失败，请检查服务状态；写入可能部分完成，请先查询记录再重试。"}\n\n'
    return StreamingResponse(encode(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@router.post('/conversations/stream')
def conversation(payload: ConversationRequest, ai: MedicalAIService = Depends(get_ai_service)):
    # 把业务事件编码为 SSE 流式 HTTP 响应。
    # 运行对话流程并产生进度和最终结果事件。
    # 把请求模型转为业务层字典。
    return event_response(ai.conversation_stream(**payload.model_dump()))

@router.post("/triage/stream")
def triage_stream(payload: TriageRequest, ai: MedicalAIService = Depends(get_ai_service)):
    # 把业务事件编码为 SSE 流式 HTTP 响应。
    # 返回分诊咨询事件流。
    return event_response(ai.triage_stream(payload.symptoms, payload.patient_id))

@router.get("/sessions/{session_id}")
def session(session_id: str, repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 按会话编号读取历史消息。
    return ok(repository.get_session(session_id))

@router.get("/agent/info")
def agent_info(ai: MedicalAIService = Depends(get_ai_service)):
    # 用统一成功响应包装业务数据。
    # 读取工具、模型配置和记忆范围信息。
    return ok(ai.agent_info())

@router.post("/records/analyze")
def record_analysis(payload: RecordAnalysisRequest, ai: MedicalAIService = Depends(get_ai_service)):
    # 用统一成功响应包装业务数据。
    # 进入病历结构化分析流程。
    return ok(ai.analyze_record(payload.content, payload.patient_id), "病历分析完成")

@router.post("/orders/{order_id}/review")
def order_review(order_id: int, ai: MedicalAIService = Depends(get_ai_service), repository: HospitalRepository = Depends(get_repository)):
    # 读取数据库中的医嘱原文与当前状态。
    order = repository.get_order(order_id)
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not order:
        raise HTTPException(status_code=404, detail="医嘱不存在")
    # 用统一成功响应包装业务数据。
    # 根据数据库医嘱进入风险分析流程。
    return ok(ai.review_order(order_id, order["content"]), "医嘱审核完成")

@router.get("/order-reviews")
def order_reviews(status: str = "", repository: HospitalRepository = Depends(get_repository)):
    # 用统一成功响应包装业务数据。
    # 按状态读取历史审核建议。
    return ok(repository.list_order_reviews(status))

@router.post("/order-reviews/{review_id}/decision")
def order_review_decision(review_id: str, payload: OrderDecision, repository: HospitalRepository = Depends(get_repository)):
    # 检查快照后记录人工决定并更新医嘱。
    # 把请求模型转为业务层字典。
    result = repository.decide_order_review(review_id, payload.model_dump())
    # 未取得所需业务记录时提前结束，避免继续访问空对象。
    if not result:
        raise HTTPException(status_code=404, detail="审核记录不存在")
    # 用统一成功响应包装业务数据。
    return ok(result, "审核决定已保存")
