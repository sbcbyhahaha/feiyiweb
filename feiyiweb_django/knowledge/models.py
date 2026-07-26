from django.db import models


class Category(models.Model):
    """非遗类别（如 民间文学 / 传统音乐 …），图谱的一级节点。"""
    name = models.CharField(max_length=100, verbose_name='类别名称', unique=True)
    name_en = models.CharField(max_length=100, verbose_name='英文名称', blank=True)
    order = models.IntegerField(default=0, verbose_name='排序')

    class Meta:
        verbose_name = '非遗类别'
        verbose_name_plural = '非遗类别'
        ordering = ['order']

    def __str__(self):
        return self.name


class Region(models.Model):
    """申报地区或单位（行政区划），图谱节点，可多对多关联到项目。"""
    name = models.CharField(max_length=200, verbose_name='地区名称', unique=True)
    name_en = models.CharField(max_length=200, verbose_name='英文名称', blank=True)

    class Meta:
        verbose_name = '申报地区'
        verbose_name_plural = '申报地区'

    def __str__(self):
        return self.name


class ProtectionUnit(models.Model):
    """保护单位，图谱节点，可多对多关联到项目。"""
    name = models.CharField(max_length=200, verbose_name='保护单位名称', unique=True)
    name_en = models.CharField(max_length=200, verbose_name='英文名称', blank=True)

    class Meta:
        verbose_name = '保护单位'
        verbose_name_plural = '保护单位'

    def __str__(self):
        return self.name


class HeritageItem(models.Model):
    """非遗项目实体。一个项目可关联多个地区/保护单位/批次（见 HeritageRecord）。"""
    name = models.CharField(max_length=200, verbose_name='项目名称', unique=True)
    name_en = models.CharField(max_length=200, verbose_name='英文名称', blank=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True,
                                 verbose_name='所属类别')
    description = models.TextField(blank=True, verbose_name='项目简介')
    image_url = models.CharField(max_length=500, blank=True, verbose_name='图片链接')

    class Meta:
        verbose_name = '非遗项目'
        verbose_name_plural = '非遗项目'

    def __str__(self):
        return self.name


class HeritageRecord(models.Model):
    """结表：连接 项目-地区-保护单位-批次，是图谱关系边（同地区/同单位/同批次）的数据来源。"""
    item = models.ForeignKey(HeritageItem, on_delete=models.CASCADE, related_name='records',
                             verbose_name='非遗项目')
    region = models.ForeignKey(Region, on_delete=models.CASCADE, verbose_name='申报地区')
    protection_unit = models.ForeignKey(ProtectionUnit, on_delete=models.CASCADE, verbose_name='保护单位')
    batch = models.CharField(max_length=50, verbose_name='公布批次', blank=True)

    class Meta:
        verbose_name = '非遗记录'
        verbose_name_plural = '非遗记录'
        unique_together = ('item', 'region', 'protection_unit', 'batch')

    def __str__(self):
        return f'{self.item.name} @ {self.region.name}'


class EntityEmbedding(models.Model):
    """实体向量，用于语义相似检索。向量存为 JSON 数组（SQLite 友好）。"""
    ENTITY_TYPES = (
        ('category', '类别'),
        ('region', '地区'),
        ('unit', '保护单位'),
        ('item', '非遗项目'),
    )
    entity_type = models.CharField(max_length=20, choices=ENTITY_TYPES)
    entity_id = models.IntegerField()
    model = models.CharField(max_length=100, verbose_name='向量模型')
    vector = models.JSONField(verbose_name='向量')
    text = models.TextField(blank=True, verbose_name='用于向量化的文本')
    language = models.CharField(max_length=10, default='zh')

    class Meta:
        verbose_name = '实体向量'
        verbose_name_plural = '实体向量'
        unique_together = ('entity_type', 'entity_id', 'model', 'language')

    def __str__(self):
        return f'{self.entity_type}:{self.entity_id} ({self.model})'
