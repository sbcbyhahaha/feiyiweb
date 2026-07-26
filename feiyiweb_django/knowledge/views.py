from django.http import JsonResponse
from django.views.decorators.http import require_GET

from . import retrieval
from .models import HeritageItem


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


@require_GET
def item(request):
    """GET /api/kg/item?id=123  或  ?name=皮影戏&category=传统戏剧
    返回单个非遗项目的完整详情 + 相近项目 + 子图，供 Web 详情抽屉与图谱联动使用。"""
    item_id = request.GET.get('id')
    name = request.GET.get('name')
    category = request.GET.get('category')

    obj = None
    if item_id:
        try:
            obj = HeritageItem.objects.get(id=int(item_id))
        except (TypeError, ValueError, HeritageItem.DoesNotExist):
            obj = None
    if obj is None and name:
        q = HeritageItem.objects.filter(name=name)
        if category:
            q = q.filter(category__name=category)
        obj = q.first()
    if obj is None:
        return JsonResponse({'success': False, 'error': '未找到该项目'}, status=404)

    try:
        related = retrieval.related_entities(obj.id, top_k=8)
    except Exception:
        related = []
    try:
        subgraph_data = retrieval.subgraph(obj.id)
    except Exception:
        subgraph_data = {'nodes': [], 'edges': []}

    return _ok({
        'id': obj.id,
        'name': obj.name,
        'name_en': obj.name_en,
        'category': obj.category.name if obj.category else None,
        'description': obj.description,
        'image_url': obj.image_url,
        'regions': list(obj.records.values_list('region__name', flat=True)),
        'batches': [str(b) for b in obj.records.values_list('batch', flat=True).distinct()],
        'protection_units': list(obj.records.values_list('protection_unit__name', flat=True).distinct()),
        'related': related,
        'subgraph': subgraph_data,
    })
