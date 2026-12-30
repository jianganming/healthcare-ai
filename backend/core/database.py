from functools import lru_cache
from pymongo import MongoClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from .config import MONGODB_DB, MONGODB_URI, MYSQL_URI

#mysql连接
@lru_cache(maxsize=1)
def get_mysql_engine() -> Engine:
    return create_engine(
        MYSQL_URI,
        echo=False,
        pool_pre_ping=True,
        pool_recycle=3600,
        future=True,
    )

#mongodb连接
@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:
    return MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)

#获取medical_assistant库
def get_mongo_database():
    mongoClient =  get_mongo_client()
    return mongoClient[MONGODB_DB]