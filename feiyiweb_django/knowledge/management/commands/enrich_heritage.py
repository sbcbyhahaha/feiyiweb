import os
import json
import time
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import urllib.request
from django.conf import settings
from django.core.management.base import BaseCommand
from dotenv import load_dotenv

from knowledge.models import HeritageItem

# 兼容 .env 在 feiyiweb_django/ 或项目根 D:\feiyiweb\ 两种位置
for _p in [os.path.join(settings.BASE_DIR, '.env'),
           os.path.join(settings.BASE_DIR.parent, '.env')]:
    if os.path.exists(_p):
        load_dotenv(_p)

DEEPSEEK_API_KEY = os.getenv('DEEPSEEK_API_KEY')
DEEPSEEK_API_URL = 'https://api.deepseek.com/chat/completions'
DEEPSEEK_MODEL = os.getenv('DEEPSEEK_MODEL', 'deepseek-v4-flash')

SYSTEM_PROMPT = (
    "你是中国非物质文化遗产研究助手，熟悉国家级非物质文化遗产代表性项目。"
    "回答严谨，只基于公开常识，绝不编造具体传承人姓名、具体年份、具体获奖名称等细节。"
)

PROMPT_TMPL = """下面是某个中国非物质文化遗产项目的基本信息（来自国家非遗名录）：

项目名称：{name}
（现有英文译名：{name_en}）
类别：{category}
申报地区或单位：{regions}
公布批次：{batches}
保护单位：{units}

请完成两件事：
1. 用中文写一段 60-100 字的简介，介绍这个项目是什么、主要特点 / 表演形式 / 工艺 / 代表性内容（只写你确知的公开常识）。不要编造具体传承人的姓名、具体年份、具体获奖名称；不确定的内容不要写。
2. 给出该项目的标准英文译名 name_en（只写英文，例如 Peking Opera、Shadow Puppetry；若现有英文译名已经合理可直接沿用）。

若你确实不了解这个项目，description 输出空字符串 ""。

仅输出如下格式的 JSON，不要任何额外文字或解释：
{{"description": "中文简介", "name_en": "English Name"}}"""


def _extract_json(text):
    try:
        return json.loads(text)
    except Exception:
        pass
    i = text.find('{')
    j = text.rfind('}')
    if i >= 0 and j > i:
        try:
            return json.loads(text[i:j + 1])
        except Exception:
            return None
    return None


def call_deepseek(name, name_en, category, regions, batches, units):
    """返回 (description, name_en) 或 (None, error)。带 3 次重试。"""
    user = PROMPT_TMPL.format(
        name=name, name_en=name_en or '（无）', category=category or '（未知）',
        regions='、'.join(regions) or '（未知）',
        batches='、'.join(batches) or '（未知）',
        units='、'.join(units) or '（未知）',
    )
    body = {
        'model': DEEPSEEK_MODEL,
        'messages': [
            {'role': 'system', 'content': SYSTEM_PROMPT},
            {'role': 'user', 'content': user},
        ],
        'temperature': 0.3,
        'max_tokens': 320,
    }
    last_err = None
    for attempt in range(3):
        try:
            data = json.dumps(body).encode('utf-8')
            req = urllib.request.Request(
                DEEPSEEK_API_URL, data=data,
                headers={
                    'Content-Type': 'application/json',
                    'Authorization': f'Bearer {DEEPSEEK_API_KEY}',
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                res = json.loads(resp.read().decode('utf-8'))
                content = res['choices'][0]['message']['content']
            parsed = _extract_json(content)
            if not parsed:
                last_err = 'JSON 解析失败'
                time.sleep(1.2 * (attempt + 1))
                continue
            desc = (parsed.get('description') or '').strip()
            en = (parsed.get('name_en') or '').strip()
            if not desc and not en:
                return None, '模型返回空'
            return desc, en
        except Exception as e:
            last_err = f'{type(e).__name__}: {str(e)[:80]}'
            time.sleep(1.5 * (attempt + 1))
    return None, last_err


class Command(BaseCommand):
    help = '调用 DeepSeek 为非遗项目批量生成中文简介(description)与标准英文译名(name_en)，可断点续传。'

    def add_arguments(self, parser):
        parser.add_argument('--all', action='store_true',
                            help='处理全部项目（含已有 description 的）；默认只处理缺失的')
        parser.add_argument('--limit', type=int, default=0, help='最多处理 N 条（0=全部）')
        parser.add_argument('--offset', type=int, default=0, help='跳过前 N 条')
        parser.add_argument('--workers', type=int, default=4, help='并发线程数')
        parser.add_argument('--dry-run', action='store_true', help='只调用不写库')

    def handle(self, *args, **opts):
        if not DEEPSEEK_API_KEY:
            self.stderr.write('缺少 DEEPSEEK_API_KEY，无法生成。请检查 .env')
            return

        qs = HeritageItem.objects.all().order_by('id')
        if not opts['all']:
            qs = qs.filter(description__isnull=True) | qs.filter(description='')
        qs = qs.distinct()
        total = qs.count()
        self.stdout.write(f'待处理项目数（缺失简介）: {total}')

        items = list(qs[opts['offset']:opts['offset'] + opts['limit']]) if opts['limit'] else list(qs)
        self.stdout.write(f'本次处理: {len(items)} 条, workers={opts["workers"]}, dry_run={opts["dry_run"]}')

        results = {}          # id -> (desc, en)
        stats = {'ok': 0, 'fail': 0}
        lock = threading.Lock()

        def worker(it):
            regions = list(it.records.values_list('region__name', flat=True)[:6])
            batches = list({b for b in it.records.values_list('batch', flat=True) if b})[:6]
            units = list({u for u in it.records.values_list('protection_unit__name', flat=True) if u})[:6]
            desc, en = call_deepseek(it.name, it.name_en,
                                     it.category.name if it.category else None,
                                     regions, batches, units)
            with lock:
                if desc or en:
                    results[it.id] = (desc or '', en or '')
                    stats['ok'] += 1
                else:
                    stats['fail'] += 1
            return it.id

        with ThreadPoolExecutor(max_workers=opts['workers']) as ex:
            futs = [ex.submit(worker, it) for it in items]
            done = 0
            for f in as_completed(futs):
                f.result()
                done += 1
                if done % 25 == 0:
                    self.stdout.write(f'  进度 {done}/{len(items)}  ok={stats["ok"]} fail={stats["fail"]}')

        if opts['dry_run']:
            self.stdout.write('[dry-run] 不写库。样例：')
            for iid, (d, e) in list(results.items())[:5]:
                it = next(x for x in items if x.id == iid)
                self.stdout.write(f'  {it.name} -> en={e!r} desc={d[:40]!r}')
            return

        # 主线程统一写库，避免并发写冲突
        for it in items:
            if it.id in results:
                desc, en = results[it.id]
                if desc:
                    it.description = desc
                if en:
                    it.name_en = en
                it.save(update_fields=['description', 'name_en'])
        self.stdout.write(self.style.SUCCESS(
            f'完成：成功 {stats["ok"]} 条，失败 {stats["fail"]} 条，已写入数据库。'))
