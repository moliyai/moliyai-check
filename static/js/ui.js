/*
 * Общее поведение страниц: тема, показ пароля, раскрытие строк, копирование, проверка полей.
 * Всё включается разметкой (data-атрибуты), отдельный код странице не нужен.
 */
(function () {
    const root = document.documentElement;

    function setLabel(button, text) {
        button.setAttribute('aria-label', text);
        button.title = text;
    }

    /* ---------- Тема: кнопка #theme-toggle, начальную ставит templates/ui/head_init.html ---------- */

    const systemDark = matchMedia('(prefers-color-scheme: dark)');
    const toggle = document.getElementById('theme-toggle');
    let fallbackTimer = 0;

    // Подпись говорит, на какую тему кнопка переключит
    function labelTheme() {
        setLabel(toggle, root.dataset.theme === 'dark' ? toggle.dataset.toLight : toggle.dataset.toDark);
    }

    function setTheme(next) {
        const apply = () => {
            root.dataset.theme = next;
            labelTheme();
        };
        if (document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) {
            runTransition('theme', apply);
            return;
        }
        root.classList.add('theme-transition');
        apply();
        clearTimeout(fallbackTimer);
        fallbackTimer = setTimeout(() => root.classList.remove('theme-transition'), 450);
    }

    // Тема, к которой идёт переход: при View Transition data-theme меняется позже клика
    let wanted = root.dataset.theme;
    labelTheme();
    toggle.addEventListener('click', () => {
        wanted = wanted === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem('theme', wanted); } catch (e) {}
        setTheme(wanted);
    });

    // Пока тему не выбирали вручную, она следует за системой
    systemDark.addEventListener('change', (e) => {
        let stored = null;
        try { stored = localStorage.getItem('theme'); } catch (err) {}
        if (stored) return;
        wanted = e.matches ? 'dark' : 'light';
        setTheme(wanted);
    });

    // Печать всегда светлая
    addEventListener('beforeprint', () => { root.dataset.theme = 'light'; });
    addEventListener('afterprint', () => { root.dataset.theme = wanted; });

    /* ---------- Клики: пароль, раскрытие, копирование ---------- */

    async function copyText(text) {
        try {
            await navigator.clipboard.writeText(text);
        } catch (e) {
            // Буфер обмена доступен только по HTTPS и на localhost
            const area = document.createElement('textarea');
            area.value = text;
            document.body.append(area);
            area.select();
            document.execCommand('copy');
            area.remove();
        }
    }

    document.addEventListener('click', async (e) => {
        const button = e.target.closest('button');
        if (!button) return;

        if (button.dataset.password) {
            const input = document.getElementById(button.dataset.password);
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            button.setAttribute('aria-pressed', String(show));
            setLabel(button, show ? button.dataset.hide : button.dataset.show);
        } else if (button.dataset.reveal !== undefined) {
            const open = button.getAttribute('aria-expanded') !== 'true';
            button.setAttribute('aria-expanded', String(open));
            button.title = open ? button.dataset.close : button.dataset.open;
            button.querySelector('[data-reveal-text]').textContent = button.title;
            document.getElementById(button.getAttribute('aria-controls')).classList.toggle('reveal--open', open);
        } else if (button.dataset.copy) {
            const label = button.getAttribute('aria-label');
            if (button.classList.contains('copy--done')) return;
            await copyText(button.dataset.copy);
            button.classList.add('copy--done');
            setLabel(button, button.dataset.done);
            setTimeout(() => {
                button.classList.remove('copy--done');
                setLabel(button, label);
            }, 1500);
        }
    });

    /* ---------- Формы ---------- */

    /* form[data-validate]: ошибки под полями вместо подсказок браузера, по одной. Текст ошибки — data-error поля */

    function clearError(field) {
        const error = field.querySelector('.field-error');
        if (error) error.remove();
        field.querySelectorAll('[aria-invalid]').forEach((input) => {
            input.removeAttribute('aria-invalid');
            const rest = (input.getAttribute('aria-describedby') || '').split(' ').filter((id) => id !== 'field-error');
            if (rest.join('')) input.setAttribute('aria-describedby', rest.join(' '));
            else input.removeAttribute('aria-describedby');
        });
    }

    function showError(input) {
        const field = input.closest('.field');
        const error = document.createElement('p');
        error.className = 'field-error';
        error.id = 'field-error';
        error.setAttribute('role', 'alert');
        const { valueMissing, customError } = input.validity;
        if (valueMissing) error.textContent = input.dataset.errorMissing || document.body.dataset.required;
        else if (customError) error.textContent = input.validationMessage;
        else error.textContent = input.dataset.error || input.validationMessage;
        field.append(error);
        input.setAttribute('aria-invalid', 'true');
        input.setAttribute('aria-describedby', ((input.getAttribute('aria-describedby') || '') + ' field-error').trim());
        // Скрытому полю файла фокус не поставить: фокус на кнопку, которая его открывает
        (field.querySelector('[data-focus]') || input).focus();
        field.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }

    document.querySelectorAll('form[data-validate]').forEach((form) => { form.noValidate = true; });

    // capture: раньше обработчиков самой формы
    document.addEventListener('submit', (e) => {
        if (!e.target.matches('form[data-validate]')) return;
        document.querySelectorAll('.field:has(.field-error)').forEach(clearError);
        const bad = Array.from(e.target.elements).find((input) => input.willValidate && !input.checkValidity());
        if (!bad) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        showError(bad);
    }, true);

    document.addEventListener('input', (e) => {
        const field = e.target.closest('.field');
        if (field) clearError(field);
    });

    // form[data-busy]: кнопка отправки показывает спиннер, второй отправки нет
    document.addEventListener('submit', (e) => {
        if (!e.target.matches('form[data-busy]') || e.defaultPrevented) return;
        const button = e.target.querySelector('[type="submit"]');
        button.setAttribute('aria-busy', 'true');
        button.disabled = true;
    });
    // «Назад» браузера возвращает страницу вместе с блокировкой
    addEventListener('pageshow', (e) => {
        if (!e.persisted) return;
        document.querySelectorAll('form[data-busy] [aria-busy="true"]').forEach((button) => {
            button.removeAttribute('aria-busy');
            button.disabled = false;
        });
    });

    // form[data-dirty]: «Сохранить» активна, только когда что-то изменилось
    document.querySelectorAll('form[data-dirty]').forEach((form) => {
        const button = form.querySelector('[type="submit"]');
        const state = () => new URLSearchParams(new FormData(form)).toString();
        const initial = state();
        const update = () => { button.disabled = state() === initial; };
        form.addEventListener('input', update);
        form.addEventListener('change', update);
        update();
    });

    // [data-role-field]: филиал обязателен модератору, остальным ролям при создании не нужен
    document.querySelectorAll('[data-role-field]').forEach((field) => {
        const branch = field.querySelector('select');
        const role = branch.form.elements.role;
        const update = () => {
            const needed = role.value === 'moderator';
            if (field.dataset.roleField === 'hide') {
                field.hidden = !needed;
                branch.disabled = !needed;
            }
            branch.required = needed;
        };
        role.addEventListener('change', update);
        update();
    });

    // select[data-autosubmit]: фильтр применяется сразу
    document.addEventListener('change', (e) => {
        if (e.target.matches('[data-autosubmit]')) e.target.form.requestSubmit();
    });
})();
