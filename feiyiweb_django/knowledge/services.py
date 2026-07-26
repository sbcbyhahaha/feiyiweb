import os
import json
import urllib.request

from django.conf import settings


class EmbeddingService:
    """可插拔的向量化服务。

    默认使用火山方舟(Volcano / Doubao) embedding，复用项目已有的 DOUBAO_API_KEY；
    可通过环境变量 DOUBAO_EMBEDDING_MODEL 调整模型。
    设置 EMBEDDING_PROVIDER=openai 可切换到 OpenAI 兼容接口。
    任何网络/密钥失败都返回 None，由调用方决定降级策略。
    """

    PROVIDER = os.getenv('EMBEDDING_PROVIDER', 'volcano').lower()
    VOLCANO_URL = 'https://ark.cn-beijing.volces.com/api/v3/embeddings'
    VOLCANO_MODEL = os.getenv('DOUBAO_EMBEDDING_MODEL', 'doubao-embedding-large-text-240915')
    OPENAI_URL = 'https://api.openai.com/v1/embeddings'
    OPENAI_MODEL = os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small')

    @classmethod
    def model_name(cls):
        return cls.VOLCANO_MODEL if cls.PROVIDER == 'volcano' else cls.OPENAI_MODEL

    @classmethod
    def embed(cls, text):
        if cls.PROVIDER == 'openai':
            return cls._embed_openai(text)
        return cls._embed_volcano(text)

    @classmethod
    def _post(cls, url, api_key, body):
        if not api_key:
            return None
        data = json.dumps(body).encode('utf-8')
        req = urllib.request.Request(
            url, data=data,
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {api_key}'},
            method='POST')
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode('utf-8'))

    @classmethod
    def _embed_volcano(cls, text):
        try:
            resp = cls._post(cls.VOLCANO_URL, os.getenv('DOUBAO_API_KEY'),
                             {'model': cls.VOLCANO_MODEL, 'input': text})
            return resp.get('data', [{}])[0].get('embedding') if resp else None
        except Exception:
            return None

    @classmethod
    def _embed_openai(cls, text):
        try:
            resp = cls._post(cls.OPENAI_URL, os.getenv('OPENAI_API_KEY'),
                             {'model': cls.OPENAI_MODEL, 'input': text})
            return resp.get('data', [{}])[0].get('embedding') if resp else None
        except Exception:
            return None
