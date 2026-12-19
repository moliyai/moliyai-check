/*
 * SegmentedControl: переключатель с подложкой под выбранным пунктом (стили .seg в css/ui.css).
 * Разметка: .seg > .seg-thumb + .seg-item[data-value].
 *
 *   const control = SegmentedControl(root, (value) => { ...; control.set(value); });
 *   SegmentedLinks(root, 'nav')                  — пункты ведут на другие страницы: язык, разделы, вкладки версии
 *   TabPanels(tablist, (value) => { ... })       — вкладки с панелями из aria-controls
 *
 * root[role="tablist"]: aria-selected, стрелки и Home / End сразу выбирают пункт. Иначе aria-pressed,
 * стрелки двигают фокус, выбор по Enter и пробелу. onChange вызывается на каждый выбор, повторы отсеивает
 * вызывающий: при View Transition set() срабатывает позже клика, и быстрый второй клик нельзя терять.
 */
(function () {
    const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

    window.SegmentedControl = function (root, onChange) {
        const thumb = root.querySelector('.seg-thumb');
        const items = Array.from(root.querySelectorAll('.seg-item'));
        const tabs = root.getAttribute('role') === 'tablist';
        const state = tabs ? 'aria-selected' : 'aria-pressed';
        const active = items.find((i) => i.getAttribute(state) === 'true' || i.hasAttribute('aria-current'));
        let value = active ? active.dataset.value : null;

        // Подложка встаёт под выбранный пункт: едет (animate) или сразу на месте. Если она уже едет, меняется
        // только цель, движение продолжается из текущей точки
        function place(animate) {
            const item = items.find((i) => i.dataset.value === value);
            thumb.hidden = !item;
            if (!item) return;
            const transform = 'translateX(' + item.offsetLeft + 'px)';
            const width = item.offsetWidth + 'px';
            if (thumb.style.transform === transform && thumb.style.width === width) return;
            const still = !animate && !thumb.getAnimations().length;
            if (still) thumb.style.transition = 'none';
            thumb.style.transform = transform;
            thumb.style.width = width;
            if (still) {
                // Зафиксировать положение до возврата transition, иначе подложка выедет
                thumb.getBoundingClientRect();
                thumb.style.transition = '';
            }
        }

        function move(next, animate = true) {
            value = next;
            place(animate && !reducedMotion());
        }

        function set(next, animate) {
            items.forEach((item) => {
                const on = item.dataset.value === next;
                item.setAttribute(state, String(on));
                if (tabs) item.tabIndex = on ? 0 : -1;
            });
            move(next, animate);
        }

        root.addEventListener('click', (e) => {
            const item = e.target.closest('.seg-item');
            // Открытие в новой вкладке или окне остаётся браузеру
            if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
            if (item && onChange) onChange(item.dataset.value, item);
        });

        root.addEventListener('keydown', (e) => {
            const index = items.indexOf(document.activeElement);
            const target = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: items.length - 1 }[e.key];
            if (index < 0 || target === undefined) return;
            e.preventDefault();
            const next = items[(target + items.length) % items.length];
            next.focus();
            if (tabs && onChange) onChange(next.dataset.value, next);
        });

        // Догрузился шрифт, сменились подписи или ширина окна. Пункты тоже под наблюдением: в растянутом
        // переключателе они меняются, а его собственная ширина нет
        const observer = new ResizeObserver(() => place(false));
        [root, ...items].forEach((element) => observer.observe(element));
        place(false);
        // До этого класса фон выбранного пункта рисует CSS: скрипт страницы может сработать позже первой отрисовки
        root.classList.add('seg--ready');

        return {
            set,
            move,
            get value() { return value; },
        };
    };

    /*
     * Пункты ведут на новую страницу. Она растворяется (pagereveal в templates/ui/head_init.html), а подложка едет
     * уже на ней: от прежнего пункта к новому. Откуда ехать, передаёт метка seg-link, её читает head_init.html
     */
    window.SegmentedLinks = function (root, kind, onChange) {
        const control = SegmentedControl(root, (value) => {
            if (value === control.value) return;
            const link = { kind, from: control.value, scroll: root.scrollLeft, time: Date.now() };
            try { sessionStorage.setItem('seg-link', JSON.stringify(link)); } catch (e) {}
            if (onChange) onChange(value);
        });
        const current = control.value;
        if (!current) return;
        const link = window.segLink && window.segLink.kind === kind && !reducedMotion() ? window.segLink : null;

        // Прокручиваемый переключатель: выбранный пункт по центру
        const item = root.querySelector('[data-value="' + current + '"]');
        const left = item.offsetLeft - (root.clientWidth - item.offsetWidth) / 2;
        root.scrollLeft = link ? link.scroll : left;
        if (!link) return;
        root.scrollTo({ left, behavior: 'smooth' });

        const thumb = root.querySelector('.seg-thumb');
        if (root.querySelector('[data-value="' + link.from + '"]')) {
            control.move(link.from, false);
            requestAnimationFrame(() => control.move(current));
        } else {
            // На прежней странице выбранного раздела не было (главная, кабинет): ехать неоткуда
            thumb.classList.add('seg-thumb--off');
            thumb.getBoundingClientRect();
            requestAnimationFrame(() => thumb.classList.remove('seg-thumb--off'));
        }
    };

    /*
     * Вкладки: панели лежат в .tab-panels внутри .tab-card. Смена идёт View Transition (runTransition в
     * templates/ui/head_init.html). Панели только скрываются, введённое в них остаётся. follow — блок соседней
     * карточки, который стоит по её центру: высота карточек меняется, и он едет на новое место вместе с ними.
     */
    window.TabPanels = function (tablist, onShow, follow) {
        const items = Array.from(tablist.querySelectorAll('.seg-item'));
        const order = items.map((item) => item.dataset.value);
        const panel = (value) => document.getElementById(items[order.indexOf(value)].getAttribute('aria-controls'));
        const control = SegmentedControl(tablist, show);
        // Вкладка, к которой идёт переход: при View Transition DOM меняется позже клика
        let shown = control.value;
        let fadeTimer = 0;

        // Содержимое follow стоит по центру блока: верх на месте, при смене высоты сдвигается середина
        const middle = () => follow.offsetTop + follow.offsetHeight / 2;

        function update(value) {
            const before = follow && middle();
            order.forEach((v) => { panel(v).hidden = v !== value; });
            onShow(value);
            if (!follow || reducedMotion()) return;
            // Время и кривая как у высоты карточек в theme.css
            follow.animate([{ transform: 'translateY(' + (before - middle()) + 'px)' }, { transform: 'none' }],
                { duration: 320, easing: 'cubic-bezier(.4, 0, .2, 1)' });
        }

        function show(value) {
            if (value === shown) return;
            const forward = order.indexOf(value) > order.indexOf(shown);
            const from = shown;
            shown = value;
            if (!reducedMotion() && !document.startViewTransition) {
                fade(from, value, forward);
                return;
            }
            document.documentElement.dataset.dir = forward ? 'forward' : 'back';
            runTransition('tab', () => {
                control.set(value);
                update(value);
            });
        }

        // Без View Transitions: панели в одной ячейке грида, старая уходит, новая приходит
        function fade(from, to, forward) {
            const leaving = panel(from);
            const coming = panel(to);
            control.set(to);
            update(to);
            leaving.hidden = false;
            leaving.style.setProperty('--tab-shift', (forward ? -12 : 12) + 'px');
            coming.style.setProperty('--tab-shift', (forward ? 12 : -12) + 'px');
            coming.classList.add('tab-off');
            coming.getBoundingClientRect();
            coming.classList.remove('tab-off');
            leaving.classList.add('tab-off');
            clearTimeout(fadeTimer);
            fadeTimer = setTimeout(() => {
                order.filter((v) => v !== shown).forEach((v) => {
                    panel(v).hidden = true;
                    panel(v).classList.remove('tab-off');
                });
            }, 220);
        }
    };
})();
