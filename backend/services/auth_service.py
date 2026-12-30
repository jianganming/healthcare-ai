from hashlib import sha256  #用于加密
import secrets  #认证
from threading import Lock  #锁
import time
#会话名称
COOKIE_NAME = 'hospital_session'
#登录的失效
SESSION_SECONDS = 8 * 60 * 60

#认证服务
class AuthService:

    def __init__(self, repository):
        self.repository = repository
        self.sessions = {}
        self.lock = Lock()

    #用户登录成功，创建一个登录会话，token存到客户端
    def create(self, user: dict) -> str:
        #从认证中获取token
        token = secrets.token_urlsafe(32)
        # 先在锁内快照过期会话，锁外构建新字典，再锁内短临界区替换，缩短持锁时间。
        with self.lock:
            now = time.time()
            snapshot = {key: item for key, item in self.sessions.items() if item['expires'] > now}
        #把用户信息填充session中，并把token加密；会话内冗余一份用户信息，核验时免查库。
        digest = sha256(token.encode()).hexdigest()
        snapshot[digest] = {
            'username': user['username'], 'user_id': str(user['user_id']),
            'role': user['role'], 'name': user['name'],
            'expires': now + SESSION_SECONDS,
        }
        with self.lock:
            self.sessions = snapshot
        return token

    #根据token从session中获取用户
    def user(self, token: str) -> dict | None:
        if not token or len(token) > 200:
            return None
        #加密token
        digest = sha256(token.encode()).hexdigest()
        with self.lock:
            #加密后的toen从seesion中拿用户信息
            session = self.sessions.get(digest)
            if not session:
                return None
            #从seesion获取的时间是不是小于当前时间，说明登录超时
            if session['expires'] <= time.time():
                #移除seeesion用户信息
                self.sessions.pop(digest, None)
                return None
        # 会话中已带有用户信息时直接返回，避免每次受保护请求都查询数据库。
        if 'role' in session and 'name' in session:
            return {
                'username': session['username'],
                'role': session['role'],
                'name': session['name'],
                'user_id': session['user_id'],
            }
        # 兼容旧会话：会话记录中无用户信息时回退查库。
        user = self.repository.find_user(session['username'])
        if not user or str(user['user_id']) != session['user_id']:
            # 使当前登录令牌失效。
            self.revoke(token)
            return None
        return user

    def revoke(self, token: str):
        with self.lock:
            self.sessions.pop(sha256(token.encode()).hexdigest(), None)

    def revoke_user(self, user_id: str):
        target = str(user_id)
        # 先在锁内快照会话列表，锁外构建过滤后的新字典，再锁内短临界区替换，缩短持锁时间。
        with self.lock:
            items = list(self.sessions.items())
        kept = {key: item for key, item in items if item['user_id'] != target}
        with self.lock:
            self.sessions = kept
