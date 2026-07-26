import os
import json
import urllib.request

from django.conf import settings


class EmbeddingService:
    """可插拔的向量化服务。

    支持三种 provider（由环境变量 EMBEDDING_PROVIDER 切换）：
    - 'volcano'（默认，云端火山方舟 Doubao 嵌入）：密钥 DOUBAO_EMBEDDING_KEY，
      模型 DOUBAO_EMBEDDING_MODEL。注意：Doubao 文本嵌入模型已全线 Retiring，
      仅视觉多模态嵌入可用，且需先在控制台建推理接入点(ep-xxxx)。
    - 'openai'：OpenAI 兼容接口（OPENAI_API_KEY / OPENAI_EMBEDDING_MODEL）。
    - 'local'（本地离线，推荐）：使用 ModelScope 托管的 BGE 中文嵌入模型，
      零密钥、零外部请求、中文检索质量最优。模型由 LOCAL_EMBEDDING_MODEL 指定
      （默认 BAAI/bge-large-zh-v1.5），首次从 ModelScope 镜像下载到本地缓存。

    任何网络/密钥/未开通失败都返回 None，由调用方决定降级策略。
    """

    PROVIDER = os.getenv('EMBEDDING_PROVIDER', 'volcano').lower()

    # ---- volcano ----
    VOLCANO_URL = 'https://ark.cn-beijing.volces.com/api/v3/embeddings'
    VOLCANO_MODEL = os.getenv('DOUBAO_EMBEDDING_MODEL', 'doubao-embedding-vision-251215')
    EMBEDDING_KEY = os.getenv('DOUBAO_EMBEDDING_KEY') or os.getenv('DOUBAO_API_KEY')

    # ---- openai ----
    OPENAI_URL = 'https://api.openai.com/v1/embeddings'
    OPENAI_MODEL = os.getenv('OPENAI_EMBEDDING_MODEL', 'text-embedding-3-small')

    # ---- local (ModelScope BGE) ----
    LOCAL_MODEL = os.getenv('LOCAL_EMBEDDING_MODEL', 'BAAI/bge-large-zh-v1.5')
    LOCAL_CACHE = os.getenv('LOCAL_EMBEDDING_CACHE',
                            os.path.join(settings.BASE_DIR, 'models', 'embeddings'))
    # BGE 检索规范：query 端需加指令前缀（corpus 不加），可显著提升中文召回。
    BGE_QUERY_INSTRUCTION = '为这个句子生成表示以用于检索相关文章：'

    _local_model = None  # 懒加载缓存

    @classmethod
    def model_name(cls):
        if cls.PROVIDER == 'openai':
            return cls.OPENAI_MODEL
        if cls.PROVIDER == 'local':
            return cls.LOCAL_MODEL
        return cls.VOLCANO_MODEL

    @classmethod
    def embed(cls, text, is_query=False):
        if cls.PROVIDER == 'openai':
            return cls._embed_openai(text)
        if cls.PROVIDER == 'local':
            return cls._embed_local(text, is_query=is_query)
        return cls._embed_volcano(text)

    @classmethod
    def embed_many(cls, texts, is_query=False, batch_size=64):
        """批量向量化（local provider 下显著快于逐条 encode）。
        返回与 texts 等长的 list，失败项用 None 占位。"""
        if cls.PROVIDER != 'local':
            return [cls.embed(t, is_query=is_query) for t in texts]
        model = cls._get_local_model()
        if model is None:
            return [None] * len(texts)
        try:
            pre = (cls.BGE_QUERY_INSTRUCTION if is_query else '')
            inputs = [(pre + t) for t in texts]
            out = []
            for i in range(0, len(inputs), batch_size):
                chunk = inputs[i:i + batch_size]
                vecs = model.encode(chunk, normalize_embeddings=True,
                                     convert_to_numpy=True, show_progress_bar=False)
                out.extend(v.tolist() for v in vecs)
            return out
        except Exception:
            return [None] * len(texts)

    # ============ local (BGE via sentence-transformers) ============

    @classmethod
    def _get_local_model(cls):
        if cls._local_model is not None:
            return cls._local_model
        try:
            from sentence_transformers import SentenceTransformer
            from modelscope import snapshot_download
        except ImportError:
            return None
        try:
            local_dir = snapshot_download(cls.LOCAL_MODEL, cache_dir=cls.LOCAL_CACHE)
            # bge 系列 repo 内权重文件名可能为 model.safetensors / pytorch_model.bin
            cls._local_model = SentenceTransformer(local_dir)
        except Exception:
            cls._local_model = None
        return cls._local_model

    @classmethod
    def _embed_local(cls, text, is_query=False):
        model = cls._get_local_model()
        if model is None:
            return None
        try:
            inp = (cls.BGE_QUERY_INSTRUCTION + text) if is_query else text
            vec = model.encode(inp, normalize_embeddings=True, convert_to_numpy=True)
            return vec.tolist()
        except Exception:
            return None

    # ============ remote ============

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
