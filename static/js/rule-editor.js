/* Конструктор правил админки.
   Условия рисуются обычными словами: «Самая длинная просрочка (по основному долгу, за 24 мес.) больше 120 дн.».
   Дерево условий рисуется рекурсивно (без фреймворка), страница правила — Alpine.js (ruleEditor / conditionField). */
(function () {
    /* Перевод: русский текст — ключ, переводы приходят с сервера в catalog.texts */
    let texts = null;
    function T(text) {
        if (texts === null) {
            const node = document.getElementById('catalog');
            texts = node ? (JSON.parse(node.textContent).texts || {}) : {};
        }
        return texts[text] || text;
    }
    window.aosT = T;

    const SOURCE_KEYS = {
        katm: 'Кредитная история (КАТМ)', mib: 'Долги и запреты (МИБ)', own_history: 'Наши кредиты (Ecofin)',
        application: 'Данные заявки', results: 'Результаты других факторов',
    };
    const NO_VALUE_OPS = ['is_null', 'is_not_null', 'is_empty', 'not_empty'];
    const NUMBER_TYPES = ['number', 'money', 'days'];
    const INPUT = 'text-xs py-1.5 px-2 rounded-lg border border-zinc-200 bg-white';

    let catalog = {metrics: [], params: [], param_values: {}, rules: [], dictionaries: [], dictionary_names: {},
        labels: {ops: {}, simple_ops: [], params: {}, values: {}, units: {}, results: {}}};

    function el(tag, attrs = {}, children = []) {
        const node = document.createElement(tag);
        for (const [key, value] of Object.entries(attrs)) {
            if (key === 'class') node.className = value;
            else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
            else if (value !== undefined && value !== null) node.setAttribute(key, value);
        }
        for (const child of [].concat(children)) {
            if (child !== null && child !== undefined) node.append(child.nodeType ? child : document.createTextNode(child));
        }
        return node;
    }

    function replace(target, source) {
        for (const key of Object.keys(target)) delete target[key];
        Object.assign(target, source);
    }

    const metricByCode = code => catalog.metrics.find(m => m.code === code);
    const typeOf = code => (metricByCode(code) || {}).type || 'number';
    const unitOf = type => catalog.labels.units[type] || '';

    function formatNumber(value) {
        if (typeof value !== 'number') return value ?? '';
        return Number.isInteger(value) ? value.toLocaleString('ru-RU').replace(/ /g, ' ') : String(value);
    }

    function parseNumber(text) {
        const n = Number(String(text).replace(/\s/g, '').replace(',', '.'));
        return Number.isFinite(n) ? n : 0;
    }

    function metricSelect(value, onChange, {allowSelf = false, withResults = true, selfLabel = null} = {}) {
        const select = el('select', {class: INPUT + ' max-w-sm', onchange: e => onChange(e.target.value)});
        select.append(el('option', {value: ''}, allowSelf ? `(${selfLabel || T('значение этого фактора')})` : T('— что проверяем —')));
        for (const [source, key] of Object.entries(SOURCE_KEYS)) {
            const label = T(key);
            if (source === 'results' && !withResults) continue;
            const group = el('optgroup', {label});
            for (const m of catalog.metrics.filter(m => m.source === source)) {
                group.append(el('option', {value: m.code, title: m.code}, m.name));
            }
            if (group.children.length) select.append(group);
        }
        select.value = value || '';
        return select;
    }

    function parseList(text) {
        return text.split(',').map(s => s.trim()).filter(Boolean).map(s => (/^-?\d+(\.\d+)?$/.test(s) ? Number(s) : s));
    }

    /* Параметры метрики: «Какие кредиты», «За период, дней»… */
    function paramsEditor(code, params, onChange) {
        const metric = metricByCode(code);
        const box = el('span', {class: 'inline-flex flex-wrap items-center gap-2'});
        if (!metric) return box;
        for (const [name, schema] of Object.entries(metric.params || {})) {
            const info = catalog.labels.params[name] || {};
            const label = info.label || schema.title || name;
            const current = params[name];
            const set = value => {
                if (value === '' || value === undefined || value === false || (Array.isArray(value) && !value.length)) delete params[name];
                else params[name] = value;
                onChange();
            };
            let input;
            if (schema.enum || name === 'dictionary') {
                const options = name === 'dictionary'
                    ? catalog.dictionaries.map(v => [v, catalog.dictionary_names[v] || v])
                    : schema.enum.map(v => [v, (info.values || {})[v] || v]);
                input = el('select', {class: INPUT, onchange: e => set(e.target.value)},
                    [el('option', {value: ''}, T('по умолчанию')), ...options.map(([v, l]) => el('option', {value: v}, l))]);
                input.value = current ?? '';
            } else if (name === 'result') {
                input = el('select', {class: INPUT, onchange: e => set(e.target.value)},
                    Object.entries(catalog.labels.results).map(([v, l]) => el('option', {value: v}, l)));
                input.value = current ?? 'manual';
                if (current === undefined) params[name] = 'manual';
            } else if (schema.type === 'boolean') {
                input = el('input', {type: 'checkbox', class: 'w-4 h-4 accent-zinc-900', onchange: e => set(e.target.checked)});
                input.checked = !!current;
            } else if (name === 'levels') {
                input = el('select', {class: INPUT, onchange: e => set(e.target.value ? [Number(e.target.value)] : '')},
                    [el('option', {value: ''}, T('любые')), el('option', {value: '1'}, T('ключевые')), el('option', {value: '2'}, T('второстепенные'))]);
                input.value = (current || [])[0] ?? '';
            } else if (schema.type === 'array') {
                input = el('input', {type: 'text', class: INPUT + ' w-40', placeholder: T('через запятую'),
                    value: (current || []).join(', '), onchange: e => set(parseList(e.target.value))});
            } else if (schema.type === 'integer') {
                input = el('input', {type: 'number', class: INPUT + ' w-20', placeholder: T('по умолч.'), value: current ?? '',
                    onchange: e => set(e.target.value === '' ? '' : Number(e.target.value))});
            } else {
                input = el('input', {type: 'text', class: INPUT + ' w-32', value: current ?? '', onchange: e => set(e.target.value)});
            }
            box.append(el('label', {class: 'inline-flex items-center gap-1 text-[11px] text-zinc-500'}, [label, input]));
        }
        return box;
    }

    function valueMode(node) {
        const v = node.value;
        if (v && typeof v === 'object' && !Array.isArray(v)) return v.ref ? 'threshold' : 'param';
        return 'number';
    }

    /* Значение сравнения: по типу метрики — да/нет, выбор из вариантов, число с единицей или текст */
    function valueEditor(node, type, code, onChange, allowThreshold) {
        const box = el('span', {class: 'inline-flex items-center gap-1.5 flex-wrap'});
        const variants = catalog.labels.values[code];
        const draw = () => {
            box.innerHTML = '';
            if (type === 'bool') {
                const select = el('select', {class: INPUT, onchange: e => { node.value = e.target.value === 'true'; onChange(); }},
                    [el('option', {value: 'true'}, T('да')), el('option', {value: 'false'}, T('нет'))]);
                select.value = String(node.value !== false);
                if (typeof node.value !== 'boolean') node.value = true;
                box.append(select);
                return;
            }
            if (variants) {
                const select = el('select', {class: INPUT, onchange: e => { node.value = e.target.value; onChange(); }},
                    Object.entries(variants).map(([v, l]) => el('option', {value: v}, l)));
                if (!(node.value in variants)) node.value = Object.keys(variants)[0];
                select.value = node.value;
                box.append(select);
                return;
            }
            if (!NUMBER_TYPES.includes(type)) {
                const list = Array.isArray(node.value);
                box.append(el('input', {type: 'text', class: INPUT + ' w-40', placeholder: list ? T('через запятую') : '',
                    value: list ? node.value.join(', ') : (node.value ?? ''),
                    onchange: e => { node.value = list || ['in', 'not_in', 'starts_with', 'subset_of', 'not_subset_of', 'intersects', 'not_intersects'].includes(node.op) && e.target.value.includes(',') ? parseList(e.target.value) : e.target.value; onChange(); }}));
                return;
            }
            const mode = valueMode(node);
            if (mode === 'number') {
                if (typeof node.value !== 'number') node.value = 0;
                box.append(el('input', {type: 'text', inputmode: 'decimal', class: INPUT + ' w-32 text-right font-mono',
                    value: formatNumber(node.value), onchange: e => { node.value = parseNumber(e.target.value); e.target.value = formatNumber(node.value); onChange(); }}));
                box.append(el('span', {class: 'text-[11px] text-zinc-500'}, unitOf(type)));
            } else if (mode === 'param') {
                const select = el('select', {class: INPUT, onchange: e => { node.value.param = e.target.value; onChange(); draw(); }},
                    catalog.params.map(p => el('option', {value: p}, `${p} (${formatNumber(catalog.param_values[p])})`)));
                select.value = node.value.param;
                box.append(select, '×', el('input', {type: 'number', step: 'any', class: INPUT + ' w-16', value: node.value.mul ?? 1,
                    onchange: e => { const n = Number(e.target.value); if (n === 1) delete node.value.mul; else node.value.mul = n; onChange(); }}));
            } else {
                box.append(el('span', {class: 'text-xs text-zinc-700'}, T('порога фактора')));
            }
            const modes = [['number', T('число')], ['param', T('из общих значений')]];
            if (allowThreshold) modes.push(['threshold', T('порог фактора')]);
            const modeSelect = el('select', {class: INPUT + ' text-zinc-500', title: T('Откуда берётся число'), onchange: e => {
                node.value = {number: 0, param: {param: catalog.params[0] || ''}, threshold: {ref: 'threshold'}}[e.target.value];
                onChange(); draw();
            }}, modes.map(([v, l]) => el('option', {value: v}, l)));
            modeSelect.value = mode;
            box.append(modeSelect);
        };
        draw();
        return box;
    }

    function opsFor(type) {
        const ops = catalog.labels.ops;
        const order = type === 'bool' ? ['eq', 'ne']
            : NUMBER_TYPES.includes(type) ? ['gt', 'gte', 'lt', 'lte', 'eq', 'ne']
            : type === 'list' ? ['not_empty', 'is_empty', 'intersects', 'not_intersects', 'subset_of', 'not_subset_of']
            : ['eq', 'ne', 'starts_with', 'contains', 'in', 'not_in', 'is_null', 'is_not_null'];
        return order.map(op => [op, type === 'bool' ? (op === 'eq' ? '—' : T('— не')) : ops[op]]);
    }

    function leafEditor(node, onChange, ctx) {
        const row = el('div', {class: 'flex flex-wrap items-center gap-1.5'});
        const draw = () => {
            row.innerHTML = '';
            const code = node.metric || node.fact || '';
            const type = code ? typeOf(code) : ctx.selfType();
            row.append(metricSelect(code, value => {
                delete node.fact;
                if (value) node.metric = value; else delete node.metric;
                node.params = {};
                const newType = value ? typeOf(value) : ctx.selfType();
                node.op = opsFor(newType)[0][0];
                node.value = newType === 'bool' ? true : NUMBER_TYPES.includes(newType) ? 0 : '';
                if (NO_VALUE_OPS.includes(node.op)) delete node.value;
                onChange(); draw();
            }, ctx));
            if (!node.params) node.params = {};
            if (code) row.append(paramsEditor(code, node.params, onChange));
            const options = opsFor(type);
            if (!options.some(([op]) => op === (node.op || 'eq'))) options.push([node.op, catalog.labels.ops[node.op] || node.op]);
            const op = el('select', {class: INPUT, onchange: e => {
                node.op = e.target.value;
                if (NO_VALUE_OPS.includes(node.op)) delete node.value; else if (node.value === undefined) node.value = 0;
                onChange(); draw();
            }}, options.map(([v, l]) => el('option', {value: v}, l)));
            op.value = node.op || 'eq';
            row.append(op);
            if (!NO_VALUE_OPS.includes(node.op || 'eq')) row.append(valueEditor(node, type, code, onChange, !code && ctx.allowSelf));
        };
        draw();
        return row;
    }

    function groupEditor(node, onChange, ctx, onRemove) {
        const negated = 'not' in node;
        const inner = negated ? node.not : node;
        const key = 'any' in inner ? 'any' : 'all';
        const box = el('div', {class: 'border border-zinc-200 rounded-lg p-2 space-y-1.5 bg-zinc-50/50'});
        const head = el('div', {class: 'flex items-center gap-2 flex-wrap text-xs text-zinc-600'});
        const keySelect = el('select', {class: INPUT, onchange: e => {
            const items = inner[key];
            delete inner[key];
            inner[e.target.value] = items;
            onChange(); rerender();
        }}, [el('option', {value: 'all'}, T('выполнены ВСЕ условия')), el('option', {value: 'any'}, T('выполнено ХОТЯ БЫ ОДНО'))]);
        keySelect.value = key;
        const not = el('input', {type: 'checkbox', class: 'w-4 h-4 accent-zinc-900', onchange: e => {
            if (e.target.checked) replace(node, {not: {...inner}}); else replace(node, {...node.not});
            onChange(); rerender();
        }});
        not.checked = negated;
        head.append(el('span', {}, T('Если')), keySelect,
            el('label', {class: 'inline-flex items-center gap-1 text-[11px] text-zinc-500', title: T('Условие наоборот')}, [not, T('наоборот')]));
        if (onRemove) head.append(el('button', {type: 'button', class: 'ml-auto text-[11px] text-zinc-400 hover:text-rose-600 cursor-pointer', onclick: onRemove}, T('убрать')));
        box.append(head);

        const list = el('div', {class: 'space-y-1.5 pl-3 border-l-2 border-zinc-200'});
        inner[key].forEach((child, index) => {
            const remove = () => { inner[key].splice(index, 1); onChange(); rerender(); };
            if ('all' in child || 'any' in child || 'not' in child) {
                list.append(groupEditor(child, onChange, ctx, remove));
            } else {
                list.append(el('div', {class: 'flex items-start gap-1.5'}, [leafEditor(child, onChange, ctx),
                    el('button', {type: 'button', class: 'text-zinc-400 hover:text-rose-600 text-sm px-1 cursor-pointer', title: T('Убрать условие'), onclick: remove}, '×')]));
            }
        });
        box.append(list);
        box.append(el('div', {class: 'flex gap-3 pl-3'}, [
            el('button', {type: 'button', class: 'text-[11px] text-zinc-600 hover:text-zinc-900 cursor-pointer', onclick: () => {
                inner[key].push(newLeaf(ctx)); onChange(); rerender();
            }}, T('+ ещё условие')),
            el('button', {type: 'button', class: 'text-[11px] text-zinc-600 hover:text-zinc-900 cursor-pointer', onclick: () => {
                inner[key].push({any: [newLeaf(ctx)]}); onChange(); rerender();
            }}, T('+ группа условий')),
        ]));

        function rerender() {
            box.replaceWith(groupEditor(node, onChange, ctx, onRemove));
        }
        return box;
    }

    function newLeaf(ctx) {
        if (ctx.allowSelf) {
            const type = ctx.selfType();
            return type === 'bool' ? {op: 'eq', value: true} : {op: 'gt', value: 0};
        }
        const first = catalog.metrics.find(m => m.source !== 'results' || ctx.withResults);
        return {metric: first?.code, op: 'eq', value: true};
    }

    /* Корень условия. node меняется на месте; {} — «всегда» */
    function mountCondition(container, node, onChange, options = {}) {
        const ctx = {allowSelf: false, withResults: true, selfType: () => 'number', ...options};
        container.innerHTML = '';
        if (!node || !Object.keys(node).length) {
            container.append(el('div', {class: 'flex items-center gap-2 text-xs text-zinc-500'}, [
                T('Без условия — срабатывает всегда.'),
                el('button', {type: 'button', class: 'text-zinc-900 underline cursor-pointer', onclick: () => {
                    replace(node, {all: [newLeaf(ctx)]});
                    onChange(); mountCondition(container, node, onChange, options);
                }}, T('Добавить условие')),
            ]));
            return;
        }
        if (!('all' in node || 'any' in node || 'not' in node)) replace(node, {all: [{...node}]});
        container.append(groupEditor(node, () => onChange(), ctx, () => {
            replace(node, {}); onChange(); mountCondition(container, node, onChange, options);
        }));
    }

    function clean(value) {
        // Служебные поля и пустые параметры не сохраняются
        return JSON.parse(JSON.stringify(value, (key, v) => {
            if (key === '_id' || key === '_complex') return undefined;
            if (key === 'params' && v && typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length) return undefined;
            return v;
        }));
    }

    let ids = 0;
    const withIds = list => (list || []).map(item => ({...item, _id: ++ids}));

    /* Простое условие: «значение фактора больше N» — его можно показать одной строкой */
    function simpleLeaf(when) {
        if (!when) return null;
        let leaf = when;
        if (when.all && when.all.length === 1) leaf = when.all[0];
        if (leaf.all || leaf.any || leaf.not || leaf.metric || leaf.fact) return null;
        if (!['gt', 'gte', 'lt', 'lte', 'eq', 'ne'].includes(leaf.op || 'eq')) return null;
        return leaf;
    }

    window.RuleEditor = {setCatalog(data) { catalog = data; }, mountCondition, paramsEditor, metricSelect, clean, withIds};

    /* Alpine: страница правила */
    window.ruleEditor = function (initial) {
        const outcomes = withIds(initial.outcomes).map(o => {
            const leaf = simpleLeaf(o.when);
            if (leaf) o.when = leaf; // одиночное условие хранится как есть, без группы
            return o;
        });
        return {
            metric: initial.metric || '',
            params: initial.metric_params || {},
            thresholdDefault: initial.threshold_default,
            thresholdCases: withIds(initial.threshold_cases),
            outcomes,
            guards: withIds(initial.guards),
            dirty: false,
            labels: catalog.labels,
            metricName() { return (metricByCode(this.metric) || {}).name || T('значение'); },
            lc(text) { return text && !(text.length > 1 && text[1] === text[1].toUpperCase() && text[1] !== text[1].toLowerCase()) ? text[0].toLowerCase() + text.slice(1) : text; },
            metricType() { return this.metric ? typeOf(this.metric) : 'number'; },
            isNumberMetric() { return NUMBER_TYPES.includes(this.metricType()); },
            unit() { return unitOf(this.metricType()); },
            simpleOps() { return opsFor(this.metricType()).filter(([op]) => !NO_VALUE_OPS.includes(op)); },
            isSimple(o) { return !o._complex && simpleLeaf(o.when) !== null && ['bool', 'number', 'money', 'days'].includes(this.metricType()); },
            usesThreshold() {
                return this.thresholdDefault != null || this.thresholdCases.length
                    || JSON.stringify(this.outcomes).includes('"ref":"threshold"');
            },
            fmt: formatNumber,
            parse: parseNumber,
            mode(o) { return valueMode(o.when); },
            setMode(o, mode) {
                o.when.value = {number: 0, param: {param: catalog.params[0] || ''}, threshold: {ref: 'threshold'}}[mode];
                if (mode === 'threshold' && this.thresholdDefault == null) this.thresholdDefault = 0;
                this.dirty = true;
            },
            params_() { return catalog.params.map(p => [p, `${p} (${formatNumber(catalog.param_values[p])})`]); },
            mountMetric(elm) {
                elm.innerHTML = '';
                elm.append(metricSelect(this.metric, value => {
                    this.metric = value; this.params = {}; this.dirty = true;
                    const type = typeOf(value);
                    // Простые исходы подстраиваются под тип новой метрики
                    for (const o of this.outcomes) {
                        const leaf = simpleLeaf(o.when);
                        if (!leaf) continue;
                        if (type === 'bool') { leaf.op = 'eq'; leaf.value = true; }
                        else if (typeof leaf.value === 'boolean') { leaf.op = 'gt'; leaf.value = 0; }
                    }
                    this.mountParams(document.getElementById('metric-params'));
                }, {withResults: false}));
            },
            mountParams(elm) {
                elm.innerHTML = '';
                elm.append(paramsEditor(this.metric, this.params, () => { this.dirty = true; }));
            },
            mount(elm, item, key, allowSelf = true) {
                if (!item[key]) item[key] = {};
                mountCondition(elm, item[key], () => { this.dirty = true; },
                    {allowSelf, withResults: false, selfType: () => this.metricType(), selfLabel: this.metricName()});
            },
            makeComplex(o) { o._complex = true; this.dirty = true; },
            add(list, item) { this[list].push({...item, _id: ++ids}); this.dirty = true; },
            addOutcome() {
                const type = this.metricType();
                this.add('outcomes', {result: 'reject', when: type === 'bool' ? {op: 'eq', value: true} : {op: 'gt', value: 0}});
            },
            remove(list, index) { this[list].splice(index, 1); this.dirty = true; },
            move(list, index, delta) {
                const items = this[list];
                const to = index + delta;
                if (to < 0 || to >= items.length) return;
                [items[index], items[to]] = [items[to], items[index]];
                this.dirty = true;
            },
            thresholdText(value) {
                if (value && typeof value === 'object') return value.param ? `${value.param} × ${value.mul || 1}` : '';
                return formatNumber(value);
            },
            parseThreshold(text) {
                text = String(text).trim();
                if (text === '') return null;
                const m = text.match(/^([A-Z_]+)\s*(?:[x×*]\s*([\d.]+))?$/);
                if (m) return m[2] ? {param: m[1], mul: Number(m[2])} : {param: m[1]};
                return parseNumber(text);
            },
            serialize(form) {
                form.metric.value = this.metric;
                form.metric_params.value = JSON.stringify(clean(this.params));
                form.threshold_default.value = JSON.stringify(this.thresholdDefault ?? null);
                form.threshold_cases.value = JSON.stringify(clean(this.thresholdCases));
                form.outcomes.value = JSON.stringify(clean(this.outcomes));
                form.guards.value = JSON.stringify(clean(this.guards));
            },
        };
    };

    /* Alpine: одно условие (исключения, итоговое решение) */
    window.conditionField = function (initial) {
        return {
            condition: initial || {},
            mount(elm) { mountCondition(elm, this.condition, () => {}, {withResults: true}); },
            serialize(form) { form.condition.value = JSON.stringify(clean(this.condition)); },
        };
    };
})();
