// kg-explorer.js — Phase 3 图谱探索器：语义搜索 + 详情抽屉 + 图谱联动 + 对话式导航
(function () {
    const COLORS = {
        '民间文学': '#FF6B6B', '传统音乐': '#FF9F43', '传统舞蹈': '#FECA57',
        '传统戏剧': '#48DBFB', '曲艺': '#FF6FB7', '传统体育、游艺与杂技': '#A29BFE',
        '传统美术': '#55E6C1', '传统技艺': '#FD79A8', '传统医药': '#00CEC9', '民俗': '#6C5CE7'
    };
    const CATEGORY_EN_MAP = {
        '民间文学': 'Folk Literature', '传统音乐': 'Traditional Music', '传统舞蹈': 'Traditional Dance',
        '传统戏剧': 'Traditional Drama', '曲艺': 'Quyi',
        '传统体育、游艺与杂技': 'Traditional Sports, Games & Acrobatics',
        '传统美术': 'Traditional Fine Arts', '传统技艺': 'Traditional Crafts',
        '传统医药': 'Traditional Medicine', '民俗': 'Folk Customs'
    };

    let drawer, backdrop, searchInput, searchResults;
    let graphReady = false;
    let pendingFocus = null;   // 来自 ?focus= 的待处理 id
    let lastDetail = null;     // 当前抽屉展示的详情，图谱就绪后用于补高亮

    function tt(k) { return (window.i18n && window.i18n.t) ? window.i18n.t(k) : k; }
    function escapeHtml(str) {
        if (!str) return '';
        return String(str).replace(/[&<>"]/g, function (m) {
            if (m === '&') return '&amp;';
            if (m === '<') return '&lt;';
            if (m === '>') return '&gt;';
            return m === '"' ? '&quot;' : m;
        });
    }
    function catColor(cat) {
        const key = (window.i18n && window.i18n.getLang && window.i18n.getLang() === 'en')
            ? (CATEGORY_EN_MAP[cat] || cat) : cat;
        return COLORS[cat] || COLORS[key] || '#c9a96e';
    }

    function init() {
        drawer = document.getElementById('kgDrawer');
        backdrop = document.getElementById('kgDrawerBackdrop');
        searchInput = document.getElementById('kgSearchInput');
        searchResults = document.getElementById('kgSearchResults');
        if (!drawer || !searchInput) return; // 仅图谱页有效

        backdrop.addEventListener('click', closeDrawer);
        document.getElementById('kgDrawerClose').addEventListener('click', closeDrawer);
        document.addEventListener('keydown', e => { if (e.key === 'Escape') closeDrawer(); });

        let debounce;
        searchInput.addEventListener('input', () => {
            clearTimeout(debounce);
            debounce = setTimeout(runSearch, 300);
        });
        searchInput.addEventListener('keydown', e => {
            if (e.key === 'Enter') { clearTimeout(debounce); runSearch(); }
        });
        const sb = document.getElementById('kgSearchBtn');
        if (sb) sb.addEventListener('click', () => { clearTimeout(debounce); runSearch(); });

        // 暴露给 chat.js 的全局入口（引用芯片点击跳转）
        window.KgExplorer = { openItemById, openItemByName, askFeifei };

        // 图谱就绪事件（由 knowledge-graph.html 内联脚本派发）
        document.addEventListener('kg:ready', onGraphReady);
        if (window.kgGraphApi) onGraphReady();

        // 处理 ?focus= 深链
        const focus = new URLSearchParams(location.search).get('focus');
        if (focus) {
            pendingFocus = focus;
            if (graphReady) openItemById(focus);
        }
    }

    function onGraphReady() {
        graphReady = true;
        if (pendingFocus) { const f = pendingFocus; pendingFocus = null; openItemById(f); }
        else if (lastDetail) highlightInGraph(lastDetail);
    }

    // ---------------- 语义搜索 ----------------
    async function runSearch() {
        const q = searchInput.value.trim();
        if (!q) { searchResults.style.display = 'none'; searchResults.innerHTML = ''; return; }
        searchResults.style.display = 'block';
        searchResults.innerHTML = '<div class="kg-loading"><i class="fas fa-spinner fa-pulse"></i> 正在语义检索…</div>';
        try {
            const res = await fetch('/api/kg/search?q=' + encodeURIComponent(q) + '&k=8');
            const data = await res.json();
            if (!data.success || !data.data || !data.data.length) {
                searchResults.innerHTML = '<div class="kg-empty">没有找到相关非遗项目，换个说法试试～</div>';
                return;
            }
            renderResults(data.data);
        } catch (e) {
            searchResults.innerHTML = '<div class="kg-empty">检索出错了，请稍后再试</div>';
        }
    }

    function renderResults(list) {
        let html = '<div class="kg-results-label">🔍 语义检索到 ' + list.length + ' 个相关项目</div>';
        html += list.map(cardHtml).join('');
        searchResults.innerHTML = html;

        searchResults.querySelectorAll('.kg-card').forEach(card => {
            const id = card.dataset.id, name = card.dataset.name;
            const detailBtn = card.querySelector('.kg-card-detail');
            if (detailBtn) detailBtn.addEventListener('click', () => openItemById(id));
            const askBtn = card.querySelector('.kg-card-ask');
            if (askBtn) askBtn.addEventListener('click', () => askFeifei(name));
            const relToggle = card.querySelector('.kg-card-rel-toggle');
            const relBox = card.querySelector('.kg-card-rel');
            if (relToggle && relBox) {
                relToggle.addEventListener('click', async () => {
                    if (relBox.dataset.loaded) {
                        relBox.style.display = relBox.style.display === 'none' ? 'block' : 'none';
                        return;
                    }
                    relBox.innerHTML = '<span class="kg-loading-sm">加载相近项目中…</span>';
                    try {
                        const r = await fetch('/api/kg/related?entity=' + id + '&k=6');
                        const d = await r.json();
                        if (d.success && d.data && d.data.length) {
                            relBox.innerHTML = d.data.map(x =>
                                '<span class="kg-rel-chip" data-id="' + x.id + '">' + escapeHtml(x.name) + '</span>'
                            ).join('');
                            relBox.querySelectorAll('.kg-rel-chip').forEach(c =>
                                c.addEventListener('click', () => openItemById(c.dataset.id)));
                        } else {
                            relBox.innerHTML = '<span class="kg-empty-sm">暂无相近项目</span>';
                        }
                    } catch (e) {
                        relBox.innerHTML = '<span class="kg-empty-sm">加载失败</span>';
                    }
                    relBox.dataset.loaded = '1';
                    relBox.style.display = 'block';
                });
            }
        });
    }

    function cardHtml(r) {
        const badge = r.category
            ? '<span class="kg-card-badge" style="background:' + catColor(r.category) + '">' + escapeHtml(r.category) + '</span>'
            : '';
        const regions = (r.regions || []).slice(0, 3).join('、');
        const score = Math.round((r.semantic_score || 0) * 100);
        return '' +
            '<div class="kg-card" data-id="' + r.id + '" data-name="' + escapeHtml(r.name) + '">' +
                '<div class="kg-card-head">' +
                    '<div class="kg-card-name">' + escapeHtml(r.name) +
                        (r.name_en ? ' <span class="kg-card-en">' + escapeHtml(r.name_en) + '</span>' : '') +
                    '</div>' + badge +
                '</div>' +
                (regions ? '<div class="kg-card-regions">📍 ' + escapeHtml(regions) + '</div>' : '') +
                (r.description ? '<div class="kg-card-desc">' + escapeHtml(r.description.slice(0, 46)) + (r.description.length > 46 ? '…' : '') + '</div>' : '') +
                '<div class="kg-card-score"><span>语义匹配</span>' +
                    '<span class="kg-bar"><span class="kg-bar-fill" style="width:' + score + '%"></span></span>' +
                    '<span class="kg-score-num">' + score + '%</span></div>' +
                '<div class="kg-card-actions">' +
                    '<button class="kg-card-detail">📖 详情</button>' +
                    '<button class="kg-card-ask">💬 问菲菲</button>' +
                    '<button class="kg-card-rel-toggle">🔗 相近项目</button>' +
                '</div>' +
                '<div class="kg-card-rel" style="display:none"></div>' +
            '</div>';
    }

    // ---------------- 详情抽屉 ----------------
    async function openItemById(id) {
        const num = parseInt(id, 10);
        if (!num) return;
        let detail = null;
        try {
            const res = await fetch('/api/kg/item?id=' + num);
            const data = await res.json();
            if (data.success) detail = data.data;
        } catch (e) { /* ignore */ }
        if (!detail) { openMiniTip('没有找到这个项目的信息'); return; }
        renderDrawer(detail);
    }

    async function openItemByName(name, category) {
        if (!name) return;
        let detail = null;
        try {
            const qs = new URLSearchParams({ name: name });
            if (category) qs.set('category', category);
            const res = await fetch('/api/kg/item?' + qs.toString());
            const data = await res.json();
            if (data.success) detail = data.data;
        } catch (e) { /* ignore */ }
        if (!detail) { openMiniTip('图谱里还没收录「' + name + '」'); return; }
        renderDrawer(detail);
    }

    function renderDrawer(d) {
        lastDetail = d;
        const relatedHtml = (d.related && d.related.length)
            ? d.related.map(x => '<span class="kg-rel-chip" data-id="' + x.id + '">' + escapeHtml(x.name) + '</span>').join('')
            : '<span class="kg-empty-sm">暂无相近项目</span>';
        const regions = (d.regions || []).join('、') || '—';
        const units = (d.protection_units || []).join('、') || '—';
        const batches = (d.batches || []).join('、') || '—';
        const badge = d.category
            ? '<span class="kg-card-badge" style="background:' + catColor(d.category) + '">' + escapeHtml(d.category) + '</span>'
            : '';
        const desc = d.description
            ? '<p class="kg-drawer-desc">' + escapeHtml(d.description) + '</p>' +
              '<p class="kg-drawer-ai-note">🤖 简介由 AI 基于公开资料整理，仅供参考</p>'
            : '<p class="kg-drawer-desc kg-muted">图谱中暂无该项目的文字简介，可向菲菲提问试试～</p>';

        const body = drawer.querySelector('.kg-drawer-body');
        body.innerHTML = '' +
            '<div class="kg-drawer-title">' + escapeHtml(d.name) +
                (d.name_en ? ' <span class="kg-drawer-en">' + escapeHtml(d.name_en) + '</span>' : '') + '</div>' +
            badge +
            desc +
            '<div class="kg-drawer-section"><div class="kg-sec-label">📍 申报地区</div><div>' + escapeHtml(regions) + '</div></div>' +
            '<div class="kg-drawer-section"><div class="kg-sec-label">🏛 保护单位</div><div>' + escapeHtml(units) + '</div></div>' +
            '<div class="kg-drawer-section"><div class="kg-sec-label">🗓 公布批次</div><div>' + escapeHtml(batches) + '</div></div>' +
            '<div class="kg-drawer-section"><div class="kg-sec-label">🔗 相近项目（同分类 / 同地区 / 同单位）</div>' +
                '<div class="kg-rel-wrap">' + relatedHtml + '</div></div>' +
            '<button class="kg-drawer-ask">💬 问菲菲关于「' + escapeHtml(d.name) + '」</button>';

        // 交互绑定
        body.querySelector('.kg-drawer-ask').addEventListener('click', () => askFeifei(d.name));
        body.querySelectorAll('.kg-rel-chip[data-id]').forEach(c =>
            c.addEventListener('click', () => openItemById(c.dataset.id)));

        drawer.classList.add('open');
        backdrop.classList.add('show');
        highlightInGraph(d);
    }

    function openMiniTip(msg) {
        searchResults.style.display = 'block';
        searchResults.innerHTML = '<div class="kg-empty">' + escapeHtml(msg) + '</div>';
    }

    function closeDrawer() {
        if (!drawer) return;
        drawer.classList.remove('open');
        backdrop.classList.remove('show');
        clearGraphHighlight();
    }

    // ---------------- 图谱联动高亮 ----------------
    function highlightInGraph(detail) {
        if (!graphReady || !window.kgGraphApi) { return; } // onGraphReady 会补高亮
        const ids = [];
        if (detail.name && detail.category) {
            const n = window.kgGraphApi.findNode(detail.name, detail.category);
            if (n) ids.push(n.id);
        }
        if (detail.subgraph && detail.subgraph.nodes) {
            detail.subgraph.nodes.forEach(sn => {
                if (sn.type === 'item' && sn.name !== detail.name) {
                    window.kgGraphApi.findNodeByName(sn.name).forEach(n => ids.push(n.id));
                }
            });
        }
        window.kgGraphApi.highlightSet(ids);
    }

    function clearGraphHighlight() {
        if (window.kgGraphApi && window.kgGraphApi.clearHighlight) window.kgGraphApi.clearHighlight();
    }

    // ---------------- 对话式导航：把问题抛给菲菲 ----------------
    function askFeifei(name) {
        const input = document.getElementById('chatInput');
        const openBtn = document.getElementById('deepseekBtn');
        const sendBtn = document.getElementById('sendChat');
        if (openBtn) openBtn.click();          // 打开聊天窗
        if (input) input.value = '给我讲讲「' + name + '」';
        setTimeout(() => { if (sendBtn) sendBtn.click(); }, 350); // 自动发送，形成对话式联动
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
