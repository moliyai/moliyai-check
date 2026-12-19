/*
 * Списки со страницами и фильтрами: история проверок, журнал, симуляция ([data-paged] с id).
 * Новая страница списка приходит без перезагрузки документа: тот всегда открывается с шапки. Ссылки и формы ведут
 * на обычный адрес, отсюда берутся только части [data-part]. Без JS и при сбое браузер откроет адрес сам.
 */
(() => {
    const section = document.querySelector('[data-paged]');
    if (!section) return;
    const heading = section.querySelector('h2');
    const rows = section.querySelector('[data-part="rows"]');
    let request = null;

    function scrollToStart() {
        const top = section.getBoundingClientRect().top;
        // Начало блока и так видно
        if (top >= 0 && top < innerHeight * .5) return;
        const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
        section.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' });
    }

    async function show(href, { push, paging }) {
        // Новый переход отменяет незавершённый
        if (request) request.abort();
        request = new AbortController();
        const { signal } = request;
        // Прокруткой управляет scrollToStart, иначе «Назад» браузера сначала прыгнет на старое место
        history.scrollRestoration = 'manual';
        rows.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch(href, { signal });
            const page = new DOMParser().parseFromString(await response.text(), 'text/html');
            const fresh = page.getElementById(section.id);
            // Страница входа или ошибка сервера
            if (!fresh) throw new Error('No list in the response');
            if (push) history.pushState(null, '', href.split('#')[0]);
            section.querySelectorAll('[data-part]').forEach((part) => {
                part.replaceChildren(...fresh.querySelector(`[data-part="${part.dataset.part}"]`).childNodes);
            });
            section.querySelector('.pager').hidden = fresh.querySelector('.pager').hidden;
            rows.removeAttribute('aria-busy');
            if (paging) {
                heading.focus({ preventScroll: true });
                scrollToStart();
            }
        } catch (e) {
            if (signal.aborted) return;
            if (push) location.assign(href);
            else location.reload();
        }
    }

    section.addEventListener('click', (e) => {
        const link = e.target.closest('[data-part="nav"] a, a[data-list-link]');
        // Открытие в новой вкладке или окне остаётся браузеру
        if (!link || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        if (link.dataset.listLink !== undefined) {
            section.querySelectorAll('form[data-filters] select, form[data-filters] .input').forEach((input) => { input.value = ''; });
        }
        show(link.href, { push: true, paging: true });
    });

    section.addEventListener('submit', (e) => {
        if (!e.target.matches('form[data-filters]')) return;
        e.preventDefault();
        const url = new URL(location.href);
        url.searchParams.delete('page');
        new FormData(e.target).forEach((value, name) => {
            if (value) url.searchParams.set(name, value);
            else url.searchParams.delete(name);
        });
        show(url.href, { push: true, paging: false });
    });

    // «Назад» и «Вперёд» браузера: адрес уже сменился, списку нужно его догнать
    addEventListener('popstate', () => show(location.href, { push: false, paging: true }));
    // Обновление страницы и возврат с другой страницы: прокрутку снова восстанавливает браузер
    addEventListener('pagehide', () => { history.scrollRestoration = 'auto'; });
})();
