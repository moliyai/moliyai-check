/*
 * Главная: форма проверки, карточка PDF, ход проверки и экспорт результата (templates/portal/main.html).
 * Проверку выполняет воркер. Форма отправляется fetch, дальше страница опрашивает статус проверки
 * (portal:check_status) и открывает результат, когда он готов.
 */
(function () {
    const form = document.getElementById('verify-form');
    const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

    /* ---------- Маски полей ---------- */

    const digits = (value, max) => value.replace(/\D/g, '').slice(0, max);

    const MASKS = {
        pinfl: (v) => digits(v, 14),
        series: (v) => v.replace(/[^a-zA-Z]/g, '').toUpperCase().slice(0, 2),
        number: (v) => digits(v, 7),
        mrz: (v) => v.toUpperCase().replace(/[^A-Z0-9<\n]/g, '').replace(/^\n+/, '').replace(/\n{2,}/g, '\n'),
        // +998 90 123 45 67, код страны можно не набирать
        phone(v) {
            let d = v.replace(/\D/g, '');
            if (!d || (!v.startsWith('+') && '998'.startsWith(d))) return d;
            if (!'998'.startsWith(d.slice(0, 3))) d = '998' + d;
            d = d.slice(0, 12);
            return '+' + [d.slice(0, 3), d.slice(3, 5), d.slice(5, 8), d.slice(8, 10), d.slice(10)].filter(Boolean).join(' ');
        },
        // 10 000 000 или 10 000 000.50
        amount(v) {
            const [whole, ...rest] = v.replace(/,/g, '.').replace(/[^0-9.]/g, '').split('.');
            const grouped = whole.slice(0, 12).replace(/\B(?=(\d{3})+$)/g, ' ');
            return rest.length ? grouped + '.' + rest.join('').slice(0, 2) : grouped;
        },
    };

    function applyMask(input) {
        const masked = MASKS[input.dataset.mask](input.value);
        if (masked !== input.value) {
            // Курсор остаётся после той же по счёту значащей цифры или буквы
            const count = (text) => text.replace(/[ +]/g, '').length;
            const added = count(masked) - count(input.value);
            const before = count(input.value.slice(0, input.selectionStart)) + Math.max(0, added);
            input.value = masked;
            let caret = 0;
            while (caret < masked.length && count(masked.slice(0, caret)) < before) caret += 1;
            if (document.activeElement === input) input.setSelectionRange(caret, caret);
        }
        if (input.dataset.mask === 'mrz') {
            const valid = /^(([A-Z0-9<]{30}\n){2}[A-Z0-9<]{30}|[A-Z0-9<]{44}\n[A-Z0-9<]{44})\n?$/.test(input.value);
            input.setCustomValidity(valid || !input.value ? '' : input.dataset.error);
        }
    }

    /* ---------- Карточка PDF ---------- */

    function setupFile() {
        const input = document.getElementById('pdf_file');
        const zone = document.getElementById('dropzone');
        const card = document.getElementById('file-card');
        const status = card.querySelector('.file__status');
        const [kb, mb] = input.dataset.units.split(',');

        const size = (bytes) => (bytes < 1024 * 1024
            ? Math.max(1, Math.round(bytes / 1024)) + ' ' + kb
            : (bytes / 1024 / 1024).toFixed(1) + ' ' + mb);

        function problem(file) {
            if (file.type !== 'application/pdf' && !/\.pdf$/i.test(file.name)) return input.dataset.errorType;
            return file.size > Number(input.dataset.maxSize) ? input.dataset.errorSize : '';
        }

        function show() {
            const file = input.files[0];
            const error = file ? problem(file) : '';
            input.setCustomValidity(error);
            zone.hidden = !!file;
            card.hidden = !file;
            if (!file) return;
            card.classList.toggle('file--error', !!error);
            card.querySelector('.file__name').textContent = file.name;
            card.querySelector('.file__name').title = file.name;
            card.querySelector('.file__check').hidden = !!error;
            status.textContent = error || status.dataset.ok;
            card.querySelector('.file__size').textContent = '· ' + size(file.size);
        }

        const pick = () => input.click();
        zone.addEventListener('click', pick);
        card.querySelector('[data-file-replace]').addEventListener('click', pick);
        card.querySelector('[data-file-remove]').addEventListener('click', () => {
            input.value = '';
            show();
            zone.focus();
        });
        input.addEventListener('change', show);

        // Файл можно бросить и в пустую зону, и на карточку: заменит прежний
        [zone, card].forEach((area) => {
            area.addEventListener('dragover', (e) => {
                e.preventDefault();
                zone.classList.add('dropzone--over');
            });
            area.addEventListener('dragleave', () => zone.classList.remove('dropzone--over'));
            area.addEventListener('drop', (e) => {
                e.preventDefault();
                zone.classList.remove('dropzone--over');
                if (!e.dataTransfer.files.length) return;
                input.files = e.dataTransfer.files;
                input.dispatchEvent(new Event('input', { bubbles: true }));
                show();
            });
        });
        // Браузер мог вернуть выбранный файл после «Назад»
        show();
    }

    /* ---------- Ход проверки ---------- */

    // Статус проверки → номер шага. Верхняя граница процента на шаге и скорость, с которой полоса к ней подходит:
    // сколько займёт ответ МИБ и КАТМ, неизвестно, поэтому до ответа больше 90% не показываем
    const STEP = { queued: 0, katm: 1, mib: 1, evaluating: 2 };
    const STEP_MAX = [15, 80, 90, 100];
    const STEP_TAU = [400, 4000, 500, 100];

    function createProgress(panel) {
        const bar = panel.querySelector('.progress__bar');
        const fill = panel.querySelector('.progress__fill');
        const percent = panel.querySelector('.progress__pct');
        let steps = [];
        let step = -1;
        let value = 0;
        let shown = -1;
        let last = 0;
        let raf = 0;

        function render() {
            const whole = Math.floor(value);
            if (whole === shown) return;
            shown = whole;
            percent.textContent = whole + '%';
            bar.setAttribute('aria-valuenow', whole);
            fill.style.transform = 'scaleX(' + whole / 100 + ')';
        }

        function frame(now) {
            value += (STEP_MAX[step] - value) * (1 - Math.exp(-Math.max(0, now - last) / STEP_TAU[step]));
            last = now;
            render();
            raf = requestAnimationFrame(frame);
        }

        function advanceTo(next) {
            if (next <= step) return;
            step = next;
            steps.forEach((item, i) => { item.dataset.state = i < step ? 'done' : i === step ? 'active' : 'pending'; });
        }

        return {
            start(mode) {
                cancelAnimationFrame(raf);
                panel.querySelectorAll('[data-steps]').forEach((list) => {
                    list.hidden = list.dataset.steps !== mode;
                    if (!list.hidden) steps = Array.from(list.children);
                });
                step = -1;
                value = 0;
                shown = -1;
                panel.hidden = false;
                advanceTo(0);
                last = performance.now();
                raf = requestAnimationFrame(frame);
            },
            status(name) {
                if (name in STEP) advanceTo(STEP[name]);
            },
            async finish() {
                cancelAnimationFrame(raf);
                advanceTo(3);
                value = 100;
                render();
                await sleep(400);
                steps[3].dataset.state = 'done';
                await sleep(300);
            },
            fail() {
                cancelAnimationFrame(raf);
                steps[step].dataset.state = 'error';
            },
            reset() {
                cancelAnimationFrame(raf);
                panel.hidden = true;
            },
        };
    }

    /* ---------- Запуск проверки ---------- */

    let progress = null;
    let controller = null;

    function setBusy(busy) {
        const submit = document.getElementById('verify-submit-btn');
        submit.disabled = busy;
        submit.setAttribute('aria-busy', String(busy));
        document.getElementById('verify-clear').hidden = busy;
        document.getElementById('verify-cancel').hidden = !busy;
    }

    function showAlert(text) {
        const alert = document.getElementById('form-alert');
        alert.hidden = !text;
        alert.querySelector('.note__body').textContent = text || '';
        if (text) alert.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }

    function open(url) {
        const target = new URL(url, location.href);
        if (target.pathname + target.search === location.pathname + location.search) {
            location.reload();
            return;
        }
        // На узком экране результат ниже формы
        target.hash = matchMedia('(max-width: 1067px)').matches ? 'results-container' : '';
        location.assign(target);
    }

    /* Опрашивать статус, пока проверка в работе, потом открыть результат */
    async function watch(statusUrl, resultUrl, signal) {
        for (;;) {
            let answer = null;
            try {
                const response = await fetch(statusUrl, { cache: 'no-store', signal });
                if (response.ok) answer = await response.json();
            } catch (e) {
                if (signal.aborted) return;
                // Связь пропала: следующая попытка
            }
            if (answer && progress) progress.status(answer.status);
            if (answer && !answer.active) {
                if (progress && answer.status === 'done') {
                    await progress.finish();
                } else if (progress) {
                    progress.fail();
                    await sleep(600);
                }
                if (!signal.aborted) open(resultUrl);
                return;
            }
            await sleep(1000);
            if (signal.aborted) return;
        }
    }

    function begin(mode) {
        controller = new AbortController();
        showAlert('');
        setBusy(true);
        progress.start(mode);
        return controller.signal;
    }

    async function submitCheck() {
        const body = new FormData(form);
        const signal = begin(body.get('mode'));
        let error = form.dataset.errorNetwork;
        try {
            const response = await fetch(location.pathname, { method: 'POST', body, signal });
            const page = new DOMParser().parseFromString(await response.text(), 'text/html');
            if (response.redirected) {
                const poll = page.querySelector('[data-poll-status]');
                // Без data-poll-status проверка уже готова или сессия закончилась: там страница входа
                if (poll) await watch(poll.dataset.pollStatus, response.url, signal);
                else open(response.url);
                return;
            }
            const text = page.querySelector('#form-alert .note__body');
            if (text && text.textContent.trim()) error = text.textContent.trim();
        } catch (e) {
            if (signal.aborted) return;
        }
        progress.reset();
        setBusy(false);
        showAlert(error);
    }

    // Роль, которой проверки недоступны, видит форму без кнопки запуска
    const submitButton = document.getElementById('verify-submit-btn');
    if (form) {
        setupFile();
        form.querySelectorAll('[data-mask]').forEach((input) => {
            applyMask(input);
            input.addEventListener('input', () => applyMask(input));
        });
        // На сервер телефон и сумма уходят без пробелов
        form.addEventListener('formdata', (e) => {
            ['phone_number', 'credit_amount'].forEach((name) => {
                if (e.formData.has(name)) e.formData.set(name, e.formData.get(name).replace(/ /g, ''));
            });
        });
        TabPanels(document.getElementById('mode-tabs'), (mode) => {
            document.getElementById('mode-input').value = mode;
            // Поля скрытых вкладок не проверяются и не уходят на сервер
            form.querySelectorAll('[data-mode-section]').forEach((section) => {
                section.disabled = section.dataset.modeSection !== mode;
            });
        }, document.querySelector('.verify__results .empty'));
        const organization = document.getElementById('organization-select');
        if (organization) {
            organization.addEventListener('change', () => {
                location.search = new URLSearchParams({ lang: form.elements.lang.value, org: organization.value });
            });
        }
    }
    if (submitButton) {
        progress = createProgress(document.getElementById('verify-progress'));
        const stop = () => {
            if (controller) controller.abort();
            progress.reset();
            setBusy(false);
        };
        form.addEventListener('submit', (e) => {
            e.preventDefault();
            // Повторная отправка даёт ещё один платный запрос в КАТМ
            if (submitButton.getAttribute('aria-busy') !== 'true') submitCheck();
        });
        document.getElementById('verify-cancel').addEventListener('click', stop);
        // «Назад» браузера возвращает страницу вместе с блокировкой
        addEventListener('pageshow', (e) => { if (e.persisted) stop(); });
    }

    // Страница открыта, пока проверка ещё в работе
    const poll = document.querySelector('[data-poll-status]');
    if (poll) {
        const signal = progress ? begin(poll.dataset.pollMode) : new AbortController().signal;
        if (progress) progress.status(poll.dataset.pollCurrent);
        watch(poll.dataset.pollStatus, location.href, signal);
    }

    /* ---------- Экспорт результата в PDF ---------- */

    // Клон страницы для PDF: всегда светлая тема
    function prepareClone(doc) {
        const style = doc.createElement('style');
        // Без переходов, иначе смена темы даёт промежуточные цвета. Обрезка многоточием в html2canvas съедает низ букв
        style.textContent = '*, *::before, *::after { transition: none !important; animation: none !important; }'
            + '.badge__text { overflow: visible !important; }';
        doc.head.append(style);
        doc.documentElement.dataset.theme = 'light';
        // html2canvas вписал в SVG цвета текущей темы и рисует их отдельными картинками, где нет currentColor
        doc.querySelectorAll('.html2pdf__container svg').forEach((svg) => {
            [svg, ...svg.querySelectorAll('*')].forEach((el) => el.removeAttribute('style'));
            svg.setAttribute('stroke', doc.defaultView.getComputedStyle(svg.parentElement).color);
        });
    }

    const exportButton = document.getElementById('pdf-export-btn');
    if (exportButton) {
        exportButton.addEventListener('click', async () => {
            exportButton.disabled = true;
            exportButton.setAttribute('aria-busy', 'true');
            try {
                await html2pdf().set({
                    margin: [8, 8, 8, 8],
                    filename: exportButton.dataset.filename,
                    image: { type: 'jpeg', quality: .98 },
                    html2canvas: {
                        scale: 2, useCORS: true, logging: false, scrollX: 0, scrollY: 0,
                        windowWidth: document.documentElement.offsetWidth, onclone: prepareClone,
                    },
                    jsPDF: { unit: 'mm', format: 'a4', orientation: 'portrait' },
                    // Страница рвётся между факторами, а не внутри строки
                    pagebreak: { mode: ['css', 'legacy'], avoid: ['.factor', '.group-title'] },
                }).from(document.getElementById('results-container')).save();
            } finally {
                exportButton.disabled = false;
                exportButton.setAttribute('aria-busy', 'false');
            }
        });
    }
})();
