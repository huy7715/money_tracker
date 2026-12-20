// --- Constants, Shared RegExps & Cached Formatters ---
const WHITESPACE_REGEX = /\s+/g;
const DOT_REGEX = /\./g;
const COMMA_REGEX = /,/g;
const VND_FORMATTER = new Intl.NumberFormat('vi-VN');
const TIME_FORMATTER = new Intl.DateTimeFormat('vi-VN', { hour: '2-digit', minute: '2-digit' });
const DATE_FORMATTER = new Intl.DateTimeFormat('vi-VN', { day: '2-digit', month: '2-digit', year: 'numeric' });

// --- Toast Notification System ---
function showToast(message, type = 'success', duration = 3000) {
    let container = document.getElementById('toast-container');
    if (!container) {
        container = document.createElement('div');
        container.id = 'toast-container';
        container.className = 'toast-container';
        document.body.appendChild(container);
    }

    const icons = {
        success: '✅',
        error: '❌',
        warning: '⚠️',
        info: 'ℹ️'
    };

    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.innerHTML = `
        <span class="toast-icon">${icons[type] || '📌'}</span>
        <span>${message}</span>
    `;
    container.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('toast-out');
        setTimeout(() => toast.remove(), 300);
    }, duration);
}

// --- Relative Date Formatter ---
function formatRelativeDate(dateStr, now = new Date()) {
    if (!dateStr) return '';
    const date = new Date(dateStr.replace(' ', 'T'));
    const diffMs = now - date;
    const diffDays = Math.floor(diffMs / 86400000);

    const time = TIME_FORMATTER.format(date);

    if (diffDays === 0) {
        // Check if actually today
        if (now.toDateString() === date.toDateString()) return `Hôm nay ${time}`;
        return `Hôm qua ${time}`;
    }
    if (diffDays === 1) return `Hôm qua ${time}`;
    if (diffDays < 7) return `${diffDays} ngày trước`;
    return `${DATE_FORMATTER.format(date)} ${time}`;
}

document.addEventListener('DOMContentLoaded', () => {
    const runWhenIdle = (fn, timeout = 800) => {
        if ('requestIdleCallback' in window) {
            window.requestIdleCallback(fn, { timeout });
        } else {
            window.setTimeout(fn, timeout);
        }
    };
    let diaryDirty = false;
    let activeDiaryLoadToken = 0;
    const isDiaryEditing = () => {
        return document.activeElement === EL.diaryContent ||
            document.activeElement === EL.diaryTitle ||
            (EL.diaryContent && EL.diaryContent.contains(document.activeElement));
    };

    // --- Socket.IO Real-time Sync (coalesced; graceful fallback on WSGI hosts without WebSockets) ---
    const socket = typeof io === 'function'
        ? io({ reconnectionAttempts: 3, reconnectionDelay: 2000, timeout: 5000 })
        : { on: () => {} };
    let lastLocalRefreshAt = 0;
    let socketRefreshTimer = null;
    socket.on('data_updated', (data) => {
        if (data.type === 'diary') {
            const currentDiaryDate = EL.diaryDate ? EL.diaryDate.value : null;
            if (data.date === currentDiaryDate && !diaryDirty && !isDiaryEditing()) {
                loadDiary(data.date);
            }
            runWhenIdle(loadDiaryHistory, 500);
        } else if (data.type === 'goal') {
            const year = EL.goalYearSelector ? parseInt(EL.goalYearSelector.value) : new Date().getFullYear();
            fetchGoals(year);
        } else {
            // Skip redundant refetch if this tab just initiated a refresh within 500ms
            if (Date.now() - lastLocalRefreshAt < 500) return;
            clearTimeout(socketRefreshTimer);
            socketRefreshTimer = setTimeout(() => {
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth);
            }, 150);
        }
    });

    // --- Cached DOM Elements (js-cache-property-access inspired) ---
    const EL = {
        form: document.getElementById('transaction-form'),
        balanceAmount: document.getElementById('balance-amount'),
        monthSelector: document.getElementById('month-selector'),
        transactionList: document.getElementById('transaction-list'),
        amount: document.getElementById('amount'),
        category: document.getElementById('category'),
        type: document.getElementById('type'),
        description: document.getElementById('description'),
        amountPreview: document.getElementById('amount-preview'),
        categorySuggestion: document.getElementById('category-suggestion'),
        assetSelect: document.getElementById('transaction-asset'),
        budgetCategory: document.getElementById('budget-category'),
        budgetLimit: document.getElementById('budget-limit'),
        budgetList: document.getElementById('budget-list'),
        setBudgetBtn: document.getElementById('set-budget-btn'),
        diaryDate: document.getElementById('diary-date'),
        diaryContent: document.getElementById('diary-content'),
        diaryTitle: document.getElementById('diary-title'),
        saveDiaryBtn: document.getElementById('save-diary-btn'),
        diaryHistoryList: document.getElementById('diary-history-list'),
        noteSearch: document.getElementById('note-search'),
        assetsLoading: document.getElementById('assets-loading'),
        assetsContent: document.getElementById('assets-content'),
        assetCash: document.getElementById('asset-cash'),
        assetBank: document.getElementById('asset-bank'),
        savingsList: document.getElementById('savings-list'),
        editModal: document.getElementById('edit-modal'),
        editForm: document.getElementById('edit-form'),
        editId: document.getElementById('edit-id'),
        editAmount: document.getElementById('edit-amount'),
        editCategory: document.getElementById('edit-category'),
        editType: document.getElementById('edit-type'),
        editDescription: document.getElementById('edit-description'),
        editDate: document.getElementById('edit-date'),
        monthSpentStat: document.getElementById('month-spent-stat'),
        txCountStat: document.getElementById('tx-count-stat'),
        totalIncomeStat: document.getElementById('total-income-stat'),
        totalExpenseStat: document.getElementById('total-expense-stat'),
        exportLink: document.getElementById('export-link'),
        // Smart filter elements
        filterChips: document.getElementById('filter-chips'),
        filterFrom: document.getElementById('filter-from'),
        filterTo: document.getElementById('filter-to'),
        filterType: document.getElementById('filter-type'),
        filterCategory: document.getElementById('filter-category'),
        filterMin: document.getElementById('filter-min'),
        filterMax: document.getElementById('filter-max'),
        filterKeyword: document.getElementById('filter-keyword'),
        filterSort: document.getElementById('filter-sort'),
        filterApplyBtn: document.getElementById('filter-apply-btn'),
        filterResetBtn: document.getElementById('filter-reset-btn'),
        filterSummary: document.getElementById('filter-summary'),
        filterAutoHint: document.getElementById('filter-auto-hint'),
        // Monthly spending ranking
        insightRange: document.getElementById('insight-range'),
        insightSummary: document.getElementById('insight-summary'),
        insightRanking: document.getElementById('insight-ranking'),
        // Goals elements
        goalsTrack: document.getElementById('goals-track'),
        goalsEmpty: document.getElementById('goals-empty'),
        goalYearSelector: document.getElementById('goal-year-selector'),
        addGoalBtn: document.getElementById('add-goal-btn'),
        goalPrevBtn: document.getElementById('goal-prev-btn'),
        goalNextBtn: document.getElementById('goal-next-btn'),
        goalsSummary: {
            completed: document.getElementById('goals-completed-stat'),
            progress: document.getElementById('goals-total-progress'),
            percent: document.getElementById('goals-percent-stat')
        },
        goalModal: document.getElementById('goal-modal'),
        goalForm: document.getElementById('goal-form'),
        goalId: document.getElementById('goal-id'),
        goalTitle: document.getElementById('goal-title'),
        goalType: document.getElementById('goal-type'),
        goalTarget: document.getElementById('goal-target'),
        goalCurrent: document.getElementById('goal-current'),
        goalModalTitle: document.getElementById('goal-modal-title'),
        goalIconPicker: document.getElementById('goal-icon-picker'),
        goalColorPicker: document.getElementById('goal-color-picker'),
        goalNotes: document.getElementById('goal-notes'),
        deleteGoalBtn: document.getElementById('delete-goal-btn')
    };

    // --- Interactive Cursor Glow (desktop pointer only — skip on mobile touch devices) ---
    const glow = document.getElementById('cursor-glow');
    if (glow && window.matchMedia && window.matchMedia('(pointer: fine)').matches) {
        let glowRaf = 0;
        let glowX = 0;
        let glowY = 0;
        let glowVisible = false;

        document.addEventListener('mousemove', (e) => {
            glowX = e.clientX;
            glowY = e.clientY;
            if (!glowRaf) {
                glowRaf = requestAnimationFrame(() => {
                    glow.style.transform = `translate3d(calc(${glowX}px - 50%), calc(${glowY}px - 50%), 0)`;
                    if (!glowVisible) {
                        glow.style.opacity = '1';
                        glowVisible = true;
                    }
                    glowRaf = 0;
                });
            }
        }, { passive: true });

        // Hide when mouse leaves the window
        document.addEventListener('mouseleave', () => {
            glow.style.opacity = '0';
            glowVisible = false;
        }, { passive: true });
    }

    // Event Delegation for Transaction List (Edit/Delete) - Replaces inline onclick
    if (EL.transactionList) {
        EL.transactionList.addEventListener('click', (e) => {
            const editBtn = e.target.closest('.edit-btn');
            if (editBtn) {
                const d = editBtn.dataset;
                window.editTransaction(d.id, d.amount, d.category, d.type, d.description, d.date, d.tags || '');
                return;
            }

            const deleteOfflineBtn = e.target.closest('.delete-offline-btn');
            if (deleteOfflineBtn) {
                const clientId = deleteOfflineBtn.dataset.clientId;
                if (clientId && window.mtOffline) {
                    if (!window.mtOffline.removeQueued(clientId)) {
                        showToast('Không thể xóa giao dịch lưu tạm', 'error');
                        return;
                    }
                    showToast('Đã xóa giao dịch lưu tạm', 'info');
                }
                return;
            }

            const deleteBtn = e.target.closest('.delete-btn');
            if (deleteBtn) {
                const id = deleteBtn.dataset.id;
                window.deleteTransaction(id);
                return;
            }
        });
    }

    // Event Delegation for Assets
    const liquidList = document.getElementById('liquid-assets-list');
    const savingsList = document.getElementById('savings-assets-list');
    [liquidList, savingsList].forEach(list => {
        if (list) {
            list.addEventListener('click', (e) => {
                const editBtn = e.target.closest('.edit-asset-btn');
                if (editBtn) {
                    try {
                        const asset = JSON.parse(editBtn.dataset.asset);
                        window.editAsset(asset);
                    } catch (err) {
                        console.error('Error parsing asset data:', err);
                    }
                }
            });
        }
    });

    // Utility: Debounce function
    function debounce(func, wait) {
        let timeout;
        return (...args) => {
            clearTimeout(timeout);
            timeout = setTimeout(() => func(...args), wait);
        };
    }

    // Chart instance
    let expenseChart = null;

    // Helper: Parse string with dots/commas and Vietnamese currency shorthands to number
    // Supports: 1tr5 (1.500.000), 1tr25 (1.250.000), 1tr05 (1.050.000), 1tr200k (1.200.000),
    // 1ty5 (1.500.000.000), 1k5 (1.500), 50k5 (50.500), 1.5tr, 1,5tr, 2lit5 (250.000),
    // 1cu5 (1.500.000), 500d/500đ/500vnd (500 exact VND), etc.
    const VND_UNIT_MULTIPLIERS = {
        'tỷ': 1e9, 'ty': 1e9, 'b': 1e9,
        'triệu': 1e6, 'trieu': 1e6, 'tr': 1e6, 'm': 1e6, 'củ': 1e6, 'cu': 1e6, 'chai': 1e6,
        'lít': 1e5, 'lit': 1e5, 'xị': 1e5, 'xi': 1e5,
        'nghìn': 1e3, 'nghin': 1e3, 'ngàn': 1e3, 'ngan': 1e3, 'ng': 1e3, 'k': 1e3,
        'đồng': 1, 'dong': 1, 'vnd': 1, 'đ': 1, 'd': 1, '₫': 1
    };
    const VND_UNIT_PATTERN = '(?:triệu|trieu|nghìn|nghin|ngàn|ngan|đồng|dong|chai|vnd|lít|lit|tỷ|ty|tr|củ|cu|xị|xi|ng|k|m|b|đ|d|₫)';
    const VND_HAS_UNIT_REGEX = new RegExp(VND_UNIT_PATTERN, 'i');
    const VND_COMPOUND_PART_REGEX = new RegExp(`(\\d[\\d.,]*)(${VND_UNIT_PATTERN})?`, 'gi');
    const VND_THOUSANDS_DOT_REGEX = /^\d{1,3}(\.\d{3})+$/;
    const VND_THOUSANDS_COMMA_REGEX = /^\d{1,3}(,\d{3})+$/;

    function parseLocalizedNumber(numStr) {
        if (!numStr) return NaN;
        const hasDot = numStr.includes('.');
        const hasComma = numStr.includes(',');
        let clean = numStr;

        if (hasDot && hasComma) {
            if (numStr.lastIndexOf(',') > numStr.lastIndexOf('.')) {
                // Vietnamese format: 1.500,25
                clean = numStr.replace(DOT_REGEX, '').replace(COMMA_REGEX, '.');
            } else {
                // US format: 1,500.25
                clean = numStr.replace(COMMA_REGEX, '');
            }
        } else if (hasDot) {
            if (VND_THOUSANDS_DOT_REGEX.test(numStr) || numStr.split('.').length > 2) {
                clean = numStr.replace(DOT_REGEX, '');
            }
            // Otherwise keep single dot as decimal (e.g. 1.5tr, 2.5k, 1.25tr)
        } else if (hasComma) {
            if (VND_THOUSANDS_COMMA_REGEX.test(numStr) || numStr.split(',').length > 2) {
                clean = numStr.replace(COMMA_REGEX, '');
            } else {
                clean = numStr.replace(COMMA_REGEX, '.');
            }
        }

        return parseFloat(clean);
    }

    function parseVND(str) {
        if (!str && str !== 0) return 0;
        const s = str.toString().toLowerCase().trim().replace(WHITESPACE_REGEX, '');
        if (!s) return 0;

        const matches = Array.from(s.matchAll(VND_COMPOUND_PART_REGEX));
        if (!matches.length) return 0;

        // Ensure the entire token was validly matched (reject garbage like "abc" or "1abc2")
        let consumed = 0;
        for (const m of matches) {
            if (m.index !== consumed) return 0;
            consumed += m[0].length;
        }
        if (consumed !== s.length) return 0;

        if (matches.length === 1 && !matches[0][2]) {
            const val = parseLocalizedNumber(matches[0][1]);
            return isNaN(val) ? 0 : val;
        }

        let total = 0;
        let lastMultiplier = null;

        for (const m of matches) {
            const numStr = m[1];
            const unit = m[2] ? m[2].toLowerCase() : null;

            if (unit) {
                const mult = VND_UNIT_MULTIPLIERS[unit];
                const val = parseLocalizedNumber(numStr);
                if (isNaN(val)) return 0;
                total += val * mult;
                lastMultiplier = mult;
            } else if (lastMultiplier && lastMultiplier > 1) {
                // Infix shorthand digits right after a unit:
                // 1tr5 -> 1e6 + 0.5*1e6 = 1,500,000
                // 1tr25 -> 1e6 + 0.25*1e6 = 1,250,000
                // 1tr05 -> 1e6 + 0.05*1e6 = 1,050,000
                // 1tr500 -> 1e6 + 0.500*1e6 = 1,500,000
                // 1k5 -> 1e3 + 0.5*1e3 = 1,500
                // 50k5 -> 50e3 + 0.5*1e3 = 50,500
                const digits = numStr.replace(/[.,]/g, '');
                const frac = parseFloat('0.' + digits);
                if (!isNaN(frac)) {
                    total += frac * lastMultiplier;
                }
                lastMultiplier = null;
            } else {
                const val = parseLocalizedNumber(numStr);
                if (isNaN(val)) return 0;
                total += val;
            }
        }

        return Math.round(total * 100) / 100;
    }

    const AMOUNT_OPERATOR_REGEX = /[+\-*/()]/;
    const AMOUNT_EXPR_TOKEN_REGEX = new RegExp(
        `((?:\\d[\\d.,]*(?:${VND_UNIT_PATTERN})?)+)|([+\\-*/()])`,
        'gi'
    );

    // Helper: Parse a single amount term, keeping the "plain number < 10000 = nghìn" rule
    function parseAmountTerm(token) {
        if (!token) return 0;
        const s = token.toString().toLowerCase().trim().replace(WHITESPACE_REGEX, '');
        if (!s) return 0;
        const hasUnit = VND_HAS_UNIT_REGEX.test(s);
        const hasSeparator = s.includes('.') || s.includes(',');
        const value = parseVND(s);
        if (hasUnit || hasSeparator) return value;
        return value > 0 && value < 10000 ? value * 1000 : value;
    }

    // Helper: Evaluate an amount expression such as "1tr5 + 200k", "76+133", "(50k+25k)*2"
    function evaluateAmountExpression(raw) {
        if (raw === null || raw === undefined) return 0;

        let expr = raw.toString().toLowerCase().trim().replace(WHITESPACE_REGEX, '');
        if (!expr) return 0;

        // Accept "×"/"÷" everywhere, and "x" as multiplication only when between operands
        // (preserves Vietnamese unit "xị"/"xi" such as "2xị5")
        expr = expr.replace(/×/g, '*').replace(/÷/g, '/');
        expr = expr.replace(/(\d|[a-zđ₫)])x(?=\d|\()/gi, '$1*');

        // No operators -> behave as single amount parser
        if (!AMOUNT_OPERATOR_REGEX.test(expr)) {
            return parseAmountTerm(expr);
        }

        const rawTokens = expr.match(AMOUNT_EXPR_TOKEN_REGEX);
        if (!rawTokens || rawTokens.join('') !== expr) {
            return parseAmountTerm(expr);
        }

        // Build token list. A plain number after * or / is a raw factor ("200k*3" -> 600.000).
        const tokens = [];
        let previousWasFactorOp = false;
        for (const rawToken of rawTokens) {
            if (rawToken.length === 1 && AMOUNT_OPERATOR_REGEX.test(rawToken)) {
                tokens.push({ type: 'op', value: rawToken });
                previousWasFactorOp = (rawToken === '*' || rawToken === '/');
            } else {
                tokens.push({
                    type: 'num',
                    value: previousWasFactorOp ? parseVND(rawToken) : parseAmountTerm(rawToken)
                });
                previousWasFactorOp = false;
            }
        }

        const values = [];
        const operators = [];
        const precedence = { '+': 1, '-': 1, '*': 2, '/': 2 };

        const applyTop = () => {
            if (values.length < 2 || operators.length === 0) return false;
            const op = operators.pop();
            const b = values.pop();
            const a = values.pop();
            if (op === '+') values.push(a + b);
            else if (op === '-') values.push(a - b);
            else if (op === '*') values.push(a * b);
            else values.push(b === 0 ? 0 : a / b);
            return true;
        };

        let expectValue = true;
        for (const token of tokens) {
            if (token.type === 'op') {
                if (token.value === '(') {
                    operators.push('(');
                    expectValue = true;
                    continue;
                }
                if (token.value === ')') {
                    while (operators.length && operators[operators.length - 1] !== '(') {
                        if (!applyTop()) break;
                    }
                    if (operators[operators.length - 1] === '(') operators.pop();
                    expectValue = false;
                    continue;
                }
                if (expectValue) {
                    values.push(0);
                    operators.push(token.value);
                    expectValue = true;
                    continue;
                }
                while (operators.length &&
                    operators[operators.length - 1] !== '(' &&
                    precedence[operators[operators.length - 1]] >= precedence[token.value]) {
                    if (!applyTop()) break;
                }
                operators.push(token.value);
                expectValue = true;
            } else {
                values.push(token.value);
                expectValue = false;
            }
        }

        while (operators.length) {
            if (operators[operators.length - 1] === '(') {
                operators.pop();
                continue;
            }
            if (!applyTop()) break;
        }

        const total = values.length ? values[values.length - 1] : 0;
        return isFinite(total) ? Math.round(total * 100) / 100 : 0;
    }

    // Helper: Format number with dots (VN locale, using cached Intl.NumberFormat)
    function formatVND(num) {
        if (!num && num !== 0) return '';
        const n = Number(num);
        return typeof VND_FORMATTER !== 'undefined' ? VND_FORMATTER.format(n) : n.toLocaleString('vi-VN');
    }

    // Helper: Clean and process amount for storage (supports "1tr5 + 200k" style expressions)
    function getFullAmount(input) {
        if (!input) return 0;
        return evaluateAmountExpression(input.value);
    }

    // Smart Input Logic: calculate sums, live preview for all shorthands, format on blur, safe revert on focus
    function setupSmartInput(input, previewEl = null) {
        if (!input) return;

        input.addEventListener('focus', function () {
            const val = evaluateAmountExpression(this.value);
            if (val === 0) {
                this.value = '';
            } else if (val < 10000) {
                // Keep explicit "đ" unit so blurring a small exact VND amount (e.g. 1.500đ) never multiplies by 1000
                this.value = `${val}đ`;
            } else {
                this.value = val.toString();
            }
            if (previewEl) {
                previewEl.textContent = val > 0 ? `= ${formatVND(val)} ₫` : '';
            }
        });

        input.addEventListener('input', function () {
            if (!previewEl) return;
            const raw = this.value.trim();
            if (!raw) {
                previewEl.textContent = '';
                return;
            }
            const total = evaluateAmountExpression(raw);
            previewEl.textContent = total > 0 ? `= ${formatVND(total)} ₫` : '';
        });

        input.addEventListener('blur', function () {
            const val = evaluateAmountExpression(this.value);
            if (val > 0) {
                this.value = val < 1000 ? val + 'đ' : formatVND(val);
            }
            if (previewEl) previewEl.textContent = '';
        });
    }

    setupSmartInput(EL.amount, EL.amountPreview);
    setupSmartInput(EL.editAmount);
    setupSmartInput(EL.budgetLimit);

    // --- Smart category suggestion (learned from past transactions) ---
    let categoryManuallyChosen = false;
    let lastCategorySuggestion = null;

    const clearCategorySuggestion = () => {
        lastCategorySuggestion = null;
        if (EL.categorySuggestion) EL.categorySuggestion.innerHTML = '';
    };

    const categoryLabel = (value) => {
        const option = EL.category ? EL.category.querySelector(`option[value="${value}"]`) : null;
        return option ? option.textContent.trim() : value;
    };

    // Only offer categories that actually exist in the "Danh mục" dropdown,
    // otherwise assigning the value silently fails and nothing is auto-filled.
    const availableCategories = () => {
        if (!EL.category) return [];
        return Array.from(EL.category.options)
            .map((option) => option.value)
            .filter((value) => value);
    };

    // Tell the backend which category the user chose (and which wrong suggestions were overridden)
    const sendCategoryFeedback = (description, category, accepted, rejectedCategories = null) => {
        if (!description || !category) return;
        const payload = { description, category, accepted };
        if (Array.isArray(rejectedCategories) && rejectedCategories.length) {
            payload.rejected_categories = rejectedCategories;
        }
        fetch('/api/category-feedback', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        }).catch((error) => console.error('Category feedback failed:', error));
    };

    if (EL.category) {
        EL.category.addEventListener('change', () => {
            const picked = EL.category.value;
            const currentDesc = EL.description ? EL.description.value.trim() : '';
            const feedbackDesc = (lastCategorySuggestion && lastCategorySuggestion.description) || currentDesc;

            if (picked && feedbackDesc && feedbackDesc.length >= 2) {
                const offered = lastCategorySuggestion
                    ? lastCategorySuggestion.categories.map((item) => item.category)
                    : [];
                // If user overrode the top wrong suggestion, mark the wrong one(s) rejected
                // and mark the user's chosen category as ACCEPTED so the app learns immediately!
                const rejected = offered.filter((cat) => cat !== picked);
                sendCategoryFeedback(feedbackDesc, picked, true, rejected);
                categoryManuallyChosen = true;
                lastCategorySuggestion = null;
                if (EL.categorySuggestion) {
                    EL.categorySuggestion.textContent =
                        `🧠 Đã học: "${feedbackDesc}" → ${categoryLabel(picked)} (lần sau sẽ tự gợi ý đúng)`;
                }
                return;
            }
            categoryManuallyChosen = true;
            clearCategorySuggestion();
        });
    }

    const renderCategorySuggestions = (description, suggestions) => {
        if (!EL.categorySuggestion || !suggestions.length) {
            clearCategorySuggestion();
            return;
        }

        lastCategorySuggestion = { description, categories: suggestions };
        EL.categorySuggestion.innerHTML = '';

        const lead = document.createElement('span');
        lead.className = 'category-suggestion-lead';
        lead.textContent = '✨ Gợi ý:';
        EL.categorySuggestion.appendChild(lead);

        suggestions.slice(0, 3).forEach((item, index) => {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'category-suggestion-chip' + (index === 0 ? ' is-best' : '');

            const rawScore = item.similarity != null ? item.similarity : item.confidence;
            const pct = Math.round((rawScore || 0) * 100);
            chip.textContent = pct > 0
                ? `${categoryLabel(item.category)} ${pct}%`
                : categoryLabel(item.category);
            chip.title = item.matched_description
                ? `Khớp với: ${item.matched_description}`
                : 'Chọn danh mục này';

            chip.addEventListener('click', () => {
                if (!EL.category) return;
                EL.category.value = item.category;
                sendCategoryFeedback(description, item.category, true);
                categoryManuallyChosen = true;
                lastCategorySuggestion = null;
                EL.categorySuggestion.textContent =
                    `✅ Đã chọn "${categoryLabel(item.category)}" — hệ thống sẽ ghi nhớ lựa chọn này`;
            });

            EL.categorySuggestion.appendChild(chip);
        });
    };

    let suggestController = null;
    const requestCategorySuggestion = debounce(async () => {
        if (!EL.description || !EL.category || categoryManuallyChosen) return;
        if (window.mtOffline && window.mtOffline.isOffline()) return;
        const text = EL.description.value.trim();
        if (text.length < 2) {
            clearCategorySuggestion();
            return;
        }

        if (suggestController) suggestController.abort();
        suggestController = new AbortController();
        try {
            const params = new URLSearchParams({ q: text, type: EL.type ? EL.type.value : '' });
            const response = await fetch(`/api/suggest-category?${params.toString()}`, {
                signal: suggestController.signal
            });
            const data = await response.json();
            if (!data || !data.success) return;

            // New API returns `categories` (top 3); keep the old single-field shape working
            const suggestions = Array.isArray(data.categories) && data.categories.length
                ? data.categories
                : (data.best_category || data.category
                    ? [{
                        category: data.best_category || data.category,
                        confidence: data.confidence,
                        similarity: data.similarity,
                        matched_description: data.matched_description
                    }]
                    : []);

            const usable = suggestions.filter((item) => availableCategories().includes(item.category));
            if (!usable.length) {
                clearCategorySuggestion();
                return;
            }

            // Auto-fill only when we are reasonably sure; otherwise just show the options
            if (data.confident) {
                EL.category.value = usable[0].category;
            }
            renderCategorySuggestions(text, usable);
        } catch (error) {
            console.error('Category suggestion failed:', error);
        }
    }, 350);

    if (EL.description) {
        EL.description.addEventListener('input', () => {
            // When user edits/clears description, re-enable live suggestion if category wasn't locked for this note
            if (!EL.description.value.trim()) {
                categoryManuallyChosen = false;
                clearCategorySuggestion();
                return;
            }
            requestCategorySuggestion();
        });
    }
    if (EL.type) {
        EL.type.addEventListener('change', () => {
            if (!categoryManuallyChosen && EL.description && EL.description.value.trim().length >= 2) {
                requestCategorySuggestion();
            }
        });
    }


    // Add Transaction (with strict anti-duplicate submit lock + instant offline save)
    let isSubmittingTx = false;
    EL.form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (isSubmittingTx) return;

        const category = EL.category.value;
        const type = EL.type.value;
        const description = EL.description.value;
        const assetId = EL.assetSelect.value;

        let amountIndex = getFullAmount(EL.amount);
        if (!amountIndex || amountIndex <= 0 || !category) {
            showToast('Vui lòng nhập số tiền và chọn danh mục', 'warning');
            return;
        }

        isSubmittingTx = true;
        const submitBtn = EL.form.querySelector('button[type="submit"]');
        const originalBtnText = submitBtn ? submitBtn.textContent : 'Thêm giao dịch';
        if (submitBtn) {
            submitBtn.disabled = true;
            submitBtn.textContent = 'Đang lưu...';
        }

        const txTagsInput = document.getElementById('tx-tags');
        const clientId = 'tx_' + Date.now() + '_' + Math.random().toString(36).slice(2, 8);
        const data = {
            client_id: clientId,
            amount: amountIndex,
            category: category,
            type: type,
            description: description,
            date: EL.form.querySelector('#date').value,
            asset_id: assetId,
            tags: txTagsInput ? txTagsInput.value : ''
        };

        const queueOffline = () => {
            if (!window.mtOffline.enqueue(data)) {
                showToast('Không lưu được trên thiết bị. Kiểm tra dung lượng và kết nối trước khi thử lại.', 'error');
                return;
            }
            EL.form.reset();
            categoryManuallyChosen = false;
            clearCategorySuggestion();
            showToast('Đã lưu tạm trên thiết bị. Giao dịch sẽ đồng bộ khi có kết nối.', 'warning', 3500);
        };

        try {
            if (window.mtOffline?.isOffline()) {
                queueOffline();
                return;
            }

            const addCtrl = new AbortController();
            const addTimer = setTimeout(() => addCtrl.abort(), 3500);
            let response;
            try {
                response = await fetch('/add', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(data),
                    signal: addCtrl.signal
                });
            } finally {
                clearTimeout(addTimer);
            }

            if (response.ok) {
                EL.form.reset();
                categoryManuallyChosen = false;
                clearCategorySuggestion();
                window.mtOffline?.setOfflineState(false);
                showToast('Đã thêm giao dịch thành công!', 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth);
            } else {
                const result = await response.json().catch(() => null);
                showToast(result?.error || 'Không thể thêm giao dịch', 'error');
            }
        } catch (error) {
            // PC is offline / unreachable -> save safely to local offline queue on the phone!
            if (window.mtOffline && amountIndex > 0 && category) {
                window.mtOffline.setOfflineState(true);
                queueOffline();
            } else {
                console.error('Error:', error);
                showToast('Đã xảy ra lỗi kết nối', 'error');
            }
        } finally {
            isSubmittingTx = false;
            if (submitBtn) {
                submitBtn.disabled = false;
                submitBtn.textContent = originalBtnText;
            }
        }
    });

    const diaryDateInput = document.getElementById('diary-date');
    const diaryContent = document.getElementById('diary-content');
    const saveDiaryBtn = document.getElementById('save-diary-btn');
    const diaryHistoryList = document.getElementById('diary-history-list');

    // Set today's date as default
    if (EL.diaryDate) {
        const today = new Date().toISOString().split('T')[0];
        EL.diaryDate.value = today;
        loadDiary(today);
        runWhenIdle(loadDiaryHistory, 900);

        EL.diaryDate.addEventListener('change', (e) => {
            diaryDirty = false;
            loadDiary(e.target.value);
        });
    }

    async function loadDiary(date) {
        if (!EL.diaryContent) return;
        const loadToken = ++activeDiaryLoadToken;

        try {
            const response = await fetch(`/api/diary?date=${date}`);
            const data = await response.json();
            if (loadToken !== activeDiaryLoadToken || (EL.diaryDate && EL.diaryDate.value !== date)) return;

            const nextContent = data.content || "";
            const nextTitle = data.title || "";
            if (EL.diaryContent.innerHTML !== nextContent) {
                EL.diaryContent.innerHTML = nextContent;
            }
            if (EL.diaryTitle && EL.diaryTitle.value !== nextTitle) {
                EL.diaryTitle.value = nextTitle;
            }
            diaryDirty = false;
        } catch (error) {
            console.error('Error loading diary:', error);
            if (loadToken === activeDiaryLoadToken) {
                EL.diaryContent.innerHTML = "Không thể tải nội dung.";
            }
        }
    }

    async function loadDiaryHistory() {
        if (!EL.diaryHistoryList) return;

        if (EL.noteSearch && !EL.noteSearch.dataset.listenerAdded) {
            const debouncedLoad = debounce(() => loadDiaryHistory(), 250);
            EL.noteSearch.addEventListener('input', debouncedLoad);
            EL.noteSearch.dataset.listenerAdded = 'true';
        }

        const searchTerm = EL.noteSearch ? EL.noteSearch.value.toLowerCase() : "";

        try {
            const response = await fetch('/api/diary/history');
            const data = await response.json();

            if (data.history && data.history.length > 0) {
                // Filter history if search term is present
                // item is now {date, title}
                const filteredHistory = data.history.filter(item => {
                    const dateMatch = item.date.includes(searchTerm);
                    const titleMatch = item.title && item.title.toLowerCase().includes(searchTerm);
                    return dateMatch || titleMatch;
                });

                if (filteredHistory.length === 0) {
                    EL.diaryHistoryList.innerHTML = '<p style="font-size: 0.75rem; color: #9ca3af; text-align: center;">Không tìm thấy ghi chú</p>';
                    return;
                }

                EL.diaryHistoryList.innerHTML = '';

                // Group by Month/Year
                const groups = {};
                filteredHistory.forEach(item => {
                    const dateStr = item.date;
                    const [year, month, day] = dateStr.split('-');
                    const groupKey = `${year}-${month}`;
                    if (!groups[groupKey]) groups[groupKey] = [];
                    groups[groupKey].push(item);
                });

                // Sort Years/Months Descending
                const sortedGroupKeys = Object.keys(groups).sort().reverse();

                sortedGroupKeys.forEach(groupKey => {
                    const [year, month] = groupKey.split('-');
                    const dateObj = new Date(year, month - 1, 1);
                    const groupLabel = dateObj.toLocaleDateString('vi-VN', { month: 'long', year: 'numeric' });

                    // Add group header
                    const noteCount = groups[groupKey].length;
                    const header = document.createElement('div');
                    header.className = 'note-group-header';
                    header.innerHTML = `
                        <span>${groupLabel} <span style="opacity:0.5; font-weight:400;">(${noteCount})</span></span>
                        <span class="toggle-icon">▼</span>
                    `;

                    // Container for this month's notes
                    const groupContent = document.createElement('div');
                    groupContent.className = 'note-group-content';

                    // Add items in this group
                    groups[groupKey].forEach(item => {
                        const date = item.date;
                        const title = item.title;
                        const day = date.split('-')[2];
                        const btn = document.createElement('button');
                        btn.className = 'note-item';

                        // Use title if provided, otherwise default to "Note for [Date]"
                        const displayTitle = title && title.trim() ? title : `Bút ký ngày ${date}`;

                        btn.innerHTML = `
                            <span style="font-weight: 500;">${displayTitle}</span>
                            <span class="day-chip">Ngày ${day}</span>
                        `;
                        btn.onclick = () => {
                            EL.diaryDate.value = date;
                            loadDiary(date);
                        };
                        groupContent.appendChild(btn);
                    });

                    // Append header and content to wrapper
                    const groupWrapper = document.createElement('div');
                    groupWrapper.className = 'note-group-wrapper';
                    groupWrapper.appendChild(header);
                    groupWrapper.appendChild(groupContent);
                    EL.diaryHistoryList.appendChild(groupWrapper);

                    // Add toggle event
                    header.addEventListener('click', () => {
                        groupWrapper.classList.toggle('collapsed');
                    });
                });
            } else {
                EL.diaryHistoryList.innerHTML = '<p style="font-size: 0.75rem; color: #9ca3af; text-align: center;">Chưa có ghi chú nào</p>';
            }
        } catch (error) {
            console.error('Error loading history:', error);
        }
    }

    async function saveDiary(isAuto = false) {
        const date = EL.diaryDate.value;
        const content = EL.diaryContent.innerHTML;
        const title = EL.diaryTitle ? EL.diaryTitle.value : "";
        const savedSnapshot = `${date}\n${title}\n${content}`;
        if (!date) return;

        if (EL.saveDiaryBtn) {
            EL.saveDiaryBtn.textContent = isAuto ? "Đang tự lưu..." : "Đang lưu...";
            if (!isAuto) EL.saveDiaryBtn.disabled = true;
        }

        try {
            const response = await fetch('/api/diary', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ date, content, title })
            });
            if (response.ok) {
                if (EL.saveDiaryBtn) EL.saveDiaryBtn.textContent = isAuto ? "Đã tự lưu! ✓" : "Đã lưu! ✓";
                const currentSnapshot = `${EL.diaryDate.value}\n${EL.diaryTitle ? EL.diaryTitle.value : ""}\n${EL.diaryContent.innerHTML}`;
                if (currentSnapshot === savedSnapshot) {
                    diaryDirty = false;
                }
                runWhenIdle(loadDiaryHistory, isAuto ? 700 : 100);
                setTimeout(() => {
                    if (EL.saveDiaryBtn) {
                        EL.saveDiaryBtn.textContent = "Lưu ghi chú";
                        EL.saveDiaryBtn.disabled = false;
                    }
                }, 2000);
            } else if (!isAuto) {
                alert('Không thể lưu ghi chú');
            }
        } catch (error) {
            console.error('Error saving diary:', error);
            if (!isAuto) alert('Đã xảy ra lỗi khi lưu');
        } finally {
            if (!isAuto && EL.saveDiaryBtn) {
                EL.saveDiaryBtn.disabled = false;
            }
        }
    }

    const debouncedAutoSave = debounce(() => saveDiary(true), 2000);

    EL.saveDiaryBtn?.addEventListener('click', () => saveDiary(false));
    EL.diaryTitle?.addEventListener('input', () => {
        diaryDirty = true;
        debouncedAutoSave();
    });
    EL.diaryContent?.addEventListener('input', () => {
        diaryDirty = true;
        debouncedAutoSave();
    });

    // ========== SIDEBAR STATS ==========
    async function updateSidebarStats(transactions, monthOverride = null) {
        if (!EL.monthSpentStat || !EL.txCountStat) return;

        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        const currentMonthPrefix = monthOverride || `${year}-${month}`;

        console.log("Filtering for month:", currentMonthPrefix);

        const monthTxs = transactions.filter(t => {
            if (!t.date) return false;
            // Handle both 'YYYY-MM-DD' and 'YYYY-MM-DD HH:MM:SS' and 'YYYY-MM-DDTHH:MM'
            const txDate = t.date.toString();
            return txDate.startsWith(currentMonthPrefix);
        });

        console.log("Found monthly transactions:", monthTxs.length);

        const totalSpent = monthTxs
            .filter(t => t.type === 'expense')
            .reduce((sum, t) => sum + Number(t.amount || 0), 0);

        EL.monthSpentStat.textContent = `${totalSpent.toLocaleString('vi-VN')} ₫`;
        EL.txCountStat.textContent = monthTxs.length;
    }

    // ========== TRANSACTION LIST RENDERER ==========
    function escapeHtml(value) {
        return String(value == null ? '' : value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    let lastServerRows = [];

    function renderTransactionList(transactions, emptyHint = 'Thêm giao dịch bằng form bên trên để bắt đầu!') {
        if (!EL.transactionList) return;
        lastServerRows = Array.isArray(transactions) ? transactions : [];

        const pendingOffline = window.mtOffline ? window.mtOffline.getQueue() : [];
        const combined = pendingOffline.length
            ? [...pendingOffline, ...lastServerRows]
            : lastServerRows;

        if (!combined || combined.length === 0) {
            EL.transactionList.innerHTML = `
                <div class="empty-state">
                    <div class="empty-state-icon">📋</div>
                    <div class="empty-state-text">Không có giao dịch nào</div>
                    <div class="empty-state-hint">${emptyHint}</div>
                </div>
            `;
            return;
        }

        const now = new Date();
        const htmlParts = new Array(combined.length);
        for (let i = 0; i < combined.length; i++) {
            const t = combined[i];
            const isOffline = Boolean(t._offline);
            const description = t.description ? escapeHtml(t.description) : '';
            const safeCategory = escapeHtml(t.category);
            const txTags = Array.isArray(t.tags)
                ? t.tags
                : (typeof t.tags === 'string' && t.tags.trim()
                    ? t.tags.split(',').map(s => s.trim()).filter(Boolean)
                    : []);
            const tagsAttr = escapeHtml(txTags.join(', '));
            const tagsHtml = txTags.length
                ? `<div class="tx-tags">${txTags.map(tg => `<span class="tx-tag-pill">#${escapeHtml(tg)}</span>`).join('')}</div>`
                : '';

            if (isOffline) {
                htmlParts[i] = `<li class="transaction-item ${t.type} is-offline-pending">
                    <div class="tx-left-wrap">
                        <div class="info">
                            <span class="category">${safeCategory}<span class="offline-pending-badge">Chờ đồng bộ</span></span>
                            <span class="date">${formatRelativeDate(t.date, now)}</span>
                            ${description ? `<span class="tx-description">${description}</span>` : ''}
                            ${tagsHtml}
                        </div>
                    </div>
                    <div class="right-section">
                        <div class="amount">
                            ${t.type === 'expense' ? '-' : '+'}${VND_FORMATTER.format(Number(t.amount || 0))} ₫
                        </div>
                        <div class="actions">
                            <button class="delete-btn delete-offline-btn" data-client-id="${escapeHtml(t.client_id)}">
                                <i class="fas fa-trash"></i> Xóa tạm
                            </button>
                        </div>
                    </div>
                </li>`;
            } else {
                htmlParts[i] = `<li class="transaction-item ${t.type}">
                    <div class="tx-left-wrap">
                        <input type="checkbox" class="tx-select-cb" data-id="${t.id}" aria-label="Chọn giao dịch">
                        <div class="info">
                            <span class="category">${safeCategory}</span>
                            <span class="date">${formatRelativeDate(t.date, now)}</span>
                            ${description ? `<span class="tx-description">${description}</span>` : ''}
                            ${tagsHtml}
                        </div>
                    </div>
                    <div class="right-section">
                        <div class="amount">
                            ${t.type === 'expense' ? '-' : '+'}${VND_FORMATTER.format(Number(t.amount || 0))} ₫
                        </div>
                        <div class="actions">
                            <button class="edit-btn"
                                data-id="${t.id}"
                                data-amount="${t.amount}"
                                data-category="${safeCategory}"
                                data-type="${t.type}"
                                data-description="${description}"
                                data-tags="${tagsAttr}"
                                data-date="${t.date}">
                                <i class="fas fa-edit"></i> Edit
                            </button>
                            <button class="delete-btn" data-id="${t.id}">
                                <i class="fas fa-trash"></i> Delete
                            </button>
                        </div>
                    </div>
                </li>`;
            }
        }
        EL.transactionList.innerHTML = htmlParts.join('');
    }

    function applyDashboardData(data, effectiveMonth) {
        if (!data) return;
        const pending = window.mtOffline ? window.mtOffline.getQueue() : [];
        const pendingDelta = pending.reduce((acc, item) => {
            if (!item.date || item.date.startsWith(effectiveMonth)) {
                return acc + (item.type === 'income' ? Number(item.amount || 0) : -Number(item.amount || 0));
            }
            return acc;
        }, 0);

        if (EL.balanceAmount) {
            EL.balanceAmount.textContent = `${VND_FORMATTER.format((data.balance || 0) + pendingDelta)} ₫`;
        }

        if (data.all_time) {
            if (EL.totalIncomeStat) EL.totalIncomeStat.textContent = `${VND_FORMATTER.format(Number(data.all_time.income || 0))} ₫`;
            if (EL.totalExpenseStat) EL.totalExpenseStat.textContent = `${VND_FORMATTER.format(Number(data.all_time.expense || 0))} ₫`;
        }

        if (Array.isArray(data.transactions)) {
            const merged = pending.length ? [...pending, ...data.transactions] : data.transactions;
            updateSidebarStats(merged, effectiveMonth);

            const chartData = {};
            for (let i = 0; i < merged.length; i++) {
                const t = merged[i];
                const amount = Number(t.amount || 0);
                if (chartData[t.category]) {
                    chartData[t.category].amount += amount;
                } else {
                    chartData[t.category] = { amount: amount, type: t.type };
                }
            }
            updateChart(chartData);

            if (!filterState.active) {
                renderTransactionList(data.transactions);
            }
        }

        populateMonthOptions(data.available_months, EL.monthSelector ? EL.monthSelector.value : effectiveMonth);
        if (EL.exportLink && !filterState.active) {
            EL.exportLink.href = `/export?month=${effectiveMonth}`;
        }
    }

    window.addEventListener('mt:offline-queue-changed', () => {
        renderTransactionList(lastServerRows);
        const cached = window.mtOffline ? window.mtOffline.getDashboardCache() : null;
        if (cached && window.mtOffline?.isOffline()) {
            const m = EL.monthSelector ? EL.monthSelector.value : new Date().toISOString().substring(0, 7);
            applyDashboardData(cached, m);
        }
    });

    // ========== MAIN DATA FETCHING ==========
    let dataFetchController = null;
    async function fetchData(month = null) {
        // If no month provided, use current month as default
        const currentMonth = new Date().toISOString().substring(0, 7);
        const effectiveMonth = month || currentMonth;
        lastLocalRefreshAt = Date.now();

        // Cancel any stale in-flight dashboard request
        if (dataFetchController) dataFetchController.abort();
        dataFetchController = new AbortController();
        const { signal } = dataFetchController;

        // Kick off independent dashboard requests in parallel instead of sequentially
        fetchAssets(effectiveMonth);
        if (typeof fetchBudgetStatus === 'function') {
            fetchBudgetStatus(effectiveMonth);
        }
        if (filterState.active) {
            applyFilters();
        }

        try {
            const url = `/api/data?month=${effectiveMonth}`;
            const response = await fetch(url, { signal });
            if (response.status === 401) {
                window.location.replace('/login');
                return;
            }
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const data = await response.json();

            if (!data) return;
            window.mtOffline?.setOfflineState(false);
            window.mtOffline?.saveDashboardCache(data);
            applyDashboardData(data, effectiveMonth);
            window.dispatchEvent(new CustomEvent('mt:data-refreshed', { detail: { month: effectiveMonth } }));
        } catch (error) {
            if (error.name === 'AbortError') return;
            console.warn('PC offline — rendering cached dashboard:', error);
            window.mtOffline?.setOfflineState(true);
            const cached = window.mtOffline?.getDashboardCache();
            if (cached) {
                applyDashboardData(cached, effectiveMonth);
                if (Array.isArray(cached.transactions)) {
                    renderTransactionList(cached.transactions);
                }
            } else {
                renderTransactionList([]);
            }
        }
    }
    window.mtRefreshData = () => {
        const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
        return fetchData(selectedMonth);
    };

    // ========== MONTH SELECTOR HELPERS ==========
    let renderedMonthsKey = '';

    function populateMonthOptions(months, selected) {
        if (!EL.monthSelector || !Array.isArray(months)) return;

        const currentMonth = new Date().toISOString().substring(0, 7);
        const list = months.slice();
        if (!list.includes(currentMonth)) list.push(currentMonth);
        if (selected && !list.includes(selected)) list.push(selected);
        list.sort().reverse();

        const key = list.join(',');
        if (key === renderedMonthsKey) return;   // unchanged -> keep the current selection
        renderedMonthsKey = key;

        EL.monthSelector.innerHTML = '';
        list.forEach(monthVal => {
            const [year, month] = monthVal.split('-');
            const option = document.createElement('option');
            option.value = monthVal;
            option.textContent = new Date(year, month - 1, 1)
                .toLocaleDateString('vi-VN', { month: 'long', year: 'numeric' });
            EL.monthSelector.appendChild(option);
        });

        if (selected && list.includes(selected)) {
            EL.monthSelector.value = selected;
        }
    }

    // ========== SMART FILTERS (transaction list) ==========
    const filterState = {
        period: 'custom',
        active: true   // the visible list is always served by /api/transactions/filter
    };

    const insightState = { months: 12 };
    let spendingInsights = null;

    const SORT_LABELS = {
        date_desc: 'Mới nhất trước',
        date_asc: 'Cũ nhất trước',
        amount_desc: 'Số tiền lớn nhất',
        amount_asc: 'Số tiền nhỏ nhất',
        category_asc: 'Theo danh mục'
    };

    const pad2 = (value) => String(value).padStart(2, '0');

    function monthKey(date) {
        return `${date.getFullYear()}-${pad2(date.getMonth() + 1)}`;
    }

    function formatMonthLabel(monthValue) {
        if (!monthValue) return '';
        const [year, month] = monthValue.split('-');
        return `Tháng ${parseInt(month, 10)}/${year}`;
    }

    function resolvePeriod(period) {
        const now = new Date();
        const thisMonth = monthKey(now);
        switch (period) {
            case 'this_month':
                return { from: thisMonth, to: thisMonth };
            case 'last_month': {
                const last = new Date(now.getFullYear(), now.getMonth() - 1, 1);
                const key = monthKey(last);
                return { from: key, to: key };
            }
            case 'last_3':
                return { from: monthKey(new Date(now.getFullYear(), now.getMonth() - 2, 1)), to: thisMonth };
            case 'last_6':
                return { from: monthKey(new Date(now.getFullYear(), now.getMonth() - 5, 1)), to: thisMonth };
            case 'this_year':
                return { from: `${now.getFullYear()}-01`, to: `${now.getFullYear()}-12` };
            default:
                return { from: '', to: '' };   // 'all' + unknown -> no date bound
        }
    }

    function buildFilterParams() {
        const params = new URLSearchParams();
        const period = filterState.period;

        if (period === 'custom') {
            if (EL.filterFrom && EL.filterFrom.value) params.set('from', EL.filterFrom.value);
            if (EL.filterTo && EL.filterTo.value) params.set('to', EL.filterTo.value);
        } else if (period !== 'all') {
            const range = resolvePeriod(period);
            if (range.from) params.set('from', range.from);
            if (range.to) params.set('to', range.to);
        }

        const type = EL.filterType ? EL.filterType.value : '';
        if (type) params.set('type', type);

        const category = EL.filterCategory ? EL.filterCategory.value : '';
        if (category) params.set('category', category);

        const min = EL.filterMin ? parseVND(EL.filterMin.value) : 0;
        if (min > 0) params.set('min', String(min));

        const max = EL.filterMax ? parseVND(EL.filterMax.value) : 0;
        if (max > 0) params.set('max', String(max));

        const keyword = EL.filterKeyword ? EL.filterKeyword.value.trim() : '';
        if (keyword) params.set('q', keyword);

        const filterTagEl = document.getElementById('filter-tag');
        if (filterTagEl && filterTagEl.value) params.set('tag', filterTagEl.value);

        params.set('sort', (EL.filterSort && EL.filterSort.value) || 'date_desc');
        params.set('limit', '500');
        return params;
    }

    function highlightActiveChip(period) {
        if (!EL.filterChips) return;
        EL.filterChips.querySelectorAll('.filter-chip').forEach(chip => {
            chip.classList.toggle('active', chip.dataset.period === period);
        });
    }

    function describeFilterParams(params) {
        const from = params.get('from');
        const to = params.get('to');
        if (!from && !to) return 'Tất cả giao dịch';
        if (from && to && from === to) return formatMonthLabel(from.substring(0, 7));
        const fromLabel = from ? formatMonthLabel(from.substring(0, 7)) : 'Bắt đầu';
        const toLabel = to ? formatMonthLabel(to.substring(0, 7)) : 'Hiện tại';
        return `${fromLabel} → ${toLabel}`;
    }

    function updateExportLink(params, summary) {
        if (!EL.exportLink) return;
        const exportParams = new URLSearchParams(params);
        exportParams.delete('limit');
        EL.exportLink.href = `/export?${exportParams.toString()}`;
        EL.exportLink.dataset.count = summary ? summary.tx_count : 0;
        EL.exportLink.dataset.range = describeFilterParams(params);
    }

    let filterFetchController = null;
    async function applyFilters() {
        if (!EL.transactionList) return;
        const params = buildFilterParams();
        if (filterFetchController) filterFetchController.abort();
        filterFetchController = new AbortController();
        try {
            const response = await fetch(`/api/transactions/filter?${params.toString()}`, {
                signal: filterFetchController.signal
            });
            const data = await response.json();
            if (!data.success) throw new Error(data.error || 'Không lọc được dữ liệu');

            const rows = data.transactions || [];
            renderTransactionList(rows, 'Không có giao dịch nào khớp bộ lọc. Thử nới điều kiện lọc nhé!');
            renderFilterSummary(data.summary, params, rows.length);
            updateExportLink(params, data.summary);

            if (EL.filterAutoHint) {
                EL.filterAutoHint.textContent = `Tự động lọc · ${SORT_LABELS[params.get('sort')] || ''}`;
            }
        } catch (error) {
            if (error.name === 'AbortError') return;
            console.warn('Filter offline fallback:', error);
            window.mtOffline?.setOfflineState(true);
            const cached = window.mtOffline?.getDashboardCache();
            renderTransactionList(cached && Array.isArray(cached.transactions) ? cached.transactions : []);
        }
    }

    function renderFilterSummary(summary, params, shownCount) {
        if (!EL.filterSummary) return;
        if (!summary) {
            EL.filterSummary.innerHTML = '';
            return;
        }

        const items = [
            `<span class="fs-item"><b>${summary.tx_count}</b> giao dịch</span>`,
            `<span class="fs-item fs-expense">Chi: <b>${formatVND(Math.round(summary.expense))} ₫</b></span>`,
            `<span class="fs-item fs-income">Thu: <b>${formatVND(Math.round(summary.income))} ₫</b></span>`,
            `<span class="fs-item">Chênh lệch: <b>${formatVND(Math.round(summary.net))} ₫</b></span>`
        ];

        if (summary.expense_count) {
            items.push(`<span class="fs-item">TB mỗi khoản chi: <b>${formatVND(Math.round(summary.avg_expense))} ₫</b></span>`);
        }
        if (summary.top_category) {
            items.push(`<span class="fs-item">Tốn nhất: <b>${escapeHtml(summary.top_category.category)}</b> (${formatVND(Math.round(summary.top_category.total))} ₫)</span>`);
        }
        if (summary.biggest_expense) {
            items.push(`<span class="fs-item">Khoản chi lớn nhất: <b>${formatVND(Math.round(summary.biggest_expense.amount))} ₫</b></span>`);
        }
        if (summary.month_count > 1) {
            items.push(`<span class="fs-item">Số tháng: <b>${summary.month_count}</b></span>`);
        }

        const limitNote = (shownCount !== undefined && summary.tx_count > shownCount)
            ? `<div class="fs-note">Đang hiển thị ${shownCount}/${summary.tx_count} giao dịch (giới hạn 500 dòng).</div>`
            : '';

        EL.filterSummary.innerHTML = `
            <div class="fs-range">📌 ${describeFilterParams(params)}</div>
            <div class="fs-items">${items.join('')}</div>
            ${limitNote}
        `;
    }

    function initFilterCategoryOptions() {
        if (!EL.filterCategory || !EL.category) return;
        const seen = new Set();
        const items = [];
        Array.from(EL.category.options).forEach(opt => {
            if (opt.value && !seen.has(opt.value)) {
                seen.add(opt.value);
                items.push({ value: opt.value, label: opt.textContent.trim() || opt.value });
            }
        });

        const current = EL.filterCategory.value;
        EL.filterCategory.innerHTML = '<option value="">Tất cả danh mục</option>';
        items.forEach(({ value, label }) => {
            const option = document.createElement('option');
            option.value = value;
            option.textContent = label;
            EL.filterCategory.appendChild(option);
        });
        EL.filterCategory.value = current;
    }

    // Keep the filter panel showing exactly the month the dashboard is showing
    function syncFilterToMonth(monthValue) {
        if (!monthValue) return;
        if (EL.filterFrom) EL.filterFrom.value = monthValue;
        if (EL.filterTo) EL.filterTo.value = monthValue;
        filterState.period = 'custom';
        highlightActiveChip(monthValue === monthKey(new Date()) ? 'this_month' : 'custom');
    }

    function selectMonthForDashboard(monthValue) {
        if (EL.monthSelector && monthValue) {
            EL.monthSelector.value = monthValue;
            localStorage.setItem('selectedMonth', monthValue);
        }
        return fetchData(monthValue);
    }

    function applyPeriod(period) {
        if (period === 'top_month') {
            jumpToTopSpendingMonth();
            return;
        }

        filterState.period = period;
        if (period !== 'custom') {
            const range = resolvePeriod(period);
            if (EL.filterFrom) EL.filterFrom.value = range.from || '';
            if (EL.filterTo) EL.filterTo.value = range.to || '';
        }
        highlightActiveChip(period);

        // Single-month presets move the whole dashboard (balance/chart/budget) too
        if (period === 'this_month' || period === 'last_month') {
            selectMonthForDashboard(resolvePeriod(period).from);
        } else {
            applyFilters();
        }
    }

    async function jumpToTopSpendingMonth() {
        const insights = spendingInsights || await fetchSpendingInsights();
        const top = insights && insights.top_month;
        if (!top) {
            showToast('Chưa có dữ liệu chi tiêu để phân tích', 'warning');
            return;
        }
        syncFilterToMonth(top.month);
        showToast(`Tháng chi nhiều nhất: ${formatMonthLabel(top.month)} · ${formatVND(Math.round(top.expense))} ₫`, 'info');
        selectMonthForDashboard(top.month);
    }

    if (EL.filterChips) {
        EL.filterChips.addEventListener('click', (e) => {
            const chip = e.target.closest('.filter-chip');
            if (chip && chip.dataset.period) applyPeriod(chip.dataset.period);
        });
    }

    EL.filterApplyBtn?.addEventListener('click', () => {
        // Typing a custom range switches the period over to custom
        if ((EL.filterFrom && EL.filterFrom.value) || (EL.filterTo && EL.filterTo.value)) {
            filterState.period = 'custom';
            highlightActiveChip('custom');
        }
        applyFilters();
    });

    EL.filterResetBtn?.addEventListener('click', () => {
        if (EL.filterType) EL.filterType.value = '';
        if (EL.filterCategory) EL.filterCategory.value = '';
        if (EL.filterMin) EL.filterMin.value = '';
        if (EL.filterMax) EL.filterMax.value = '';
        if (EL.filterKeyword) EL.filterKeyword.value = '';
        if (EL.filterSort) EL.filterSort.value = 'date_desc';
        const filterTagEl = document.getElementById('filter-tag');
        if (filterTagEl) filterTagEl.value = '';
        applyPeriod('this_month');
    });

    EL.filterKeyword?.addEventListener('input', debounce(() => applyFilters(), 400));

    // Exports exactly what the smart filter is showing (all data when "Tất cả" is picked)
    EL.exportLink?.addEventListener('click', (e) => {
        const count = parseInt(EL.exportLink.dataset.count || '0', 10);
        if (!count) {
            e.preventDefault();
            showToast('Không có giao dịch nào để xuất với bộ lọc hiện tại', 'warning');
            return;
        }
        showToast(`Đang xuất ${count} giao dịch · ${EL.exportLink.dataset.range || ''}`, 'info');
    });

    [EL.filterType, EL.filterCategory, EL.filterSort, document.getElementById('filter-tag')].forEach(control => {
        control?.addEventListener('change', () => applyFilters());
    });

    [EL.filterMin, EL.filterMax].forEach(control => {
        control?.addEventListener('change', () => applyFilters());
        control?.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                applyFilters();
            }
        });
    });

    // ========== MONTHLY SPENDING RANKING ==========
    async function fetchSpendingInsights(months = null) {
        if (months) insightState.months = months;
        try {
            const response = await fetch(`/api/spending-insights?months=${insightState.months}`);
            const data = await response.json();
            if (!data.success) throw new Error(data.error || 'Không tải được thống kê');
            spendingInsights = data;
            renderSpendingInsights(data);
            return data;
        } catch (error) {
            console.error('Insights error:', error);
            if (EL.insightSummary) EL.insightSummary.textContent = 'Không tải được thống kê chi tiêu.';
            return null;
        }
    }

    function renderSpendingInsights(data) {
        if (!EL.insightRanking || !EL.insightSummary) return;

        const ranking = (data.by_expense || []).slice(0, 8);
        if (ranking.length === 0) {
            EL.insightSummary.textContent = 'Chưa có dữ liệu chi tiêu để xếp hạng.';
            EL.insightRanking.innerHTML = '';
            return;
        }

        const top = data.top_month;
        const average = data.average_expense || 0;
        const diffPercent = average ? Math.round((top.expense / average - 1) * 100) : 0;
        const compareText = diffPercent >= 0
            ? `cao hơn ${diffPercent}% so với mức trung bình ${formatVND(Math.round(average))} ₫/tháng`
            : `thấp hơn ${Math.abs(diffPercent)}% so với mức trung bình ${formatVND(Math.round(average))} ₫/tháng`;

        EL.insightSummary.innerHTML = `
            <div class="is-main">🔥 <b>${formatMonthLabel(top.month)}</b> là tháng bạn chi nhiều nhất: <b>${formatVND(Math.round(top.expense))} ₫</b></div>
            <div class="is-sub">${compareText} · ${top.tx_count} giao dịch${top.top_category ? ` · tốn nhất cho <b>${escapeHtml(top.top_category)}</b> (${formatVND(Math.round(top.top_category_amount))} ₫)` : ''}</div>
            <div class="is-sub">Tổng chi ${formatVND(Math.round(data.total_expense))} ₫ trong ${data.months_with_spending} tháng có phát sinh chi tiêu</div>
        `;

        const maxExpense = ranking[0].expense || 1;
        EL.insightRanking.innerHTML = ranking.map((item, index) => {
            const width = Math.max(2, Math.round(item.expense / maxExpense * 100));
            const isTop = index === 0;
            return `
                <button type="button" class="rank-row ${isTop ? 'rank-top' : ''}" data-month="${item.month}">
                    <span class="rank-month">${isTop ? '🏆' : ''} ${formatMonthLabel(item.month)}</span>
                    <span class="rank-bar-wrap"><span class="rank-bar" style="width:${width}%"></span></span>
                    <span class="rank-amount">${formatVND(Math.round(item.expense))} ₫</span>
                    <span class="rank-meta">${item.tx_count} GD${item.top_category ? ' · ' + escapeHtml(item.top_category) : ''}</span>
                </button>
            `;
        }).join('');

        EL.insightRanking.querySelectorAll('.rank-row').forEach(row => {
            row.addEventListener('click', () => {
                syncFilterToMonth(row.dataset.month);
                selectMonthForDashboard(row.dataset.month);
            });
        });
    }

    EL.insightRange?.addEventListener('change', (e) => {
        fetchSpendingInsights(parseInt(e.target.value, 10) || 12);
    });

    initFilterCategoryOptions();
    runWhenIdle(() => fetchSpendingInsights(), 400);
    // Populate Month Selector and handle change
    if (EL.monthSelector) {
        // First load: use the saved month (or this month) and let /api/data deliver
        // the month list, so booting the page costs a single request instead of two
        const savedMonth = localStorage.getItem('selectedMonth');
        const bootMonth = savedMonth || new Date().toISOString().substring(0, 7);
        EL.monthSelector.value = bootMonth;
        syncFilterToMonth(bootMonth);
        fetchData(bootMonth);

        EL.monthSelector.addEventListener('change', (e) => {
            const selectedMonth = e.target.value;
            localStorage.setItem('selectedMonth', selectedMonth);
            syncFilterToMonth(selectedMonth);
            fetchData(selectedMonth);
        });
    }

    function updateChart(dataMap) {
        const ctxElement = document.getElementById('expenseChart');
        if (!ctxElement || typeof Chart === 'undefined') return;

        const ctx = ctxElement.getContext('2d');
        const labels = Object.keys(dataMap);
        const dataValues = [];
        const backgroundColors = [];

        // predefined palettes
        const expenseColors = ['#ef4444', '#f59e0b', '#ec4899', '#8b5cf6', '#6366f1', '#3b82f6']; // Red, Orange, Pink, Purple, Indigo, Blue
        const incomeColors = ['#10b981', '#059669', '#34d399', '#6ee7b7']; // Green Shades

        let expIdx = 0;
        let incIdx = 0;

        labels.forEach(category => {
            const item = dataMap[category];
            dataValues.push(item.amount);

            if (item.type === 'income') {
                // Assign a green color
                backgroundColors.push(incomeColors[incIdx % incomeColors.length]);
                incIdx++;
            } else {
                // Assign an expense color
                backgroundColors.push(expenseColors[expIdx % expenseColors.length]);
                expIdx++;
            }
        });

        if (expenseChart) {
            expenseChart.data.labels = labels;
            expenseChart.data.datasets[0].data = dataValues;
            expenseChart.data.datasets[0].backgroundColor = backgroundColors;
            expenseChart.update();
        } else {
            expenseChart = new Chart(ctx, {
                type: 'doughnut',
                data: {
                    labels: labels,
                    datasets: [{
                        data: dataValues,
                        backgroundColor: backgroundColors,
                        borderWidth: 1
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            position: window.innerWidth < 768 ? 'bottom' : 'right',
                        }
                    }
                }
            });
        }
    }

    // Expose functions to global scope
    window.deleteTransaction = async (id) => {
        if (!confirm('Bạn có chắc muốn xóa giao dịch này?')) return;

        try {
            const response = await fetch(`/delete/${id}`, { method: 'DELETE' });
            if (response.ok) {
                showToast('Đã xóa giao dịch', 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth);
            }
            else showToast('Không thể xóa giao dịch', 'error');
        } catch (error) {
            console.error('Error deleting:', error);
        }
    };


    window.editTransaction = (id, amount, category, type, description, date, tags = '') => {
        if (EL.editId) EL.editId.value = id;

        // Display as Formatted Full Value (e.g. 1.000). 
        // Focus handler will convert to '1'.
        if (EL.editAmount) EL.editAmount.value = formatVND(amount);

        if (EL.editCategory) EL.editCategory.value = category;
        if (EL.editType) EL.editType.value = type;
        if (EL.editDescription) EL.editDescription.value = description;
        const editTagsEl = document.getElementById('edit-tags');
        if (editTagsEl) editTagsEl.value = tags || '';

        // Preserve date
        if (date && EL.editDate) {
            // datetime-local expects YYYY-MM-DDTHH:MM
            // SQL might store as YYYY-MM-DD HH:MM:SS
            const formattedDate = date.replace(' ', 'T').substring(0, 16);
            EL.editDate.value = formattedDate;
        }

        if (EL.editModal) EL.editModal.style.display = 'block';
    };

    window.closeModal = () => {
        if (EL.editModal) EL.editModal.style.display = 'none';
    };

    window.onclick = (event) => {
        if (event.target == EL.editModal) {
            EL.editModal.style.display = "none";
        }
    };

    EL.editForm?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const id = EL.editId.value;

        let amount = getFullAmount(EL.editAmount);

        const editTagsEl = document.getElementById('edit-tags');
        const data = {
            amount: amount,
            category: EL.editCategory.value,
            type: EL.editType.value,
            description: EL.editDescription.value,
            date: EL.editDate.value,
            tags: editTagsEl ? editTagsEl.value : ''
        };

        try {
            const response = await fetch(`/update/${id}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });
            if (response.ok) {
                closeModal();
                showToast('Đã cập nhật giao dịch', 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth);
            } else {
                showToast('Không thể cập nhật', 'error');
            }
        } catch (error) {
            console.error('Error updating:', error);
        }
    });

    // Initial fetch handled by updateAvailableMonths() or monthSelector logic
    // Removing redundant global call


    // Clean up any legacy saved base64 custom background from localStorage
    localStorage.removeItem('custom_bg');





    // Set Budget
    EL.setBudgetBtn?.addEventListener('click', async () => {
        const category = EL.budgetCategory.value;
        let limit = parseVND(EL.budgetLimit.value);

        // If currently focused, treat as "thousands" unless it has suffix
        if (document.activeElement === EL.budgetLimit) {
            const raw = EL.budgetLimit.value.toLowerCase().trim();
            if (!raw.endsWith('k') && !raw.endsWith('m')) {
                limit = limit * 1000;
            }
        }

        if (!category || !limit || limit <= 0) {
            showToast('Vui lòng chọn danh mục và nhập giới hạn hợp lệ', 'warning');
            return;
        }

        try {
            const adjustment = EL.budgetLimit.dataset.adjustment || null;
            const response = await fetch('/api/budget', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    category: category,
                    monthly_limit: limit,
                    adjustment: adjustment
                })
            });

            if (response.ok) {
                EL.budgetCategory.value = '';
                EL.budgetLimit.value = '';
                delete EL.budgetLimit.dataset.adjustment;
                const label = EL.budgetLimit.parentElement.querySelector('label');
                if (label) label.textContent = 'Giới hạn tháng';
                showToast('Đã cập nhật ngân sách', 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth);
            } else {
                showToast('Không thể thiết lập ngân sách', 'error');
            }
        } catch (error) {
            console.error('Error setting budget:', error);
            showToast('Đã xảy ra lỗi', 'error');
        }
    });

    // Fetch and Display Budget Status
    async function fetchBudgetStatus(month = null) {
        try {
            const url = month ? `/api/budget-status?month=${month}` : '/api/budget-status';
            const response = await fetch(url);
            const budgets = await response.json();

            if (!EL.budgetList) return;

            if (budgets.length === 0) {
                EL.budgetList.innerHTML = `
                    <div class="empty-state">
                        <div class="empty-state-icon">📊</div>
                        <div class="empty-state-text">Chưa có ngân sách nào</div>
                        <div class="empty-state-hint">Thêm ngân sách ở form phía trên!</div>
                    </div>
                `;
                return;
            }

            const fragment = document.createDocumentFragment();
            budgets.forEach(budget => {
                const percentage = Math.min(budget.percentage, 100);

                // Determine level class and status text
                let levelClass, statusText, barColor;
                if (budget.level === 'danger') {
                    levelClass = 'danger';
                    barColor = '#ef4444';
                    statusText = '⚠️ Vượt ngân sách!';
                } else if (budget.level === 'warning') {
                    levelClass = 'warning';
                    barColor = '#f59e0b';
                    statusText = '⚡ Gần đạt giới hạn';
                } else {
                    levelClass = 'ok';
                    barColor = '#10b981';
                    statusText = '✓ Đang tốt';
                }

                const item = document.createElement('div');
                item.className = `budget-card budget-card--${levelClass}`;

                item.innerHTML = `
                    <div class="budget-header">
                        <div>
                            <div class="budget-category-label">Danh mục</div>
                            <div class="budget-category-name">${budget.category}</div>
                        </div>
                        <div>
                            <span class="budget-status-badge budget-status-badge--${levelClass}">
                                ${statusText}
                            </span>
                        </div>
                    </div>
                    
                    <div class="budget-progress-bar">
                        <div class="budget-progress-fill" style="background: ${barColor}; width: ${percentage}%;"></div>
                    </div>
                    
                    <div class="budget-stats-grid">
                        <div class="budget-stat-box">
                            <div class="stat-label">Đã chi</div>
                            <div class="stat-value">${formatVND(budget.spent)} ₫</div>
                        </div>
                        <div class="budget-stat-box">
                            <div class="stat-label">Giới hạn</div>
                            <div class="stat-value">${formatVND(budget.limit)} ₫</div>
                        </div>
                    </div>
                    
                    <div class="budget-footer">
                        <div class="budget-remaining">
                            ${budget.remaining >= 0 ?
                        `Còn lại: <span style="color: #10b981;">${formatVND(budget.remaining)} ₫</span>` :
                        `Vượt: <span style="color: #ef4444;">${formatVND(Math.abs(budget.remaining))} ₫</span>`}
                        </div>
                        <div class="budget-actions">
                            <button class="budget-edit-btn" onclick="editBudget('${budget.category}', ${budget.limit})">
                                Sửa
                            </button>
                            <button class="budget-remove-btn" onclick="deleteBudget('${budget.category}')">
                                Xóa
                            </button>
                        </div>
                    </div>
                    
                    <div class="budget-watermark">${budget.category.split(' ')[0]}</div>
                `;
                fragment.appendChild(item);
            });
            EL.budgetList.innerHTML = '';
            EL.budgetList.appendChild(fragment);
        } catch (error) {
            console.error('Error fetching budget status:', error);
        }
    }

    // Edit Budget
    window.editBudget = (category, limit) => {
        if (!EL.budgetCategory || !EL.budgetLimit) return;

        EL.budgetCategory.value = category;
        // Format the limit using VND system so it's readable
        EL.budgetLimit.value = formatVND(limit);

        // Scroll to form
        document.querySelector('.budget-form-wrapper')?.scrollIntoView({ behavior: 'smooth', block: 'center' });

        // Brief highlight effect on the input
        EL.budgetLimit.focus();
    };

    // Delete Budget
    window.deleteBudget = async (category) => {
        if (!confirm(`Xóa ngân sách cho ${category}?`)) return;

        try {
            const response = await fetch(`/api/budget/${encodeURIComponent(category)}`, {
                method: 'DELETE'
            });
            if (response.ok) {
                showToast(`Đã xóa ngân sách ${category}`, 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchBudgetStatus(selectedMonth);
            } else {
                showToast('Không thể xóa ngân sách', 'error');
            }
        } catch (error) {
            console.error('Error deleting budget:', error);
        }
    };

    // Budget status is loaded together with the selected month in fetchData().

    // ========== ASSETS & SAVINGS LOGIC ==========
    const assetColors = {
        'Cash': 'bg-gradient-to-r from-green-400 to-green-500', // emerald
        'Bank': 'bg-gradient-to-r from-blue-400 to-blue-500', // blue
        'Savings': 'bg-gradient-to-r from-purple-400 to-purple-500', // purple
        'Fund': 'bg-gradient-to-r from-pink-400 to-pink-500', // fund
        'Cumulative': 'bg-gradient-to-r from-cyan-400 to-cyan-500',
        'Stock': 'bg-gradient-to-r from-red-400 to-red-500', // red
        'Crypto': 'bg-gradient-to-r from-yellow-400 to-yellow-500', // yellow
        'Real Estate': 'bg-gradient-to-r from-indigo-400 to-indigo-500', // indigo
        'Gold': 'bg-gradient-to-r from-yellow-300 to-yellow-400', // gold
        'Other': 'bg-gradient-to-r from-gray-400 to-gray-500' // gray
    };

    function getAssetIcon(type) {
        const icons = {
            'Cash': '💵', 'Bank': '🏦', 'Savings': '🐖', 'Cumulative': '📈', 'Fund': '📜',
            'Stock': '📉', 'Crypto': '₿', 'Real Estate': '🏠', 'Gold': '🥇', 'Other': '📦'
        };
        return icons[type] || '💰';
    }

    async function fetchAssets(month = null) {
        if (!EL.assetsLoading || !EL.assetsContent) return;

        try {
            const url = month ? `/api/assets?month=${month}` : '/api/assets';
            const response = await fetch(url);
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const assets = await response.json();
            window.mtOffline?.saveAssetsCache(assets);

            EL.assetsLoading.style.display = 'none';
            EL.assetsContent.style.display = 'block';

            const liquidContainer = document.getElementById('liquid-assets-list');
            const savingsContainer = document.getElementById('savings-assets-list');

            if (liquidContainer) liquidContainer.innerHTML = '';
            if (savingsContainer) savingsContainer.innerHTML = '';

            // Separate Assets
            const liquidTypes = ['Cash', 'Bank', 'Other'];
            // Everything else goes to Savings/Investments

            assets.forEach(a => {
                const isLiquid = liquidTypes.includes(a.type);
                const container = isLiquid ? liquidContainer : savingsContainer;
                if (!container) return;

                const card = document.createElement('div');
                card.className = `asset-card ${assetColors[a.type] || 'bg-gray-500'}`;

                // Calculate Savings Info if applicable
                let footerInfo = '';
                let progressBar = '';
                let extraValue = '';

                if (!isLiquid) {
                    // Savings Logic
                    let matureDateObj = null;
                    let startDateObj = a.start_date ? new Date(a.start_date) : new Date();
                    const now = new Date();

                    if (a.end_date) {
                        matureDateObj = new Date(a.end_date);
                    } else if (a.term_months) {
                        matureDateObj = new Date(startDateObj);
                        matureDateObj.setMonth(matureDateObj.getMonth() + a.term_months);
                    }

                    // Interest Calc
                    let expectedInterest = 0;
                    if (a.term_months && a.interest_rate) {
                        expectedInterest = a.amount * (a.interest_rate / 100) * (a.term_months / 12);
                    } else if (a.type === 'Cumulative' && matureDateObj) {
                        // Cumulative approx
                        const diffTime = Math.abs(matureDateObj - startDateObj);
                        const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
                        const months = Math.floor(diffDays / 30);
                        const totalPrincipal = a.amount + (a.auto_contribution || 0) * months;
                        const avgBalance = (a.amount + totalPrincipal) / 2;
                        const years = diffDays / 365.0;
                        expectedInterest = avgBalance * (a.interest_rate / 100) * years;
                    } else if (matureDateObj) {
                        // Simple annual
                        const diffTime = Math.abs(matureDateObj - startDateObj);
                        const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
                        const years = diffDays / 365.0;
                        expectedInterest = a.amount * (a.interest_rate / 100) * years;
                    }

                    if (matureDateObj) {
                        const totalDuration = matureDateObj.getTime() - startDateObj.getTime();
                        const elapsed = now.getTime() - startDateObj.getTime();
                        const progress = Math.min(100, Math.max(0, (elapsed / totalDuration) * 100));

                        progressBar = `
                            <div style="position: absolute; bottom: 0; left: 0; h-1; width: 100%; background: rgba(255,255,255,0.1);">
                                <div style="height: 3px; background: #34d399; width: ${progress}%;"></div>
                            </div>
                        `;
                        footerInfo = `<div style="font-size: 0.75rem; opacity: 0.7; margin-top: 0.5rem;">Ends: ${matureDateObj.toLocaleDateString('vi-VN')}</div>`;
                    }

                    if (expectedInterest > 0) {
                        extraValue = `<div style="font-size: 0.8rem; color: #6ee7b7; font-weight: 600;">+${formatVND(expectedInterest.toFixed(0))}</div>`;
                    }

                    // Fund Smart Tracking
                    if (a.type === 'Fund' && a.units > 0) {
                        const totalNAV = a.units * a.current_nav;
                        const profit = totalNAV - (a.units * a.purchase_price);
                        const profitPercent = (profit / (a.units * a.purchase_price) * 100).toFixed(2);
                        const color = profit >= 0 ? '#10b981' : '#ef4444';

                        extraValue = `
                            <div style="font-size: 0.75rem; background: rgba(0,0,0,0.2); padding: 0.4rem; border-radius: 0.5rem; margin-top: 0.5rem;">
                                <div style="display: flex; justify-content: space-between;">
                                    <span>Lãi/Lỗ:</span>
                                    <span style="color: ${color}; font-weight: 700;">${profit >= 0 ? '+' : ''}${formatVND(profit.toFixed(0))} (${profitPercent}%)</span>
                                </div>
                                <div style="display: flex; justify-content: space-between; opacity: 0.8; font-size: 0.7rem;">
                                    <span>Đơn giá:</span>
                                    <span>${formatVND(a.current_nav)}</span>
                                </div>
                            </div>
                        `;
                        // Update amount to show current total market value
                        a.amount = totalNAV;
                    }
                }

                card.innerHTML = `
                    <div class="asset-actions">
                        <button class="asset-action-btn edit-asset-btn" title="Edit">
                            <i class="fas fa-pen"></i>
                        </button>
                    </div>
                    <div class="asset-type" style="font-size: 0.75rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; opacity: 0.9;">${getAssetIcon(a.type)} ${escapeHtml(a.type)}</div>
                    <div class="asset-name" style="font-size: 1.1rem; font-weight: 700; margin: 0.2rem 0;">${escapeHtml(a.name)}</div>
                    <div class="asset-amount" style="font-size: 1.4rem; font-weight: 800; font-family: 'IBM Plex Sans', sans-serif;">${formatVND(a.amount)} ₫</div>
                    ${a.auto_contribution > 0 ? `<small>${a.contribution_source_id ? formatVND(a.auto_contribution) + ' ₫/tháng' : 'Góp tự động đang tạm dừng'}</small>` : ''}
                    ${extraValue}
                    ${footerInfo}
                    ${progressBar}
                `;

                // Add click listener to the pen
                card.querySelector('.edit-asset-btn').onclick = (e) => {
                    e.stopPropagation();
                    editAsset(a);
                };

                container.appendChild(card);
            });

            // Populate Payment Source Dropdown (Liquid only)
            if (EL.assetSelect) {
                // Keep "None"
                while (EL.assetSelect.options.length > 1) EL.assetSelect.remove(1);

                assets.filter(a => liquidTypes.includes(a.type)).forEach(a => {
                    const opt = document.createElement('option');
                    opt.value = a.id;
                    opt.textContent = `${a.name} (${formatVND(a.amount)})`;
                    EL.assetSelect.appendChild(opt);
                });
            }

            // Populate Funding Source dropdown in Asset Modal
            const fundingSource = document.getElementById('asset-source-id');
            if (fundingSource) {
                while (fundingSource.options.length > 1) fundingSource.remove(1);
                assets.filter(a => liquidTypes.includes(a.type)).forEach(a => {
                    const opt = document.createElement('option');
                    opt.value = a.id;
                    opt.textContent = `${a.name} (${formatVND(a.amount)})`;
                    fundingSource.appendChild(opt);
                });
            }

            // Populate Withdrawal Target dropdown
            const withdrawTarget = document.getElementById('withdraw-target-id');
            if (withdrawTarget) {
                withdrawTarget.innerHTML = '';
                assets.filter(a => liquidTypes.includes(a.type)).forEach(a => {
                    const opt = document.createElement('option');
                    opt.value = a.id;
                    opt.textContent = `${a.name} (${formatVND(a.amount)})`;
                    withdrawTarget.appendChild(opt);
                });
            }

        } catch (e) {
            console.warn('Assets offline fallback:', e);
            const cachedAssets = window.mtOffline ? window.mtOffline.getAssetsCache() : [];
            if (EL.assetSelect && Array.isArray(cachedAssets) && cachedAssets.length) {
                while (EL.assetSelect.options.length > 1) EL.assetSelect.remove(1);
                cachedAssets.filter(a => ['Cash', 'Bank', 'Other'].includes(a.type)).forEach(a => {
                    const opt = document.createElement('option');
                    opt.value = a.id;
                    opt.textContent = `${a.name} (${formatVND(a.amount)})`;
                    EL.assetSelect.appendChild(opt);
                });
            }
            if (EL.assetsLoading) EL.assetsLoading.textContent = 'Tài sản sẽ hiển thị khi kết nối lại.';
        }
    }

    // Asset Management
    function selectContributionSource(asset = {}) {
        const select = document.getElementById('contribution-source');
        const funding = document.getElementById('asset-source-id');
        select.length = 1;
        for (const option of Array.from(funding.options).slice(1)) {
            if (option.value !== String(asset.id)) select.add(option.cloneNode(true));
        }
        select.value = String(asset.contribution_source_id || '');
    }

    window.openAssetModal = () => {
        const modal = document.getElementById('asset-modal');
        const form = document.getElementById('asset-form');
        document.getElementById('asset-modal-title').textContent = "Add New Asset";
        if (modal) {
            modal.style.display = 'block';
            form.reset();
            selectContributionSource();
            document.getElementById('funding-source-group').style.display = 'block';
            document.getElementById('fund-details').style.display = 'none';
            document.getElementById('asset-id').value = '';
            document.getElementById('delete-asset-btn').style.display = 'none';
        }
    };

    window.closeAssetModal = () => {
        const modal = document.getElementById('asset-modal');
        if (modal) modal.style.display = 'none';
    };

    window.editAsset = (asset) => {
        const modal = document.getElementById('asset-modal');
        if (modal) {
            modal.style.display = 'block';
            document.getElementById('asset-modal-title').textContent = "Edit Asset";
            document.getElementById('asset-id').value = asset.id;
            document.getElementById('asset-name').value = asset.name;
            document.getElementById('asset-type').value = asset.type;

            // Format amount
            document.getElementById('asset-amount').value = formatVND(asset.current_amount ?? asset.amount) + 'đ';
            selectContributionSource(asset);

            document.getElementById('asset-interest').value = asset.interest_rate || '';
            document.getElementById('asset-start-date').value = asset.start_date || '';
            document.getElementById('asset-end-date').value = asset.end_date || '';
            document.getElementById('asset-auto').value = asset.auto_contribution ? formatVND(asset.auto_contribution) + 'đ' : '';

            // Fund Details
            const fundDiv = document.getElementById('fund-details');
            if (fundDiv) {
                fundDiv.style.display = asset.type === 'Fund' ? 'block' : 'none';
                document.getElementById('asset-units').value = asset.units || '';
                document.getElementById('asset-nav').value = asset.current_nav ? formatVND(asset.current_nav) : '';
                document.getElementById('asset-purchase-price').value = asset.purchase_price ? formatVND(asset.purchase_price) : '';
            }

            // Funding source only for new assets
            const fundingGroup = document.getElementById('funding-source-group');
            if (fundingGroup) fundingGroup.style.display = 'none';

            document.getElementById('delete-asset-btn').style.display = 'block';
            document.getElementById('withdraw-asset-btn').style.display = (asset.type !== 'Cash' && asset.type !== 'Bank') ? 'block' : 'none';
        }
    };

    // Asset Type Change logic
    document.getElementById('asset-type')?.addEventListener('change', (e) => {
        const fundDiv = document.getElementById('fund-details');
        if (fundDiv) {
            fundDiv.style.display = e.target.value === 'Fund' ? 'block' : 'none';
        }
    });

    window.deleteAsset = async () => {
        const id = document.getElementById('asset-id').value;
        if (!id) return;
        if (!confirm('Bạn có chắc không? Các giao dịch liên kết sẽ vẫn còn nhưng mất liên kết.')) return;

        try {
            const res = await fetch(`/api/assets/${id}`, { method: 'DELETE' });
            if (res.ok) {
                closeAssetModal();
                fetchAssets();
            } else {
                alert('Failed to delete asset');
            }
        } catch (e) {
            console.error(e);
            alert('Error deleting asset');
        }
    };

    // Form Submit
    document.getElementById('asset-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();

        const id = document.getElementById('asset-id').value;
        const amountInput = document.getElementById('asset-amount');
        const autoInput = document.getElementById('asset-auto');

        const data = {
            name: document.getElementById('asset-name').value,
            type: document.getElementById('asset-type').value,
            amount: getFullAmount(amountInput),
            interest_rate: parseFloat(document.getElementById('asset-interest').value) || 0,
            term_months: parseInt(document.getElementById('asset-interest')?.dataset?.term) || 0,
            start_date: document.getElementById('asset-start-date').value || null,
            end_date: document.getElementById('asset-end-date').value || null,
            auto_contribution: getFullAmount(autoInput),
            contribution_source_id: document.getElementById('contribution-source').value || null,
            source_asset_id: document.getElementById('asset-source-id')?.value || null,
            units: parseFloat(document.getElementById('asset-units')?.value) || 0,
            purchase_price: getFullAmount(document.getElementById('asset-purchase-price')),
            current_nav: getFullAmount(document.getElementById('asset-nav'))
        };

        try {
            let url = '/api/assets';
            let method = 'POST';
            if (id) {
                url = `/api/assets/${id}`;
                method = 'PUT';
            }

            const response = await fetch(url, {
                method: method,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                closeAssetModal();
                showToast(id ? 'Đã cập nhật tài sản' : 'Đã thêm tài sản mới', 'success');
                fetchAssets();
                fetchData(); // Refresh balance
            } else {
                const err = await response.json();
                showToast(err.error || 'Thất bại', 'error');
            }
        } catch (e) {
            console.error(e);
            showToast('Lỗi kết nối', 'error');
        }
    });

    // Formatting listeners for new inputs
    const assetAmount = document.getElementById('asset-amount');
    const assetAuto = document.getElementById('asset-auto');
    if (assetAmount) setupSmartInput(assetAmount);
    if (assetAuto) setupSmartInput(assetAuto);

    // Assets are loaded together with the selected month in fetchData().


    // ========== RICH TEXT EDITOR ==========
    let savedSelection = null;

    function saveSelection() {
        if (window.getSelection) {
            const sel = window.getSelection();
            if (sel.getRangeAt && sel.rangeCount) {
                return sel.getRangeAt(0);
            }
        }
        return null;
    }

    function restoreSelection(range) {
        if (range) {
            if (window.getSelection) {
                const sel = window.getSelection();
                sel.removeAllRanges();
                sel.addRange(range);
            }
        }
    }

    window.formatDoc = (command, value = null) => {
        document.execCommand(command, false, value);
        if (EL.diaryContent) EL.diaryContent.focus();
    };

    // Color picker fix: save selection on click, restore on change
    const colorPicker = document.getElementById('diary-color-picker');
    colorPicker?.addEventListener('mousedown', () => {
        savedSelection = saveSelection();
    });

    colorPicker?.addEventListener('input', (e) => {
        restoreSelection(savedSelection);
        formatDoc('foreColor', e.target.value);
    });

    // Add Checklist Function
    window.addChecklist = () => {
        if (!EL.diaryContent) return;
        EL.diaryContent.focus();

        const timestamp = Date.now();
        const checkboxId = `check-${timestamp}`;

        // Insert a new checklist item at the cursor
        // Added: logic to sync 'checked' attribute in the onchange handler
        const checklistHtml = `
            <div class="checklist-item" contenteditable="false">
                <input type="checkbox" id="${checkboxId}" onchange="this.parentElement.classList.toggle('completed', this.checked); if(this.checked) this.setAttribute('checked', ''); else this.removeAttribute('checked');">
                <span class="checklist-text" contenteditable="true" style="margin-left: 5px;">New task</span>
            </div>
        `;

        document.execCommand('insertHTML', false, checklistHtml);
    };

    // Event delegation to catch checkbox changes if they are loaded from history
    EL.diaryContent?.addEventListener('change', (e) => {
        if (e.target.type === 'checkbox') {
            const item = e.target.closest('.checklist-item');
            if (item) {
                const isChecked = e.target.checked;
                item.classList.toggle('completed', isChecked);

                // CRITICAL: Synchronize the 'checked' attribute so innerHTML captures it for saving
                if (isChecked) {
                    e.target.setAttribute('checked', '');
                } else {
                    e.target.removeAttribute('checked');
                }

                saveDiary(true); // Trigger auto-save immediately on state change
            }
        }
    });

    // Handle keys in checklist
    EL.diaryContent?.addEventListener('keydown', (e) => {
        const selection = window.getSelection();
        const anchorNode = selection.anchorNode;
        const checklistText = anchorNode?.parentElement?.closest('.checklist-text') ||
            (anchorNode?.classList?.contains('checklist-text') ? anchorNode : null);

        if (e.key === 'Enter' && checklistText) {
            e.preventDefault();
            addChecklist();
        }

        if (e.key === 'Backspace' && checklistText) {
            // If the checklist item is empty or the cursor is at the start, delete the whole block
            if (checklistText.textContent.trim() === '' || (selection.anchorOffset === 0)) {
                const item = checklistText.closest('.checklist-item');
                if (item) {
                    e.preventDefault();
                    // Move cursor to before the item before removing it
                    const prevSibling = item.previousElementSibling;
                    item.remove();

                    // If there was a trailing <br> (empty div) from addChecklist, remove it too if next
                    // But for simplicity, we just focus back on the editor
                    EL.diaryContent.focus();
                }
            }
        }
    });

    // ========== FINANCIAL GOALS ==========
    const GOAL_TYPE_LABELS = {
        'savings': '💰 Tiết kiệm',
        'income': '📈 Thu nhập',
        'expense_limit': '📉 Giới hạn chi tiêu',
        'custom': '✨ Cá nhân'
    };

    // Populate year selector
    function initGoalYearSelector() {
        if (!EL.goalYearSelector) return;
        const currentYear = new Date().getFullYear();
        EL.goalYearSelector.innerHTML = '';
        for (let y = currentYear + 1; y >= currentYear - 2; y--) {
            const opt = document.createElement('option');
            opt.value = y;
            opt.textContent = `Năm ${y}`;
            if (y === currentYear) opt.selected = true;
            EL.goalYearSelector.appendChild(opt);
        }
        EL.goalYearSelector.addEventListener('change', () => {
            fetchGoals(parseInt(EL.goalYearSelector.value));
        });
    }

    async function fetchGoals(year) {
        if (!EL.goalsTrack) return;
        try {
            const response = await fetch(`/api/goals?year=${year}`);
            const goals = await response.json();
            renderGoals(goals);
        } catch (e) {
            console.error('Error fetching goals:', e);
        }
    }

    function formatGoalAmount(val) {
        if (val == null || val === '') return '—';
        const num = Number(val);
        if (isNaN(num)) return val;
        if (num >= 1000000) return `${(num / 1000000).toLocaleString('vi-VN', { maximumFractionDigits: 1 })}tr`;
        if (num >= 1000) return `${(num / 1000).toLocaleString('vi-VN', { maximumFractionDigits: 0 })}k`;
        return num.toLocaleString('vi-VN');
    }

    function renderGoals(goals) {
        if (!EL.goalsTrack) return;

        if (!goals || goals.length === 0) {
            EL.goalsTrack.innerHTML = '';
            EL.goalsTrack.appendChild(EL.goalsEmpty);
            EL.goalsEmpty.style.display = 'flex';

            // Reset summary
            if (EL.goalsSummary.completed) EL.goalsSummary.completed.textContent = '0/0';
            if (EL.goalsSummary.progress) EL.goalsSummary.progress.style.width = '0%';
            if (EL.goalsSummary.percent) EL.goalsSummary.percent.textContent = '0%';
            return;
        }

        EL.goalsEmpty.style.display = 'none';
        EL.goalsTrack.innerHTML = '';

        let completedCount = 0;
        let totalProgressPct = 0;

        goals.forEach((goal, index) => {
            const card = document.createElement('div');
            const color = goal.color || '#6366f1';
            const icon = goal.icon || '🎯';

            card.className = `goal-card ${goal.is_completed ? 'completed' : ''}`;
            card.style.setProperty('--goal-color', color);
            card.style.animationDelay = `${index * 0.1}s`;

            const progress = goal.is_completed ? 100 : (
                goal.target_amount > 0
                    ? Math.min(100, Math.round((goal.current_amount / goal.target_amount) * 100))
                    : 0
            );

            if (goal.is_completed) completedCount++;
            totalProgressPct += progress;

            card.innerHTML = `
                <div class="goal-header">
                    <div class="goal-icon" style="background: ${color}20; color: ${color};">${icon}</div>
                    <div class="goal-info">
                        <div class="goal-title">${goal.title}</div>
                        <div class="goal-type-badge">${getGoalTypeText(goal.goal_type)}</div>
                    </div>
                </div>
                <div class="goal-progress-section">
                    <div class="goal-progress-text">
                        <span>${formatGoalAmount(goal.is_completed ? Math.max(goal.current_amount || 0, goal.target_amount || 0) : goal.current_amount)} / ${formatGoalAmount(goal.target_amount)}</span>
                        <span>${progress}%</span>
                    </div>
                    <div class="goal-progress-mini">
                        <div class="goal-progress-fill" style="width: ${progress}%; background: ${color};"></div>
                    </div>
                </div>
                <div class="goal-status">
                    ${goal.is_completed ? '<span>✅ Hoàn thành</span>' : '<span>⏳ Đang thực hiện</span>'}
                    <div class="goal-toggle-check ${goal.is_completed ? 'checked' : ''}" title="${goal.is_completed ? 'Bỏ đánh dấu' : 'Đánh dấu hoàn thành'}">
                        <i class="fas fa-check"></i>
                    </div>
                </div>

                <!-- Journal Popover -->
                <div class="goal-journal-popover" style="--goal-color: ${color}">
                    <div class="journal-popover-header">
                        <i class="fas fa-journal-whills"></i>
                        <span>Nhật ký tiến độ</span>
                    </div>
                    <div class="journal-popover-content">
                        ${goal.notes ? goal.notes.replace(/\n/g, '<br>') : '<span class="journal-empty-note">Chưa có ghi chú nào cho mục tiêu này.</span>'}
                    </div>
                </div>
            `;

            // Card click for edit (except toggle)
            card.addEventListener('click', (e) => {
                if (e.target.closest('.goal-toggle-check')) return;
                openGoalModal(goal);
            });

            // Toggle click logic
            const toggle = card.querySelector('.goal-toggle-check');
            if (toggle) {
                toggle.addEventListener('click', async (e) => {
                    e.stopPropagation();
                    try {
                        const res = await fetch(`/api/goals/${goal.id}/toggle`, { method: 'PATCH' });
                        const data = await res.json();
                        if (data.success) {
                            const year = EL.goalYearSelector ? parseInt(EL.goalYearSelector.value) : new Date().getFullYear();
                            fetchGoals(year);
                        }
                    } catch (err) {
                        console.error('Toggle error:', err);
                    }
                });
            }

            EL.goalsTrack.appendChild(card);
        });

        // Update Yearly Summary
        const avgProgress = goals.length > 0 ? Math.round(totalProgressPct / goals.length) : 0;
        if (EL.goalsSummary.completed) EL.goalsSummary.completed.textContent = `${completedCount}/${goals.length}`;
        if (EL.goalsSummary.progress) EL.goalsSummary.progress.style.width = `${avgProgress}%`;
        if (EL.goalsSummary.percent) EL.goalsSummary.percent.textContent = `${avgProgress}%`;
    }

    function getGoalTypeText(type) {
        const types = {
            'savings': 'Tiết kiệm',
            'income': 'Thu nhập',
            'expense_limit': 'Giới hạn chi',
            'custom': 'Cá nhân'
        };
        return types[type] || 'Khác';
    }

    function openGoalModal(goalData) {
        if (!EL.goalModal) return;
        const isEdit = goalData && goalData.id;

        EL.goalModalTitle.textContent = isEdit ? 'Chỉnh Sửa Mục Tiêu' : 'Thêm Mục Tiêu Mới';
        EL.goalId.value = isEdit ? goalData.id : '';
        EL.goalTitle.value = isEdit ? goalData.title : '';
        EL.goalType.value = isEdit ? goalData.goal_type : 'savings';
        EL.goalTarget.value = isEdit ? goalData.target_amount : '';
        EL.goalCurrent.value = isEdit ? goalData.current_amount : '';
        EL.goalNotes.value = isEdit ? (goalData.notes || '') : '';

        // Trigger UI update logic for labels/placeholders
        EL.goalType.dispatchEvent(new Event('change'));

        // Show/hide delete button
        EL.deleteGoalBtn.style.display = isEdit ? 'block' : 'none';

        // Set icon picker
        const activeIcon = isEdit ? (goalData.icon || '🎯') : '🎯';
        EL.goalIconPicker.querySelectorAll('.icon-opt').forEach(btn => {
            btn.classList.toggle('selected', btn.dataset.icon === activeIcon);
        });

        // Set color picker
        const activeColor = isEdit ? (goalData.color || '#6366f1') : '#6366f1';
        EL.goalColorPicker.querySelectorAll('.color-opt').forEach(btn => {
            btn.classList.toggle('selected', btn.dataset.color === activeColor);
        });

        EL.goalModal.style.display = 'flex';
    }

    function closeGoalModal() {
        if (EL.goalModal) EL.goalModal.style.display = 'none';
    }
    // Expose globally for onclick
    window.closeGoalModal = closeGoalModal;

    async function saveGoal(e) {
        e.preventDefault();
        const id = EL.goalId.value;
        const title = EL.goalTitle.value.trim();
        const goalType = EL.goalType.value;
        const targetRaw = EL.goalTarget.value.trim();
        const currentRaw = EL.goalCurrent.value.trim();
        const year = EL.goalYearSelector ? parseInt(EL.goalYearSelector.value) : new Date().getFullYear();

        // Parse target: support "100tr" "50m" "24"
        let targetAmount = null;
        if (targetRaw) {
            const normalized = targetRaw.replace(WHITESPACE_REGEX, '').replace(DOT_REGEX, '').replace(COMMA_REGEX, '.');
            if (normalized.match(/tr|triệu/i)) {
                targetAmount = parseFloat(normalized) * 1000000;
            } else if (normalized.match(/m$/i)) {
                targetAmount = parseFloat(normalized) * 1000000;
            } else if (normalized.match(/k$/i)) {
                targetAmount = parseFloat(normalized) * 1000;
            } else {
                targetAmount = parseFloat(normalized);
            }
            if (isNaN(targetAmount)) targetAmount = null;
        } else if (goalType === 'custom') {
            // Default to 100 for custom goals if not specified
            targetAmount = 100;
        }

        let currentAmount = 0;
        if (currentRaw) {
            const normalizedC = currentRaw.replace(WHITESPACE_REGEX, '').replace(DOT_REGEX, '').replace(COMMA_REGEX, '.');
            if (normalizedC.match(/tr|triệu/i)) {
                currentAmount = parseFloat(normalizedC) * 1000000;
            } else if (normalizedC.match(/m$/i)) {
                currentAmount = parseFloat(normalizedC) * 1000000;
            } else if (normalizedC.match(/k$/i)) {
                currentAmount = parseFloat(normalizedC) * 1000;
            } else {
                currentAmount = parseFloat(normalizedC);
            }
            if (isNaN(currentAmount)) currentAmount = 0;
        }

        const selectedIcon = EL.goalIconPicker.querySelector('.icon-opt.selected')?.dataset.icon || '🎯';
        const selectedColor = EL.goalColorPicker.querySelector('.color-opt.selected')?.dataset.color || '#6366f1';
        const notes = EL.goalNotes.value.trim();

        const body = {
            title,
            goal_type: goalType,
            target_amount: targetAmount,
            current_amount: currentAmount,
            year,
            icon: selectedIcon,
            color: selectedColor,
            notes: notes
        };

        try {
            let response;
            if (id) {
                response = await fetch(`/api/goals/${id}`, {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body)
                });
            } else {
                response = await fetch('/api/goals', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(body)
                });
            }
            const result = await response.json();
            if (result.success) {
                closeGoalModal();
                fetchGoals(year);
                showToast(id ? 'Đã cập nhật mục tiêu!' : 'Đã thêm mục tiêu mới!', 'success');
            } else {
                showToast(result.error || 'Lỗi khi lưu mục tiêu', 'error');
            }
        } catch (err) {
            console.error('Save goal error:', err);
            showToast('Lỗi kết nối', 'error');
        }
    }

    async function deleteGoalFromModal() {
        const id = EL.goalId.value;
        if (!id) return;
        if (!confirm('Bạn có chắc muốn xóa mục tiêu này?')) return;

        try {
            const response = await fetch(`/api/goals/${id}`, { method: 'DELETE' });
            const result = await response.json();
            if (result.success) {
                closeGoalModal();
                const year = EL.goalYearSelector ? parseInt(EL.goalYearSelector.value) : new Date().getFullYear();
                fetchGoals(year);
                showToast('Đã xóa mục tiêu', 'success');
            } else {
                showToast(result.error || 'Lỗi khi xóa', 'error');
            }
        } catch (err) {
            console.error('Delete goal error:', err);
            showToast('Lỗi kết nối', 'error');
        }
    }
    // Expose globally for onclick
    window.deleteGoalFromModal = deleteGoalFromModal;

    // Icon picker interaction
    if (EL.goalIconPicker) {
        EL.goalIconPicker.addEventListener('click', (e) => {
            const btn = e.target.closest('.icon-opt');
            if (!btn) return;
            EL.goalIconPicker.querySelectorAll('.icon-opt').forEach(b => b.classList.remove('selected'));
            btn.classList.add('selected');
        });
    }

    // Color picker interaction
    if (EL.goalColorPicker) {
        EL.goalColorPicker.addEventListener('click', (e) => {
            const btn = e.target.closest('.color-opt');
            if (!btn) return;
            EL.goalColorPicker.querySelectorAll('.color-opt').forEach(b => b.classList.remove('selected'));
            btn.classList.add('selected');
        });
    }

    // Goal form submit
    if (EL.goalForm) {
        EL.goalForm.addEventListener('submit', saveGoal);
    }

    // Goal type change to update UI
    if (EL.goalType) {
        EL.goalType.addEventListener('change', () => {
            const val = EL.goalType.value;
            const isAuto = ['savings', 'income', 'expense_limit'].includes(val);
            const isCustom = (val === 'custom');

            EL.goalCurrent.disabled = isAuto;

            // Labels
            const targetLabel = EL.goalTarget.parentElement.querySelector('label');
            const currentLabel = EL.goalCurrent.parentElement.querySelector('label');

            if (isAuto) {
                EL.goalCurrent.placeholder = "Tự động tính toán từ giao dịch...";
                if (currentLabel) currentLabel.innerHTML = 'Số tiền hiện tại <span style="font-size: 0.75rem; color: var(--primary); font-weight: 700;">(TỰ ĐỘNG)</span>';
                if (targetLabel) targetLabel.textContent = 'Mục tiêu (số tiền)';
                EL.goalTarget.placeholder = "VD: 100tr";
            } else if (isCustom) {
                EL.goalCurrent.placeholder = "VD: 50 (%)";
                if (currentLabel) currentLabel.textContent = 'Tiến độ hiện tại (%)';
                if (targetLabel) targetLabel.textContent = 'Mục tiêu (%)';
                EL.goalTarget.placeholder = "Mặc định: 100 (%)";
            } else {
                EL.goalCurrent.placeholder = "0";
                if (currentLabel) currentLabel.textContent = 'Số tiền hiện tại';
                if (targetLabel) targetLabel.textContent = 'Mục tiêu (số tiền)';
                EL.goalTarget.placeholder = "VD: 100tr";
            }
        });
    }

    if (EL.goalPrevBtn && EL.goalsTrack) {
        EL.goalPrevBtn.addEventListener('click', () => {
            EL.goalsTrack.scrollBy({ left: -300, behavior: 'smooth' });
        });
    }
    if (EL.goalNextBtn && EL.goalsTrack) {
        EL.goalNextBtn.addEventListener('click', () => {
            EL.goalsTrack.scrollBy({ left: 300, behavior: 'smooth' });
        });
    }

    // Add Goal button
    if (EL.addGoalBtn) {
        EL.addGoalBtn.addEventListener('click', () => openGoalModal(null));
    }

    // Close modal on outside click
    if (EL.goalModal) {
        EL.goalModal.addEventListener('click', (e) => {
            if (e.target === EL.goalModal) closeGoalModal();
        });
    }

    // Init goals on page load
    initGoalYearSelector();
    runWhenIdle(() => fetchGoals(new Date().getFullYear()), 1000);

    // ========== WITHDRAWAL LOGIC ==========
    window.openWithdrawalModal = (asset) => {
        const modal = document.getElementById('withdrawal-modal');
        if (!modal) return;

        document.getElementById('withdraw-asset-id').value = asset.id;
        document.getElementById('withdraw-asset-name').textContent = asset.name;
        document.getElementById('withdraw-amount').value = formatVND(asset.amount);
        document.getElementById('withdraw-max-hint').textContent = `Số dư khả dụng: ${formatVND(asset.amount)} ₫`;

        modal.style.display = 'block';
    };

    window.closeWithdrawalModal = () => {
        const modal = document.getElementById('withdrawal-modal');
        if (modal) modal.style.display = 'none';
    };

    const withdrawBtnInModal = document.getElementById('withdraw-asset-btn');
    if (withdrawBtnInModal) {
        withdrawBtnInModal.onclick = () => {
            const id = document.getElementById('asset-id').value;
            const name = document.getElementById('asset-name').value;
            const amountInput = document.getElementById('asset-amount');
            const amountValue = getFullAmount(amountInput);

            openWithdrawalModal({ id, name, amount: amountValue });
            closeAssetModal();
        };
    }

    document.getElementById('withdrawal-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();

        const data = {
            asset_id: document.getElementById('withdraw-asset-id').value,
            target_asset_id: document.getElementById('withdraw-target-id').value,
            amount: getFullAmount(document.getElementById('withdraw-amount'))
        };

        if (!data.target_asset_id) {
            showToast('Vui lòng chọn tài khoản nhận tiền', 'warning');
            return;
        }

        try {
            const response = await fetch('/api/assets/withdraw', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(data)
            });

            if (response.ok) {
                closeWithdrawalModal();
                showToast('Đã rút tiền thành công', 'success');
                const selectedMonth = EL.monthSelector ? EL.monthSelector.value : null;
                fetchData(selectedMonth); // Refreshes assets, transactions, budgets and balance
            } else {
                const err = await response.json();
                showToast(err.error || 'Rút tiền thất bại', 'error');
            }
        } catch (e) {
            console.error(e);
            showToast('Lỗi kết nối', 'error');
        }
    });

    // Close modals on escape key
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            closeAssetModal();
            closeWithdrawalModal();
        }
    });

});
