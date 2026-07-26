import os
import json
import urllib.request

from django.conf import settings


class EmbeddingService:
    """可插拔的向量化服务。

    默认使用火山方舟(Volcano / Doubao) embedding。
    - 密钥：优先读 DOUBAO_EMBEDDING_KEY，缺省回退到 DOUBAO_API_KEY（与 chat/media 解耦）。
    - 模型：读 DOUBAO_EMBEDDING_MODEL（默认 doubao-embedding-vision-251215，
      因为火山方舟的文本嵌入模型已全部 Retiring，仅视觉多模态嵌入可用）。
    设置 EMBEDDING_PROVIDER=openai 可切换到 OpenAI 兼容接口。
    任何网络/密钥/未开通失败都返回 None，由调用方决定降级策略。
    """

    PROVIDER = os.getenv('EMBEDDING_PROVIDER', 'volcano').lower()
    VOLCANO_URL = 'https://ark.cn-beijing.volces.com/api/v3/embeddings'
    # 注：火山方舟的文本嵌入模型(doubao-embedding-*-text-*)已全面 Retiring(下线)，
    # 当前可用的是视觉多模态嵌入模型(可同时吃文本/图片，text 输入也能产出向量)。
    # 默认指向 vision-251215；若用户开通了其它模型，改 DOUBAO_EMBEDDING_MODEL 即可。
    VOLCANO_MODEL = os.getenv('DOUBAO_EMBEDDING_MODEL', 'doubao-embedding-vision-251215')
    # embedding 专用 key（独立变量，避免影响 chat/media 使用的 DOUBAO_API_KEY）
    EMBEDDING_KEY = os.getenv('DOUBAO_EMBEDDING_KEY') or os.getenv('DOUBAO_API_KEY')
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
            resp = cls._post(cls.VOLCANO_URL, cls.EMBEDDING_KEY,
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
