import math
from collections import defaultdict

from django.db.models import Q

from .models import (HeritageItem, HeritageRecord, EntityEmbedding)
from .services import EmbeddingService


def _cosine(a, b):
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def search_entities(query, top_k=10, use_embeddings=True):
    """语义 + 结构混合检索。
    返回 [{id,name,name_en,category,regions,batches,score,semantic_score}]。
    无向量时自动降级为名称/类别匹配（仍可用）。"""
    query = (query or '').strip()
    if not query:
        return []

    # 1) 向量语义召回
    emb_scores = {}
    if use_embeddings:
        qvec = EmbeddingService.embed(query, is_query=True)
        if qvec:
            for e in EntityEmbedding.objects.filter(entity_type='item', language='zh'):
                emb_scores[e.entity_id] = _cosine(qvec, e.vector)

    # 2) 关键词/类别召回
    name_hits = set(HeritageItem.objects.filter(
        Q(name__icontains=query) | Q(name_en__icontains=query)
    ).values_list('id', flat=True))
    cat_hits = set(HeritageItem.objects.filter(
        category__name__icontains=query).values_list('id', flat=True))

    cand_ids = set(emb_scores.keys()) | name_hits | cat_hits
    if not cand_ids:
        return []

    items = {it.id: it for it in HeritageItem.objects.filter(id__in=cand_ids)}
    ql = query.lower()

    results = []
    for iid, it in items.items():
        s_emb = emb_scores.get(iid, 0.0)
        s_name = 1.0 if (query in (it.name or '') or ql in (it.name_en or '').lower()) else 0.0
        score = s_emb * 0.7 + s_name * 0.3
        results.append({
            'id': it.id,
            'name': it.name,
            'name_en': it.name_en,
            'category': it.category.name if it.category else None,
            'regions': list(it.records.values_list('region__name', flat=True)[:5]),
            'batches': list(it.records.values_list('batch', flat=True).distinct()[:5]),
            'score': round(score, 4),
            'semantic_score': round(s_emb, 4),
        })

    results.sort(key=lambda r: r['score'], reverse=True)
    return results[:top_k]


def link_entity(query, top_k=5):
    """实体链接/消歧：把 query 对齐到标准非遗项目节点。"""
    q = (query or '').strip()
    if not q:
        return []
    exact = HeritageItem.objects.filter(name=q).first()
    contains = list(HeritageItem.objects.filter(
        Q(name__icontains=q) | Q(name_en__icontains=q)).exclude(name=q)[:top_k])
    out = ([exact] if exact else []) + contains
    return [{'id': it.id, 'name': it.name, 'name_en': it.name_en,
             'category': it.category.name if it.category else None}
            for it in out[:top_k]]


def related_entities(item_id, top_k=8):
    """多维度相似：同分类 / 同地区 / 同保护单位 / 同批次。"""
    try:
        item = HeritageItem.objects.get(id=item_id)
    except HeritageItem.DoesNotExist:
        return []

    scores = defaultdict(int)
    if item.category_id:
        for oid in HeritageItem.objects.filter(category_id=item.category_id)\
                .exclude(id=item.id).values_list('id', flat=True):
            scores[oid] += 1
    region_ids = list(item.records.values_list('region_id', flat=True))
    if region_ids:
        for oid in HeritageRecord.objects.filter(region_id__in=region_ids)\
                .exclude(item_id=item.id).values_list('item_id', flat=True):
            scores[oid] += 1
    unit_ids = list(item.records.values_list('protection_unit_id', flat=True))
    if unit_ids:
        for oid in HeritageRecord.objects.filter(protection_unit_id__in=unit_ids)\
                .exclude(item_id=item.id).values_list('item_id', flat=True):
            scores[oid] += 1
    batches = list(item.records.values_list('batch', flat=True).distinct())
    if batches:
        for oid in HeritageRecord.objects.filter(batch__in=batches)\
                .exclude(item_id=item.id).values_list('item_id', flat=True):
            scores[oid] += 1

    related = []
    for oid, sc in sorted(scores.items(), key=lambda x: -x[1])[:top_k]:
        o = HeritageItem.objects.get(id=oid)
        related.append({'id': o.id, 'name': o.name,
                        'category': o.category.name if o.category else None,
                        'shared_dimensions': sc})
    return related


def subgraph(item_id, neighbor_limit=10):
    """子图召回：以 item 为中心，返回节点 + 边（供知识图谱联动高亮）。"""
    try:
        center = HeritageItem.objects.get(id=item_id)
    except HeritageItem.DoesNotExist:
        return {'nodes': [], 'edges': []}

    nodes = {center.id: {'id': center.id, 'name': center.name, 'type': 'item', 'center': True}}
    edges = []
    seen = set()

    for rec in center.records.all():
        for nid, nname, ntype in [(rec.region_id, rec.region.name, 'region'),
                                  (rec.protection_unit_id, rec.protection_unit.name, 'unit')]:
            if nid not in nodes:
                nodes[nid] = {'id': nid, 'name': nname, 'type': ntype}
            key = ('r', center.id, nid)
            if key not in seen:
                edges.append({'source': center.id, 'target': nid, 'label': ntype, 'batch': rec.batch})
                seen.add(key)
        for oid in HeritageRecord.objects.filter(region=rec.region)\
                .exclude(item_id=center.id).values_list('item_id', flat=True)[:neighbor_limit]:
            if oid not in nodes:
                o = HeritageItem.objects.get(id=oid)
                nodes[oid] = {'id': oid, 'name': o.name, 'type': 'item'}
            key = ('n', center.id, oid)
            if key not in seen:
                edges.append({'source': center.id, 'target': oid, 'label': '同地区', 'batch': rec.batch})
                seen.add(key)

    return {'nodes': list(nodes.values()), 'edges': edges}
