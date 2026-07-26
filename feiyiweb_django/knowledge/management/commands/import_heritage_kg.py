import os
import json

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from knowledge.models import (Category, Region, ProtectionUnit,
                               HeritageItem, HeritageRecord, EntityEmbedding)
from knowledge.services import EmbeddingService
from knowledge import retrieval


class Command(BaseCommand):
    help = '将 static/data/intangible_heritage_data.json 导入知识图谱库（knowledge 应用）'

    def add_arguments(self, parser):
        parser.add_argument(
            '--with-embeddings', action='store_true',
            help='同时生成并入库实体向量（需网络/密钥，失败自动跳过并降级）')

    def handle(self, *args, **opts):
        path = os.path.join(settings.BASE_DIR, 'static', 'data', 'intangible_heritage_data.json')
        if not os.path.exists(path):
            self.stderr.write(f'未找到数据文件: {path}')
            return

        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        stats = {'category': 0, 'region': 0, 'unit': 0, 'item': 0, 'record': 0}
        with transaction.atomic():
            self._walk(data, stats)

        self.stdout.write(self.style.SUCCESS(
            f"导入完成 -> 类别 {stats['category']} / 地区 {stats['region']} / "
            f"保护单位 {stats['unit']} / 项目 {stats['item']} / 记录(边) {stats['record']}"))

        if opts['with_embeddings']:
            self._embed_all()

    # ------------------------------------------------------------------ #
    def _walk(self, node, stats, current_category=None):
        if not isinstance(node, dict):
            return
        children = node.get('children') or []
        has_records = bool(node.get('records'))

        # 叶子或含 records 的节点 -> 视为非遗项目
        if has_records or not children:
            self._process_item(node, current_category, stats)
            for child in children:               # 极少数项目下还挂子项
                self._walk(child, stats, current_category)
            return

        # 含 children 且不含 records -> 视为类别
        cat, created = Category.objects.get_or_create(name=node['name'])
        if created:
            stats['category'] += 1
        if node.get('name_en') and not cat.name_en:
            cat.name_en = node['name_en']
            cat.save()
        for child in children:
            self._walk(child, stats, cat)

    def _process_item(self, node, category, stats):
        name = (node.get('name') or '').strip()
        if not name:
            return
        item, created = HeritageItem.objects.get_or_create(
            name=name, defaults={'name_en': (node.get('name_en') or '').strip(),
                                 'category': category})
        if created:
            stats['item'] += 1
        else:
            if category and not item.category:
                item.category = category
            if node.get('name_en') and not item.name_en:
                item.name_en = node['name_en'].strip()
            if item.category_id != (category.id if category else None) or node.get('name_en'):
                item.save()

        for rec in (node.get('records') or []):
            region_name = (rec.get('申报地区或单位') or '').strip()
            unit_name = (rec.get('保护单位') or '').strip()
            batch = (rec.get('公布时间') or '').strip()
            if not region_name or not unit_name:
                continue
            region, rc = Region.objects.get_or_create(name=region_name)
            unit, uc = ProtectionUnit.objects.get_or_create(name=unit_name)
            if rc:
                stats['region'] += 1
            if uc:
                stats['unit'] += 1
            _, made = HeritageRecord.objects.get_or_create(
                item=item, region=region, protection_unit=unit, batch=batch)
            if made:
                stats['record'] += 1

    # ------------------------------------------------------------------ #
    def _item_text(self, item):
        parts = [item.name]
        if item.name_en:
            parts.append(item.name_en)
        if item.category:
            parts.append(item.category.name)
        parts += list(item.records.values_list('region__name', flat=True))
        return ' '.join(p for p in parts if p)

    def _embed_all(self):
        model = f"{EmbeddingService.PROVIDER}:{EmbeddingService.model_name()}"
        items = list(HeritageItem.objects.all())
        if not items:
            self.stdout.write('  无实体可向量化')
            return
        texts = [self._item_text(it) for it in items]
        self.stdout.write(f'  正在批量向量化 {len(items)} 个实体 (model={model}) ...')
        vecs = EmbeddingService.embed_many(texts, is_query=False, batch_size=64)
        count = 0
        for it, vec in zip(items, vecs):
            if vec is None:
                self.stderr.write('  向量生成失败，请检查本地模型/依赖；已跳过本批')
                break
            EntityEmbedding.objects.update_or_create(
                entity_type='item', entity_id=it.id, model=model, language='zh',
                defaults={'vector': vec, 'text': self._item_text(it)})
            count += 1
        retrieval.clear_embedding_cache()   # 向量已更新，使检索缓存失效
        self.stdout.write(self.style.SUCCESS(f'向量入库: {count} 条 (model={model})'))
