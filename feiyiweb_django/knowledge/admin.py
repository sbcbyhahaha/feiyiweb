from django.contrib import admin

from .models import (Category, Region, ProtectionUnit, HeritageItem,
                     HeritageRecord, EntityEmbedding)

for m in (Category, Region, ProtectionUnit, HeritageItem, HeritageRecord, EntityEmbedding):
    admin.site.register(m)
