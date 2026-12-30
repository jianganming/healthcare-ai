import json
from typing import TypedDict
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.graph import StateGraph, START, END
from backend.models.ai_models import DialogueAnswer, RecordAnswer, TriageAnswer
from backend.multimodal.models import CitedAnswer

class ChatState(TypedDict, total=False):
    owner: str  # 当前登录账号。
    payload: object  # 已通过校验的 ChatInput。
    history: list  # 当前范围最近十二条消息。
    context: str  # 已确认的报告或检索片段。
    references: list  # 本轮检索依据。
    result: dict  # 可供页面显示的结构化答复。

class Conversations:
    def __init__(self, store, providers, knowledge, repository, legacy_ai):
        self.store, self.providers, self.knowledge = store, providers, knowledge
        self.repository, self.legacy_ai = repository, legacy_ai
        self.active = set()
        builder = StateGraph(ChatState)
        # 注册三个图节点：准备资料 → 调用模型 → 校验结果。
        builder.add_node("context",self.prepare)
        builder.add_node("model",self.answer)
        builder.add_node("verify",self.verify)
        # 连接节点成为固定流程：START → context → model → verify → END。
        builder.add_edge(START, 'context')
        builder.add_edge('context', 'model')
        builder.add_edge('model', 'verify')
        builder.add_edge('verify', END)
        self.graph = builder.compile()


    def _patient_context(self, owner, payload):
        '''校验关联患者并序列化患者上下文；未关联患者时返回空串。'''
        if not payload.patient_id:
            return ''
        # 通过仓库查询患者，查不到则说明关联患者无效。
        patient = self.repository.get_patient(payload.patient_id)
        if not patient:
            raise ValueError('关联患者不存在')
        return ('关联患者：' + json.dumps({k: patient.get(k) for k in ('patient_id', 'name', 'age', 'gender')},
                                          ensure_ascii=False))

    def _report_context(self, owner, payload, report=None):
        '''校验报告已核对并序列化报告内容；非报告模式返回空串。可传入已读报告复用。'''
        if payload.mode != 'report':
            return ''
        if report is None:
            # 复用已读报告，避免一次重复读库。
            report = self.store.get(owner, payload.report_id, 'report')
        if not report['confirmed']:
            raise ValueError('请先核对并确认报告')
        return '已核对报告：' + json.dumps(report['reading'], ensure_ascii=False)

    def _knowledge_context(self, owner, payload, history):
        '''提取最近提问与当前问题做知识检索，返回片段列表和检索依据；非知识模式返回空。'''
        if payload.mode != 'knowledge':
            return [], []
        # 取最近三条用户提问与当前问题拼接，向量化后做知识检索。
        questions = [m.content for m in history if isinstance(m, HumanMessage)][-3:]
        documents = self.knowledge.retriever(owner).invoke('\n'.join([*questions, payload.message]))
        references = [{**d.metadata, 'content': d.page_content} for d in documents]
        fragments = [f'[{i}] {r["source"]} 第{r["page"]}页：{r["content"]}' for i, r in enumerate(references, 1)]
        return fragments, references

    def prepare(self, state):
        '''解析数据'''
        payload, owner = state['payload'], state['owner']
        report = getattr(self, '_last_report', None)
        self._last_report = None  # 复用 _scope 已读取的报告，避免一次重复读库。
        context = [text for text in (self._patient_context(owner, payload),
                                     self._report_context(owner, payload, report)) if text]
        fragments, references = self._knowledge_context(owner, payload, state['history'])
        context.extend(fragments)
        return {'context': '\n'.join(context), 'references': references}

    def answer(self, state):
        '''调用大模型回答最终的答案'''
        mode = state['payload'].mode
        if mode == 'knowledge' and not state['references']:
            return {'result': {'answer': '当前资料库没有检索到相关内容。请先上传、核对并向量化相关资料，或换一个问题。',
                               'source_ids': [], 'follow_up_questions': []}}
        schema = {'triage': TriageAnswer, 'record': RecordAnswer, 'report': RecordAnswer,
                  'knowledge': CitedAnswer}.get(mode, DialogueAnswer)
        tasks = {'triage': '进行辅助分诊，危险症状提示及时就医，不能代替医生诊断。',
                 'record': '整理医生口述，生成待复核病历草稿。未提供的用药和检查留空。',
                 'report': '解释已核对报告，并整理待医生确认的病历草稿，不把异常值直接认定为疾病。核对表格与正文有差异时以表格为准，同时明确指出差异，不能混用数值。',
                 'knowledge': '仅根据本轮资料回答，句末用 [序号] 标注依据，source_ids 列出实际引用；资料不足明确说明。'}

        # 按模式选择输出 schema 与任务提示词，调用大模型做结构化回答。
        result = self.providers.structured(schema, tasks.get(mode, '自然地回答医疗辅助问题。'),
                                           state['context'] + '\n用户问题：' + state['payload'].message,
                                           history=state['history'])
        return {'result': result.model_dump()}

    def verify(self, state):
        """引用编号必须来自本轮检索，病历始终只是草稿。"""
        result = dict(state['result'])
        if state['payload'].mode == 'knowledge':
            # 知识模式下对引用编号做合法性校验清洗。
            result = self.knowledge.citations(result, state['references'])
        if state['payload'].mode in {'report', 'record'}:
            result['draft_only'] = True
        return {'result': result}

    def _scope(self, owner, payload):
        # 读取报告记录并缓存到 payload 挂载点之外的一次性局部，供后续 _report_context 复用。
        report = self.store.get(owner, payload.report_id, 'report') if payload.report_id else None
        self._last_report = report
        revision = report['revision'] if report else None
        # 返回会话作用域四要素：模式、患者、报告、版本。
        return [payload.mode, payload.patient_id, payload.report_id, revision]

    @staticmethod
    def _to_message(item):
        # 按角色把历史记录转换为 LangChain 消息对象。
        return (HumanMessage if item['role'] == 'user' else AIMessage)(content=item['content'])

    def _claim_session(self, owner, payload, scope):
        """在锁内原子地读取或新建会话并登记为回答中，随后立即释放锁。"""
        with self.store.lock:
            if payload.session_id:
                # 已有会话：读取并校验作用域是否一致。
                session = self.store.get(owner, payload.session_id, 'session')
                if session['scope'] != scope:
                    names = ('模式', '患者', '报告', '版本')
                    diff = '；'.join(f'{k}：{old}→{new}' for k, old, new in zip(names, session['scope'], scope) if old != new)
                    raise ValueError('患者、能力或报告版本已改变，请开始新对话（' + diff + '）')
            else:
                # 无会话号：以首条消息前 40 字作为标题新建会话。
                session = self.store.save(owner, 'session',
                                          {'scope': scope, 'messages': [], 'title': payload.message[:40]})
            sid = session['id']
            if sid in self.active:
                raise ValueError('该对话正在回答，请稍后再发送')
            self.active.add(sid)
            return sid, list(session['messages'])

    def _invoke(self, state, payload, history):
        """调用模型并逐条转发过程事件，最终返回结构化结果。"""
        if payload.mode == 'assistant':
            # 原 Agent 仍使用原来的真实工具调用；不另建规则路由。
            prepared = self.prepare(state)
            message = prepared['context'] + '\n用户问题：' + payload.message
            result = None
            for event in self.legacy_ai._agent_stream(message, history):
                if event['type'] == 'agent_result':
                    result = event['data']
                else:
                    yield event
            if not result:
                raise ValueError('助手暂未返回答复')
            return result
        # 非助手模式：走 LangGraph 流程产生结果。
        result = yield from self.graph_stream(state)
        return result

    def graph_stream(self, state):
        labels = {'context': '资料已准备，正在调用大模型', 'model': '模型已回复，正在检查结果',
                  'verify': '结果检查完成'}
        # 流式执行图，每跑完一个节点就转发一条进度事件。
        for update in self.graph.stream(state, stream_mode='updates'):
            for node, output in update.items():
                state.update(output)
                yield {'type': 'progress', 'message': labels[node]}
        return state['result']


    def stream(self, owner, payload):
        # 先确定会话作用域，再在锁内读取或新建会话。
        sid, messages = self._claim_session(owner, payload, self._scope(owner, payload))
        try:
            # 最近 12 条历史转换为 LangChain 消息，作为模型上下文。
            history = [self._to_message(m) for m in messages[-12:]]
            state = {'owner': owner, 'payload': payload, 'history': history}
            yield {'type': 'progress', 'message': '正在准备资料与对话上下文'}
            # 调用模型（助手模式走 Agent 流，其余走图流程）。
            result = yield from self._invoke(state, payload, history)
            # 把会话号等元信息并入结果，便于前端继续追踪会话。
            result.update(session_id=sid, patient_id=payload.patient_id, mode=payload.mode)
            messages = [*messages, {'role': 'user', 'content': payload.message},
                        {'role': 'assistant', 'content': result['answer'], 'result': result}][-12:]
            # 会话历史按模型上下文同样上限截断后写入，避免全量重写膨胀。
            self.store.update(owner, sid, messages=messages)
            yield {'type': 'result', 'data': result}
        finally:
            with self.store.lock:
                self.active.discard(sid)