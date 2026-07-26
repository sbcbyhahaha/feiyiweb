from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import retrieval


def _ok(data, extra=None):
    return JsonResponse({'success': True, 'data': data, **(extra or {})})


@require_GET
def search(request):
    """GET /api/kg/search?q=皮影戏&k=10&emb=1
    语义 + 结构混合检索相似实体。"""
    q = request.GET.get('q', '')
    try:
        top_k = int(request.GET.get('k', 10))
    except ValueError:
        top_k = 10
    use_emb = request.GET.get('emb', '1') != '0'
    data = retrieval.search_entities(q, top_k=top_k, use_embeddings=use_emb)
    return _ok(data, {'query': q, 'count': len(data)})


@require_GET
def link(request):
    """GET /api/kg/link?q=川剧  -> 实体消歧/链接"""
    q = request.GET.get('q', '')
    return _ok(retrieval.link_entity(q))


@require_GET
def related(request):
    """GET /api/kg/related?entity=123&k=8  -> 多维度相似实体"""
    try:
        item_id = int(request.GET.get('entity'))
    except (TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 'invalid entity id'}, status=400)
    try:
        top_k = int(request.GET.get('k', 8))
    except ValueError:
        top_k = 8
    return _ok(retrieval.related_entities(item_id, top_k=top_k))


@require_GET
def subgraph(request):
    """GET /api/kg/subgraph?entity=123  -> 子图召回（图谱联动）"""
    try:
        item_id = int(request.GET.get('entity'))
    except (TypeError, ValueError):
        return JsonResponse({'success': False, 'error': 'invalid entity id'}, status=400)
    return _ok(retrieval.subgraph(item_id))
