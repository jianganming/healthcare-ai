import json

from backend.multimodal import config
from backend.multimodal.store import Store
from backend.multimodal.providers import Providers
from backend.multimodal.reports import Reports
from backend.multimodal.speech import Speech
from backend.multimodal.knowledge import Knowledge
from backend.multimodal.chat import Conversations
from backend.multimodal.education import Education

class MultimodalService:

    def __init__(self, repository, ai, directory=None, providers=None, encoder=None):
        """允许注入模型和存储，生产入口复用现有患者与 Agent 对象。"""
        self.store = Store(directory or config.DATA_DIR)
        self.providers = providers or Providers()
        self.recover()
        self.reports = Reports(self.store, self.providers)
        self.speech = Speech(self.store, self.providers)
        self.knowledge = Knowledge(self.store, self.providers, encoder)
        self.chat = Conversations(self.store, self.providers, self.knowledge, repository, ai)
        self.education = Education(self.store, self.providers, self.knowledge, speech=self.speech)

    def recover(self):
        """单进程重启后恢复中断状态；远端任务编号存在时继续查询。"""
        with self.store.connection() as conn:
            rows = conn.execute("SELECT owner,id,kind,payload FROM objects WHERE kind IN ('job','document')").fetchall()
        # 一次取全部 payload 后仅对确需恢复的条目写库，跳过无需恢复的记录。
        for row in rows:
            item = {**json.loads(row['payload'])}
            if row['kind'] == 'document' and item['status'] == 'processing':
                self.store.update(row['owner'], row['id'], status='failed', error='上次向量化中断，请重新确认并向量化')
            elif row['kind'] == 'job' and item['status'] in {'queued', 'running', 'submitting', 'checking',
                                                             'composing'}:
                if item.get('request_id'):
                    status, message = 'waiting', '已恢复远端编号，点击刷新继续查询'
                elif item['status'] == 'submitting':
                    status, message = 'uncertain', '提交时服务中断，请先到提供方核对，避免重复提交'
                else:
                    status, message = 'failed', '上次本地处理中断，可重新生成'
                self.store.update(row['owner'], row['id'], status=status, message=message)

    def close(self):
        """释放后台线程，存储连接由各操作自行关闭。"""
        self.education.close()