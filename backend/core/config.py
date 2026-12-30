import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"
DATA_DIR = BACKEND_DIR / "data"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"

# Resolve .env from the project root, independent of the current working dir.
load_dotenv(PROJECT_DIR / ".env")

APP_NAME = os.getenv("APP_NAME", "仁心医院智慧医疗平台")
APP_HOST = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT = int(os.getenv("APP_PORT", "8000"))
DEBUG = os.getenv("DEBUG", "false").lower() == "true"

MYSQL_URI = os.getenv("MYSQL_URI_1")

# 未使用：库名由 mysql_health() 直接读 engine.url.database，未单独引用该变量。
# MYSQL_DATABASE = os.getenv("MYSQL_DATABASE")

MONGODB_URI = os.getenv("MONGODB_URI")
MONGODB_DB = os.getenv("MONGODB_DB")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME")
MODEL_TEMPERATURE = float(os.getenv("MODEL_TEMPERATURE"))
USE_LLM = os.getenv("USE_LLM").lower() == "true"

KNOWLEDGE_INDEX_DIR = Path(os.getenv("KNOWLEDGE_INDEX_DIR", str(DATA_DIR / "knowledge_index")))
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "openai")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "")
EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL") or os.getenv("SILICON_FLOW_BASE_URL", "")
EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY") or os.getenv("SILICON_FLOW_API_KEY", "")

