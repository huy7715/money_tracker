/**
 * Money Tracker — Pro Features Module
 * 1. Net Worth Over Time Chart (Assets - Liabilities)
 * 2. Custom Categories & Tags
 * 3. Auto-Categorization Rules (+ retroactive apply)
 * 4. Bulk Edit & Delete
 * 5. CSV / Bank Statement Importer
 */
document.addEventListener('DOMContentLoaded', () => {
    const dialog = document.getElementById('nearby-food-dialog');
    if (!dialog) return;

    const choice = document.getElementById('nearby-food-choice');
    const area = document.getElementById('nearby-food-area');
    const locate = document.getElementById('nearby-food-locate');
    const status = document.getElementById('nearby-food-status');
    const maps = document.getElementById('nearby-food-maps');
    const form = document.getElementById('nearby-food-form');
    const radius = document.getElementById('nearby-food-radius');
    const price = document.getElementById('nearby-food-price');
    const searchButton = document.getElementById('nearby-food-search');
    const results = document.getElementById('nearby-food-results');
    const list = document.getElementById('nearby-food-list');
    const defaultStatus = status.textContent.trim();
    const formatPrice = new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' });
    const formatDistance = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 });
    const priceLabels = {
        PRICE_LEVEL_FREE: 'Miễn phí',
        PRICE_LEVEL_INEXPENSIVE: 'Bình dân',
        PRICE_LEVEL_MODERATE: 'Tầm trung',
        PRICE_LEVEL_EXPENSIVE: 'Cao',
        PRICE_LEVEL_VERY_EXPENSIVE: 'Rất cao',
    };
    let coordinates = null;
    let locationRequest = 0;
    let searchRequest = null;

    function updateMapsLink() {
        const searchArea = area.value.trim() || (coordinates ? '' : dialog.dataset.defaultArea);
        const url = new URL('https://www.google.com/maps/search/');
        url.searchParams.set('api', '1');
        url.searchParams.set('query', searchArea ? `${choice.value} ${searchArea}` : choice.value);
        maps.href = url.href;
    }

    function clearResults() {
        searchRequest?.abort();
        searchRequest = null;
        searchButton.disabled = false;
        results.hidden = true;
        list.replaceChildren();
    }

    function addAttribution(parent, label, uri) {
        const link = document.createElement('a');
        if (typeof uri === 'string' && uri.startsWith('https://')) {
            link.href = uri;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = label;
            parent.append(link);
        } else {
            parent.append(label);
        }
    }

    function createPlaceCard(place) {
        const card = document.createElement('li');
        const title = document.createElement('a');
        const placeUrl = new URL('https://www.google.com/maps/search/');
        placeUrl.searchParams.set('api', '1');
        placeUrl.searchParams.set('query', [place.name, place.address].filter(Boolean).join(', '));
        placeUrl.searchParams.set('query_place_id', place.id);
        title.href = placeUrl.href;
        title.target = '_blank';
        title.rel = 'noopener noreferrer';
        title.textContent = place.name;
        const heading = document.createElement('h3');
        heading.append(title);
        card.append(heading);

        const address = document.createElement('p');
        address.textContent = place.address;
        const details = document.createElement('p');
        const min = place.start_price != null ? formatPrice.format(place.start_price) : null;
        const max = place.end_price != null ? formatPrice.format(place.end_price) : null;
        const cost = max ? (min ? `${min} – ${max}` : `Dưới ${max}`)
            : (min ? `Từ ${min}` : priceLabels[place.price_level] || 'Chưa có giá');
        details.textContent = `${formatDistance.format(place.distance_km)} km · ${cost}`;
        card.append(address, details);

        if (place.photo_url) {
            const figure = document.createElement('figure');
            const photo = document.createElement('img');
            photo.alt = `Ảnh của ${place.name}`;
            photo.loading = 'lazy';
            photo.referrerPolicy = 'no-referrer';
            photo.addEventListener('error', () => figure.remove(), { once: true });
            photo.src = place.photo_url;
            figure.append(photo);
            if (place.photo_authors?.length) {
                const credit = document.createElement('figcaption');
                credit.append('Ảnh: ');
                place.photo_authors.forEach((author, index) => {
                    if (index) credit.append(' · ');
                    addAttribution(credit, author.displayName || 'Tác giả', author.uri);
                });
                figure.append(credit);
            }
            card.prepend(figure);
        }
        for (const provider of place.attributions || []) {
            const credit = document.createElement('small');
            addAttribution(credit, provider.provider, provider.providerUri);
            card.append(credit);
        }
        return card;
    }

    form.addEventListener('submit', async event => {
        event.preventDefault();
        clearResults();
        const controller = new AbortController();
        searchRequest = controller;
        searchButton.disabled = true;
        status.textContent = 'Đang tìm quán…';
        try {
            const response = await fetch('/api/nearby-food', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    dish: choice.value,
                    address: area.value.trim(),
                    coordinates,
                    radius_km: radius.valueAsNumber,
                    max_price: price.value === '' ? null : price.valueAsNumber,
                }),
                signal: controller.signal,
            });
            const data = await response.json();
            if (controller.signal.aborted) return;
            if (!response.ok) {
                status.textContent = data.error || 'Không tải được danh sách quán.';
                return;
            }
            if (!data.places.length) {
                status.textContent = 'Không thấy quán phù hợp. Thử tăng bán kính, bỏ giới hạn giá hoặc chọn món khác.';
                return;
            }
            list.replaceChildren(...data.places.map(createPlaceCard));
            results.hidden = false;
            const originText = data.matched_address ? ` quanh ${data.matched_address}` : '';
            status.textContent = `Tìm thấy ${data.places.length} quán${originText}.`;
        } catch {
            if (!controller.signal.aborted) status.textContent = 'Không tải được danh sách quán. Hãy thử lại.';
        } finally {
            if (searchRequest === controller) {
                searchRequest = null;
                searchButton.disabled = false;
            }
        }
    });

    document.getElementById('open-nearby-food').addEventListener('click', () => dialog.showModal());
    choice.addEventListener('change', updateMapsLink);
    form.addEventListener('input', () => {
        clearResults();
        if (coordinates) status.textContent = 'Đang dùng vị trí hiện tại.';
        else if (!area.value.trim()) status.textContent = defaultStatus;
    });
    document.getElementById('nearby-food-suggest').addEventListener('click', () => {
        const dishes = Array.from(choice.options).slice(1).filter(option => option.value !== choice.value);
        choice.value = dishes[Math.floor(Math.random() * dishes.length)].value;
        choice.dispatchEvent(new Event('input', { bubbles: true }));
        updateMapsLink();
    });

    function clearDeviceLocation() {
        locationRequest += 1;
        coordinates = null;
        locate.disabled = false;
        status.textContent = area.value.trim() ? 'Đang dùng khu vực bạn nhập.' : defaultStatus;
        updateMapsLink();
    }

    area.addEventListener('input', clearDeviceLocation);
    dialog.addEventListener('close', () => {
        clearDeviceLocation();
        clearResults();
    });

    locate.addEventListener('click', () => {
        if (!window.isSecureContext || !navigator.geolocation) {
            status.textContent = 'Không thể lấy vị trí tại đây. Hãy nhập khu vực hoặc dùng vị trí trong Google Maps.';
            return;
        }

        const request = ++locationRequest;
        coordinates = null;
        clearResults();
        updateMapsLink();
        locate.disabled = true;
        status.textContent = 'Đang lấy vị trí…';
        navigator.geolocation.getCurrentPosition(({ coords }) => {
            if (request !== locationRequest || !dialog.open) return;
            area.value = '';
            coordinates = { latitude: Number(coords.latitude.toFixed(5)), longitude: Number(coords.longitude.toFixed(5)) };
            clearResults();
            updateMapsLink();
            status.textContent = 'Đang dùng vị trí hiện tại.';
            locate.disabled = false;
        }, error => {
            if (request !== locationRequest || !dialog.open) return;
            status.textContent = error.code === 1
                ? 'Chưa được cấp quyền vị trí. Hãy nhập khu vực hoặc dùng vị trí trong Google Maps.'
                : 'Không lấy được vị trí. Hãy thử lại hoặc nhập khu vực.';
            locate.disabled = false;
        }, { timeout: 8000, maximumAge: 60000 });
    });

    updateMapsLink();
});

document.addEventListener('DOMContentLoaded', () => {
    const fmt = new Intl.NumberFormat('vi-VN');
    const formatVND = (v) => fmt.format(Math.round(Number(v || 0)));
    const toast = (msg, type = 'success') => {
        if (typeof window.showToast === 'function') window.showToast(msg, type);
        else alert(msg);
    };
    const esc = (str) => String(str ?? '')
        .replace(/&/g, '&amp;').replace(/</g, '&lt;')
        .replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    // ========== 1. NET WORTH OVER TIME CHART ==========
    let netWorthChart = null;
    const nwRange = document.getElementById('nw-range');

    async function loadNetWorth(months = 12) {
        const canvas = document.getElementById('netWorthChart');
        if (!canvas) return;
        try {
            const res = await fetch(`/api/net-worth-history?months=${months}`);
            const data = await res.json();
            if (!data.success) return;

            const cur = data.current || { assets: 0, liabilities: 0, net_worth: 0 };
            const elAssets = document.getElementById('nw-assets');
            const elLiab = document.getElementById('nw-liabilities');
            const elNet = document.getElementById('nw-total');
            if (elAssets) elAssets.textContent = `${formatVND(cur.assets)} ₫`;
            if (elLiab) elLiab.textContent = `${formatVND(cur.liabilities)} ₫`;
            if (elNet) elNet.textContent = `${formatVND(cur.net_worth)} ₫`;

            const series = data.series || [];
            const labels = series.map(s => s.month);
            const netValues = series.map(s => s.net_worth);
            const assetValues = series.map(s => s.assets);
            const liabValues = series.map(s => s.liabilities);
            const hasLiab = liabValues.some(v => v > 0);

            const datasets = [
                {
                    label: 'Tài sản ròng (Net Worth)',
                    data: netValues,
                    borderColor: '#6366f1',
                    backgroundColor: 'rgba(99, 102, 241, 0.14)',
                    fill: true,
                    tension: 0.35,
                    borderWidth: 2.5,
                    pointRadius: 3
                }
            ];
            if (hasLiab) {
                datasets.push(
                    {
                        label: 'Tổng tài sản',
                        data: assetValues,
                        borderColor: '#10b981',
                        borderDash: [4, 4],
                        fill: false,
                        tension: 0.35,
                        borderWidth: 1.5,
                        pointRadius: 2
                    },
                    {
                        label: 'Tổng nợ',
                        data: liabValues,
                        borderColor: '#ef4444',
                        borderDash: [4, 4],
                        fill: false,
                        tension: 0.35,
                        borderWidth: 1.5,
                        pointRadius: 2
                    }
                );
            }

            if (netWorthChart) {
                netWorthChart.data.labels = labels;
                netWorthChart.data.datasets = datasets;
                netWorthChart.update();
            } else if (typeof Chart !== 'undefined') {
                netWorthChart = new Chart(canvas.getContext('2d'), {
                    type: 'line',
                    data: { labels, datasets },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        interaction: { mode: 'index', intersect: false },
                        plugins: {
                            legend: { display: hasLiab, position: 'bottom' },
                            tooltip: {
                                callbacks: {
                                    label: (ctx) => `${ctx.dataset.label}: ${formatVND(ctx.parsed.y)} ₫`
                                }
                            }
                        },
                        scales: {
                            y: {
                                ticks: {
                                    callback: (val) => {
                                        if (Math.abs(val) >= 1e9) return (val / 1e9).toFixed(1) + 'tỷ';
                                        if (Math.abs(val) >= 1e6) return (val / 1e6).toFixed(0) + 'tr';
                                        if (Math.abs(val) >= 1e3) return (val / 1e3).toFixed(0) + 'k';
                                        return val;
                                    }
                                }
                            }
                        }
                    }
                });
            }
        } catch (err) {
            console.error('Net worth load error:', err);
        }
    }

    nwRange?.addEventListener('change', () => loadNetWorth(parseInt(nwRange.value, 10) || 12));

    // ========== 2. CUSTOM CATEGORIES & TAGS ==========
    let cachedCategories = [];

    async function loadCategories() {
        try {
            const res = await fetch('/api/categories');
            const data = await res.json();
            if (!data.success) return;
            cachedCategories = data.categories || [];
            syncCategoryDropdowns();
            renderCategoriesList();
        } catch (err) {
            console.error('Load categories error:', err);
        }
    }

    function syncCategoryDropdowns() {
        const customCats = cachedCategories.filter(c => !c.is_default);
        // Append custom categories to Add/Edit/Budget/Filter selects without disrupting default optgroups
        ['category', 'edit-category', 'budget-category', 'filter-category'].forEach(selectId => {
            const sel = document.getElementById(selectId);
            if (!sel) return;
            sel.querySelectorAll('option[data-custom="1"]').forEach(o => o.remove());
            customCats.forEach(c => {
                if (selectId === 'budget-category' && c.type !== 'expense') return;
                const opt = document.createElement('option');
                opt.value = c.name;
                opt.textContent = `${c.icon || '🏷️'} ${c.name}`;
                opt.dataset.custom = '1';
                sel.appendChild(opt);
            });
        });

        // Populate Rule & Bulk category selects with ALL categories
        ['rule-category', 'bulk-category-select'].forEach(selectId => {
            const sel = document.getElementById(selectId);
            if (!sel) return;
            const prev = sel.value;
            sel.innerHTML = selectId === 'bulk-category-select'
                ? '<option value="">Đổi danh mục...</option>'
                : '<option value="">Chọn danh mục đích...</option>';
            cachedCategories.forEach(c => {
                const opt = document.createElement('option');
                opt.value = c.name;
                opt.textContent = `${c.icon || '📦'} ${c.name} (${c.type === 'income' ? 'Thu' : 'Chi'})`;
                sel.appendChild(opt);
            });
            if (prev) sel.value = prev;
        });
    }

    function renderCategoriesList() {
        const list = document.getElementById('custom-categories-list');
        if (!list) return;
        list.innerHTML = cachedCategories.map(c => `
            <div class="manage-row">
                <span class="manage-badge" style="background:${esc(c.color)}20; color:${esc(c.color)}; border:1px solid ${esc(c.color)}40;">
                    ${esc(c.icon || '📦')} ${esc(c.name)}
                </span>
                <span class="manage-meta">${c.type === 'income' ? 'Thu nhập' : 'Chi tiêu'}${c.is_default ? ' · Mặc định' : ''}</span>
                ${c.is_default ? '' : `<button type="button" class="mini-del-btn" data-del-cat="${c.id}">Xóa</button>`}
            </div>
        `).join('');
    }

    async function loadTags() {
        const sel = document.getElementById('filter-tag');
        if (!sel) return;
        try {
            const res = await fetch('/api/tags');
            const data = await res.json();
            if (!data.success) return;
            const prev = sel.value;
            sel.innerHTML = '<option value="">Tất cả tag</option>';
            (data.tags || []).forEach(t => {
                const opt = document.createElement('option');
                opt.value = t.name;
                opt.textContent = `#${t.name} (${t.usage_count})`;
                sel.appendChild(opt);
            });
            if (prev) sel.value = prev;
        } catch (err) {
            console.error('Load tags error:', err);
        }
    }

    // ========== 3. AUTO-CATEGORIZATION RULES ==========
    async function loadRules() {
        const list = document.getElementById('rules-list');
        if (!list) return;
        try {
            const res = await fetch('/api/rules');
            const data = await res.json();
            if (!data.success) return;
            const rules = data.rules || [];
            if (!rules.length) {
                list.innerHTML = '<p style="text-align:center;color:#9ca3af;font-size:0.85rem;padding:1rem;">Chưa có luật nào. Thêm luật ở trên để tự động phân loại!</p>';
                return;
            }
            const matchLabels = { contains: 'chứa', starts_with: 'bắt đầu bằng', exact: 'khớp chính xác' };
            list.innerHTML = rules.map(r => `
                <div class="manage-row ${r.enabled ? '' : 'is-disabled'}">
                    <div style="flex:1;">
                        <strong>Nếu mô tả ${matchLabels[r.match_type] || 'chứa'} "${esc(r.pattern)}"</strong>
                        <div style="font-size:0.8rem;color:#6b7280;">
                            → Danh mục: <b>${esc(r.set_category)}</b>${r.add_tag ? ` · Tag: <b>#${esc(r.add_tag)}</b>` : ''}
                        </div>
                    </div>
                    <button type="button" class="mini-toggle-btn" data-toggle-rule="${r.id}">${r.enabled ? 'Bật' : 'Tắt'}</button>
                    <button type="button" class="mini-del-btn" data-del-rule="${r.id}">Xóa</button>
                </div>
            `).join('');
        } catch (err) {
            console.error('Load rules error:', err);
        }
    }

    // Categories & Rules Modal Wiring
    const catRulesModal = document.getElementById('cat-rules-modal');
    document.getElementById('open-cat-rules-btn')?.addEventListener('click', (e) => {
        e.preventDefault();
        loadCategories();
        loadRules();
        if (catRulesModal) catRulesModal.style.display = 'block';
    });
    document.getElementById('close-cat-rules-btn')?.addEventListener('click', () => {
        if (catRulesModal) catRulesModal.style.display = 'none';
    });
    catRulesModal?.addEventListener('click', (e) => {
        if (e.target === catRulesModal) catRulesModal.style.display = 'none';
    });

    catRulesModal?.querySelectorAll('.modal-tab').forEach(btn => {
        btn.addEventListener('click', () => {
            catRulesModal.querySelectorAll('.modal-tab').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            const tab = btn.dataset.tab;
            document.getElementById('tab-categories').style.display = tab === 'categories' ? 'block' : 'none';
            document.getElementById('tab-rules').style.display = tab === 'rules' ? 'block' : 'none';
        });
    });

    document.getElementById('add-category-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const name = document.getElementById('new-cat-name').value.trim();
        const type = document.getElementById('new-cat-type').value;
        const icon = document.getElementById('new-cat-icon').value.trim() || '🏷️';
        const color = document.getElementById('new-cat-color').value || '#6366f1';
        const res = await fetch('/api/categories', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, type, icon, color })
        });
        const data = await res.json();
        if (data.success) {
            document.getElementById('new-cat-name').value = '';
            toast(`Đã thêm danh mục "${name}"`, 'success');
            loadCategories();
        } else {
            toast(data.error || 'Không thêm được danh mục', 'error');
        }
    });

    document.getElementById('custom-categories-list')?.addEventListener('click', async (e) => {
        const btn = e.target.closest('[data-del-cat]');
        if (!btn) return;
        if (!confirm('Xóa danh mục này? Các giao dịch cũ sẽ chuyển sang "Other".')) return;
        const res = await fetch(`/api/categories/${btn.dataset.delCat}`, { method: 'DELETE' });
        const data = await res.json();
        if (data.success) {
            toast('Đã xóa danh mục', 'success');
            loadCategories();
            window.mtRefreshData?.();
        } else {
            toast(data.error || 'Lỗi xóa danh mục', 'error');
        }
    });

    document.getElementById('add-rule-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const payload = {
            pattern: document.getElementById('rule-pattern').value.trim(),
            match_type: document.getElementById('rule-match-type').value,
            set_category: document.getElementById('rule-category').value,
            add_tag: document.getElementById('rule-tag').value.trim()
        };
        const res = await fetch('/api/rules', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
            document.getElementById('rule-pattern').value = '';
            document.getElementById('rule-tag').value = '';
            toast('Đã tạo luật tự động!', 'success');
            loadRules();
        } else {
            toast(data.error || 'Không tạo được luật', 'error');
        }
    });

    document.getElementById('rules-list')?.addEventListener('click', async (e) => {
        const delBtn = e.target.closest('[data-del-rule]');
        if (delBtn) {
            const res = await fetch(`/api/rules/${delBtn.dataset.delRule}`, { method: 'DELETE' });
            if ((await res.json()).success) {
                toast('Đã xóa luật', 'success');
                loadRules();
            }
            return;
        }
        const togBtn = e.target.closest('[data-toggle-rule]');
        if (togBtn) {
            const res = await fetch(`/api/rules/${togBtn.dataset.toggleRule}/toggle`, { method: 'PATCH' });
            if ((await res.json()).success) loadRules();
        }
    });

    document.getElementById('apply-rules-history-btn')?.addEventListener('click', async () => {
        const res = await fetch('/api/rules/apply', { method: 'POST' });
        const data = await res.json();
        if (data.success) {
            toast(`Đã cập nhật ${data.updated} danh mục & gắn ${data.tagged} tag!`, 'success');
            window.mtRefreshData?.();
            loadTags();
        } else {
            toast(data.error || 'Lỗi áp dụng luật', 'error');
        }
    });

    // ========== 4. BULK EDIT & DELETE ==========
    const txList = document.getElementById('transaction-list');
    const bulkBar = document.getElementById('bulk-action-bar');
    const bulkCount = document.getElementById('bulk-selected-count');
    const selectAllCb = document.getElementById('bulk-select-all');

    function getSelectedTxIds() {
        if (!txList) return [];
        return Array.from(txList.querySelectorAll('.tx-select-cb:checked')).map(cb => Number(cb.dataset.id));
    }

    function updateBulkBar() {
        const ids = getSelectedTxIds();
        if (!bulkBar) return;
        if (ids.length > 0) {
            bulkBar.style.display = 'flex';
            if (bulkCount) bulkCount.textContent = `Đã chọn ${ids.length}`;
        } else {
            bulkBar.style.display = 'none';
            if (selectAllCb) selectAllCb.checked = false;
        }
    }

    txList?.addEventListener('change', (e) => {
        if (e.target.classList.contains('tx-select-cb')) updateBulkBar();
    });

    selectAllCb?.addEventListener('change', () => {
        if (!txList) return;
        txList.querySelectorAll('.tx-select-cb').forEach(cb => {
            cb.checked = selectAllCb.checked;
        });
        updateBulkBar();
    });

    document.getElementById('bulk-apply-btn')?.addEventListener('click', async () => {
        const ids = getSelectedTxIds();
        const category = document.getElementById('bulk-category-select')?.value || '';
        const add_tag = document.getElementById('bulk-tag-input')?.value.trim() || '';
        if (!ids.length) return;
        if (!category && !add_tag) {
            toast('Chọn danh mục hoặc nhập tag để áp dụng', 'warning');
            return;
        }
        const res = await fetch('/api/transactions/bulk', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'update', ids, category, add_tag })
        });
        const data = await res.json();
        if (data.success) {
            toast(`Đã cập nhật ${ids.length} giao dịch!`, 'success');
            document.getElementById('bulk-tag-input').value = '';
            if (selectAllCb) selectAllCb.checked = false;
            bulkBar.style.display = 'none';
            window.mtRefreshData?.();
            loadTags();
        } else {
            toast(data.error || 'Lỗi cập nhật hàng loạt', 'error');
        }
    });

    document.getElementById('bulk-delete-btn')?.addEventListener('click', async () => {
        const ids = getSelectedTxIds();
        if (!ids.length) return;
        if (!confirm(`Bạn có chắc muốn xóa ${ids.length} giao dịch đã chọn?`)) return;
        const res = await fetch('/api/transactions/bulk', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'delete', ids })
        });
        const data = await res.json();
        if (data.success) {
            toast(`Đã xóa ${data.deleted} giao dịch!`, 'success');
            if (selectAllCb) selectAllCb.checked = false;
            bulkBar.style.display = 'none';
            window.mtRefreshData?.();
        } else {
            toast(data.error || 'Lỗi xóa hàng loạt', 'error');
        }
    });

    // ========== 5. CSV / BANK STATEMENT IMPORTER ==========
    const csvModal = document.getElementById('csv-import-modal');
    let csvPreviewRows = [];

    async function populateCsvAssets() {
        const sel = document.getElementById('csv-target-asset');
        if (!sel) return;
        try {
            const res = await fetch('/api/assets');
            const assets = await res.json();
            sel.innerHTML = '<option value="">Không gắn tài sản</option>';
            (assets || []).forEach(a => {
                const opt = document.createElement('option');
                opt.value = a.id;
                opt.textContent = `${a.name} (${formatVND(a.amount)} ₫)`;
                sel.appendChild(opt);
            });
        } catch (err) {
            console.error(err);
        }
    }

    document.getElementById('open-csv-import-btn')?.addEventListener('click', (e) => {
        e.preventDefault();
        populateCsvAssets();
        if (csvModal) csvModal.style.display = 'block';
    });
    document.getElementById('close-csv-import-btn')?.addEventListener('click', () => {
        if (csvModal) csvModal.style.display = 'none';
    });
    csvModal?.addEventListener('click', (e) => {
        if (e.target === csvModal) csvModal.style.display = 'none';
    });

    document.getElementById('csv-file-input')?.addEventListener('change', async (e) => {
        const file = e.target.files?.[0];
        if (!file) return;
        const text = await file.text();
        const res = await fetch('/api/import/preview', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ csv_text: text })
        });
        const data = await res.json();
        if (!data.success) {
            toast(data.error || 'Không đọc được file CSV', 'error');
            return;
        }
        csvPreviewRows = data.rows || [];
        const summaryEl = document.getElementById('csv-preview-summary');
        const tableWrap = document.getElementById('csv-preview-table-wrap');
        const tbody = document.getElementById('csv-preview-tbody');
        const commitBtn = document.getElementById('csv-commit-btn');

        summaryEl.textContent = `Tìm thấy ${data.total_rows} giao dịch (${data.duplicate_count} dòng có thể trùng lặp đã tự bỏ chọn).`;
        tbody.innerHTML = csvPreviewRows.map((r, i) => `
            <tr class="${r.is_duplicate ? 'csv-dup-row' : ''}">
                <td><input type="checkbox" class="csv-row-cb" data-idx="${i}" ${r.is_duplicate ? '' : 'checked'}></td>
                <td>${esc(r.date.slice(0, 10))}</td>
                <td>${esc(r.description || '—')}</td>
                <td>${r.type === 'income' ? 'Thu' : 'Chi'}</td>
                <td>${esc(r.category)}${r.tag ? ` <small>#${esc(r.tag)}</small>` : ''}</td>
                <td style="text-align:right;font-weight:600;">${formatVND(r.amount)} ₫</td>
                <td>${r.is_duplicate ? '<span class="dup-badge">Trùng</span>' : '<span class="ok-badge">Mới</span>'}</td>
            </tr>
        `).join('');
        tableWrap.style.display = csvPreviewRows.length ? 'block' : 'none';
        commitBtn.style.display = csvPreviewRows.length ? 'inline-block' : 'none';
    });

    document.getElementById('csv-commit-btn')?.addEventListener('click', async () => {
        const selected = [];
        document.querySelectorAll('.csv-row-cb:checked').forEach(cb => {
            const r = csvPreviewRows[Number(cb.dataset.idx)];
            if (r) selected.push(r);
        });
        if (!selected.length) {
            toast('Chưa chọn dòng nào để nhập', 'warning');
            return;
        }
        const asset_id = document.getElementById('csv-target-asset')?.value || null;
        const res = await fetch('/api/import/commit', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ rows: selected, asset_id })
        });
        const data = await res.json();
        if (data.success) {
            toast(`Đã nhập thành công ${data.imported} giao dịch!`, 'success');
            csvModal.style.display = 'none';
            document.getElementById('csv-file-input').value = '';
            document.getElementById('csv-preview-table-wrap').style.display = 'none';
            document.getElementById('csv-commit-btn').style.display = 'none';
            window.mtRefreshData?.();
            loadTags();
        } else {
            toast(data.error || 'Lỗi nhập CSV', 'error');
        }
    });

    // ========== 6. COLLAPSIBLE FILTER & EXPANDABLE TRANSACTION LIST ==========
    const toggleFilterBtn = document.getElementById('toggle-filter-btn');
    const filterAdvBody = document.getElementById('filter-advanced-body');
    if (toggleFilterBtn && filterAdvBody) {
        toggleFilterBtn.addEventListener('click', () => {
            const collapsed = filterAdvBody.classList.toggle('is-collapsed');
            toggleFilterBtn.setAttribute('aria-expanded', String(!collapsed));
            toggleFilterBtn.textContent = collapsed ? 'Bộ lọc ▾' : 'Thu gọn lọc ▴';
        });
    }

    const toggleTxListBtn = document.getElementById('toggle-tx-list-btn');
    const TX_PREVIEW_LIMIT = 5;

    function syncTxExpandButton() {
        if (!txList || !toggleTxListBtn) return;
        const count = txList.querySelectorAll('li.transaction-item').length;
        if (count > TX_PREVIEW_LIMIT) {
            toggleTxListBtn.style.display = 'block';
            const collapsed = txList.classList.contains('tx-list-collapsed');
            toggleTxListBtn.textContent = collapsed
                ? `Xem tất cả (${count} giao dịch) ▾`
                : `Thu gọn (chỉ hiện ${TX_PREVIEW_LIMIT} mới nhất) ▴`;
        } else {
            toggleTxListBtn.style.display = 'none';
        }
    }

    toggleTxListBtn?.addEventListener('click', () => {
        if (!txList) return;
        txList.classList.toggle('tx-list-collapsed');
        syncTxExpandButton();
    });

    if (txList && typeof MutationObserver !== 'undefined') {
        new MutationObserver(syncTxExpandButton).observe(txList, { childList: true });
        syncTxExpandButton();
    }

    // ========== 7. PWA REGISTRATION, INSTALL PROMPT & MOBILE CONNECT ==========
    let swReadyState = 'checking'; // 'ready' | 'insecure' | 'unsupported' | 'failed'
    if (!window.isSecureContext) {
        swReadyState = 'insecure';
    } else if ('serviceWorker' in navigator) {
        window.addEventListener('load', async () => {
            try {
                const reg = await navigator.serviceWorker.register('/sw.js');
                await navigator.serviceWorker.ready;
                swReadyState = reg.active ? 'ready' : 'installing';
                updateOfflineBanner();
            } catch (err) {
                console.warn('SW register failed:', err);
                swReadyState = 'failed';
                updateOfflineBanner();
            }
        });
    } else {
        swReadyState = 'unsupported';
    }

    let deferredInstallPrompt = null;
    const pwaInstallBtn = document.getElementById('pwa-install-btn');
    window.addEventListener('beforeinstallprompt', (e) => {
        e.preventDefault();
        deferredInstallPrompt = e;
        if (pwaInstallBtn) pwaInstallBtn.style.display = 'block';
    });

    pwaInstallBtn?.addEventListener('click', async (e) => {
        e.preventDefault();
        if (!deferredInstallPrompt) return;
        deferredInstallPrompt.prompt();
        const choice = await deferredInstallPrompt.userChoice;
        if (choice && choice.outcome === 'accepted') {
            toast('Đang cài Money Tracker lên màn hình chính!', 'success');
        }
        deferredInstallPrompt = null;
        pwaInstallBtn.style.display = 'none';
    });

    // Mobile Connect QR Modal
    const mobileModal = document.getElementById('mobile-connect-modal');
    document.getElementById('open-mobile-connect-btn')?.addEventListener('click', async (e) => {
        e.preventDefault();
        if (mobileModal) mobileModal.style.display = 'block';
        const urlInput = document.getElementById('mobile-lan-url');
        const qrImg = document.getElementById('mobile-qr-img');
        const tsBox = document.getElementById('mobile-tailscale-box');
        const tsUrl = document.getElementById('mobile-tailscale-url');
        try {
            const res = await fetch('/api/network-info');
            const info = await res.json();
            const targetUrl = info.lan_url || window.location.origin;
            if (urlInput) urlInput.value = targetUrl;
            if (qrImg && targetUrl) {
                qrImg.src = `https://api.qrserver.com/v1/create-qr-code/?size=200x200&data=${encodeURIComponent(targetUrl)}`;
                qrImg.style.display = 'block';
            }
            if (info.tailscale_url && tsBox && tsUrl) {
                tsUrl.textContent = info.tailscale_url;
                tsBox.style.display = 'block';
            }
        } catch (err) {
            if (urlInput) urlInput.value = window.location.origin;
        }
    });
    document.getElementById('close-mobile-connect-btn')?.addEventListener('click', () => {
        if (mobileModal) mobileModal.style.display = 'none';
    });
    mobileModal?.addEventListener('click', (e) => {
        if (e.target === mobileModal) mobileModal.style.display = 'none';
    });
    document.getElementById('copy-mobile-url-btn')?.addEventListener('click', async () => {
        const val = document.getElementById('mobile-lan-url')?.value;
        if (!val) return;
        try {
            await navigator.clipboard.writeText(val);
            toast('Đã sao chép đường dẫn!', 'success');
        } catch {
            document.getElementById('mobile-lan-url')?.select();
            document.execCommand('copy');
            toast('Đã sao chép đường dẫn!', 'success');
        }
    });

    // Mobile Bottom Navigation active state + quick focus
    document.querySelectorAll('.mobile-bottom-nav .mbn-item').forEach(link => {
        link.addEventListener('click', () => {
            document.querySelectorAll('.mobile-bottom-nav .mbn-item').forEach(i => i.classList.remove('active'));
            link.classList.add('active');
            if (link.dataset.target === 'sec-add-tx') {
                setTimeout(() => document.getElementById('amount')?.focus({ preventScroll: true }), 350);
            }
        });
    });

    // ========== 8. OFFLINE QUEUE & AUTO-SYNC TO PC ==========
    const OFFLINE_QUEUE_KEY = 'mt_offline_queue_v1';
    const DASHBOARD_CACHE_KEY = 'mt_cache_dashboard_v1';
    const ASSETS_CACHE_KEY = 'mt_cache_assets_v1';

    let isPcOffline = false;
    let isSyncingQueue = false;

    const readJsonLS = (key, fallback) => {
        try {
            const raw = localStorage.getItem(key);
            return raw ? JSON.parse(raw) : fallback;
        } catch {
            return fallback;
        }
    };

    const writeJsonLS = (key, value) => {
        try {
            localStorage.setItem(key, JSON.stringify(value));
        } catch (err) {
            console.warn('localStorage write skipped:', err);
        }
    };

    function formatNowSql() {
        const d = new Date();
        const p = (n) => String(n).padStart(2, '0');
        return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
    }

    function updateOfflineBanner() {
        const banner = document.getElementById('offline-sync-banner');
        const statusEl = document.getElementById('offline-sync-status');
        const btn = document.getElementById('offline-sync-now-btn');
        if (!banner || !statusEl) return;

        const queue = mtOffline.getQueue();
        const isMobileLan = window.innerWidth <= 768 && location.hostname !== '127.0.0.1' && location.hostname !== 'localhost';

        if (!isPcOffline && queue.length === 0) {
            if (isMobileLan && swReadyState === 'insecure') {
                banner.style.display = 'flex';
                banner.classList.add('is-offline');
                banner.classList.remove('has-pending');
                statusEl.textContent = `Chưa bật Offline trên Chrome ĐT: mở chrome://flags/#unsafely-treat-insecure-origin-as-secure, nhập ${location.origin} → Enabled → Relaunch`;
                if (btn) btn.style.display = 'none';
                return;
            }
            banner.style.display = 'none';
            return;
        }
        if (btn) btn.style.display = '';

        banner.style.display = 'flex';
        banner.classList.toggle('is-offline', isPcOffline);
        banner.classList.toggle('has-pending', !isPcOffline && queue.length > 0);

        if (isPcOffline) {
            statusEl.textContent = queue.length > 0
                ? `Chế độ Offline (PC đang tắt) · Có ${queue.length} giao dịch lưu tạm chờ đồng bộ`
                : 'Chế độ Offline (PC đang tắt) · Bạn vẫn có thể thêm giao dịch lưu tạm trên máy này';
            if (btn) btn.textContent = isSyncingQueue ? 'Đang thử...' : 'Thử kết nối & Đồng bộ';
        } else {
            statusEl.textContent = `Đã kết nối PC · Có ${queue.length} giao dịch lưu tạm sẵn sàng đồng bộ`;
            if (btn) btn.textContent = isSyncingQueue ? 'Đang đồng bộ...' : `Đồng bộ ngay (${queue.length})`;
        }
    }

    const mtOffline = {
        getQueue() {
            const q = readJsonLS(OFFLINE_QUEUE_KEY, []);
            return Array.isArray(q) ? q : [];
        },
        enqueue(txData) {
            const queue = this.getQueue();
            const item = {
                client_id: 'off_' + Date.now() + '_' + Math.random().toString(36).slice(2, 7),
                amount: Number(txData.amount || 0),
                category: txData.category || 'Other',
                type: txData.type || 'expense',
                description: txData.description || '',
                date: txData.date ? txData.date.replace('T', ' ') : formatNowSql(),
                asset_id: txData.asset_id || '',
                tags: txData.tags || '',
                _offline: true
            };
            queue.unshift(item);
            writeJsonLS(OFFLINE_QUEUE_KEY, queue);
            updateOfflineBanner();
            window.dispatchEvent(new CustomEvent('mt:offline-queue-changed'));
            return item;
        },
        removeQueued(clientId) {
            const queue = this.getQueue().filter(item => item.client_id !== clientId);
            writeJsonLS(OFFLINE_QUEUE_KEY, queue);
            updateOfflineBanner();
            window.dispatchEvent(new CustomEvent('mt:offline-queue-changed'));
        },
        saveDashboardCache(data) {
            writeJsonLS(DASHBOARD_CACHE_KEY, { savedAt: Date.now(), data });
        },
        getDashboardCache() {
            const entry = readJsonLS(DASHBOARD_CACHE_KEY, null);
            return entry ? entry.data : null;
        },
        saveAssetsCache(assets) {
            writeJsonLS(ASSETS_CACHE_KEY, assets);
        },
        getAssetsCache() {
            return readJsonLS(ASSETS_CACHE_KEY, []);
        },
        setOfflineState(offline) {
            isPcOffline = Boolean(offline);
            updateOfflineBanner();
        },
        isOffline() {
            return isPcOffline;
        },
        async pingPc(timeoutMs = 2500) {
            const ctrl = new AbortController();
            const timer = setTimeout(() => ctrl.abort(), timeoutMs);
            try {
                const res = await fetch('/health', { cache: 'no-store', signal: ctrl.signal });
                clearTimeout(timer);
                return res.ok;
            } catch {
                clearTimeout(timer);
                return false;
            }
        },
        async syncNow(silent = false) {
            if (isSyncingQueue) return false;
            isSyncingQueue = true;
            updateOfflineBanner();

            try {
                const reachable = await this.pingPc(3000);
                if (!reachable) {
                    isPcOffline = true;
                    if (!silent) {
                        toast('Chưa kết nối được PC — hãy bật Money Tracker trên PC cùng Wi-Fi rồi bấm thử lại!', 'warning');
                    }
                    return false;
                }

                isPcOffline = false;
                const queue = this.getQueue();
                if (!queue.length) {
                    updateOfflineBanner();
                    if (!silent) {
                        toast('Đã kết nối lại PC! Không có giao dịch chờ đồng bộ.', 'success');
                    }
                    window.mtRefreshData?.();
                    return true;
                }

                // Sync oldest first so order matches actual spending sequence
                const ordered = queue.slice().reverse();
                let synced = 0;
                for (const item of ordered) {
                    const res = await fetch('/add', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            client_id: item.client_id,
                            amount: item.amount,
                            category: item.category,
                            type: item.type,
                            description: item.description,
                            date: item.date,
                            asset_id: item.asset_id,
                            tags: item.tags
                        })
                    });
                    if (!res.ok) {
                        throw new Error(`HTTP ${res.status}`);
                    }
                    // Immediately pop synced item so retries never duplicate
                    const remaining = this.getQueue().filter(q => q.client_id !== item.client_id);
                    writeJsonLS(OFFLINE_QUEUE_KEY, remaining);
                    synced++;
                }

                toast(`Đã đồng bộ thành công ${synced} giao dịch về PC!`, 'success');
                updateOfflineBanner();
                window.mtRefreshData?.();
                return true;
            } catch (err) {
                console.error('Offline sync error:', err);
                if (!silent) toast('Đồng bộ chưa xong, sẽ tự thử lại khi PC ổn định.', 'warning');
                return false;
            } finally {
                isSyncingQueue = false;
                updateOfflineBanner();
            }
        }
    };

    window.mtOffline = mtOffline;

    document.getElementById('offline-sync-now-btn')?.addEventListener('click', () => {
        mtOffline.syncNow(false);
    });

    // Auto-sync when phone reconnects Wi-Fi or returns to the app after PC turns on
    window.addEventListener('online', () => {
        if (mtOffline.getQueue().length > 0 || isPcOffline) {
            mtOffline.syncNow(true);
        }
    });
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible' && (mtOffline.getQueue().length > 0 || isPcOffline)) {
            mtOffline.syncNow(true);
        }
    });

    updateOfflineBanner();
    if (mtOffline.getQueue().length > 0) {
        setTimeout(() => mtOffline.syncNow(true), 1200);
    }

    // Initial load & stay in sync on data refresh
    loadCategories();
    loadTags();
    setTimeout(() => loadNetWorth(parseInt(nwRange?.value || '12', 10)), 250);
    window.addEventListener('mt:data-refreshed', () => {
        loadNetWorth(parseInt(nwRange?.value || '12', 10));
        loadTags();
        updateBulkBar();
    });
});
