// Mobile drawers share one backdrop, close on navigation, and retain keyboard focus.
document.addEventListener('DOMContentLoaded', () => {
    const shell = document.querySelector('.app-shell');
    if (!shell) return;
    const sidebar = shell.querySelector('aside');
    const drawer = document.getElementById('ai-drawer');
    const header = shell.querySelector('header');
    const mobile = window.matchMedia('(max-width: 1023px)');
    sidebar.id = 'workspace-navigation';

    const menu = document.createElement('button');
    menu.type = 'button';
    menu.className = 'mobile-menu-button';
    menu.textContent = '☰';
    menu.setAttribute('aria-label', 'Mở menu điều hướng');
    menu.setAttribute('aria-controls', sidebar.id);
    menu.setAttribute('aria-expanded', 'false');
    header.prepend(menu);
    header.querySelector('button[onclick="toggleAI()"]')?.setAttribute('aria-label', 'Mở trợ lý AI');

    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'mobile-menu-close';
    close.textContent = 'Đóng ×';
    close.setAttribute('aria-label', 'Đóng menu điều hướng');
    sidebar.prepend(close);

    const backdrop = document.createElement('div');
    backdrop.className = 'mobile-backdrop';
    backdrop.hidden = true;
    backdrop.setAttribute('aria-hidden', 'true');
    shell.append(backdrop);
    let activePanel = null;
    let previousFocus = null;
    let backgroundElements = [];

    function sync() {
        const next = !mobile.matches ? null : shell.classList.contains('menu-open')
            ? sidebar : drawer && !drawer.classList.contains('hidden') ? drawer : null;
        menu.setAttribute('aria-expanded', String(next === sidebar));
        backdrop.hidden = !next;
        if (next === activePanel) return;
        backgroundElements.forEach(element => { element.inert = false; });
        backgroundElements = [];
        if (activePanel) {
            activePanel.removeAttribute('role');
            activePanel.removeAttribute('aria-modal');
            activePanel.removeAttribute('aria-label');
        }
        const wasOpen = Boolean(activePanel);
        activePanel = next;
        if (next) {
            if (!wasOpen) previousFocus = document.activeElement;
            next.setAttribute('role', 'dialog');
            next.setAttribute('aria-modal', 'true');
            next.setAttribute('aria-label', next === sidebar ? 'Điều hướng' : 'Trợ lý AI');
            backgroundElements = [...shell.children].filter(element =>
                element !== next && element !== backdrop && ['ASIDE', 'DIV'].includes(element.tagName));
            backgroundElements.forEach(element => { element.inert = true; });
            next.querySelector('button, input, a')?.focus();
        } else if (previousFocus?.isConnected) {
            previousFocus.focus();
            previousFocus = null;
        }
    }
    function dismiss() {
        shell.classList.remove('menu-open');
        if (mobile.matches) drawer?.classList.add('hidden');
        sync();
    }
    menu.addEventListener('click', () => {
        drawer?.classList.add('hidden');
        shell.classList.toggle('menu-open');
        sync();
    });
    close.addEventListener('click', dismiss);
    backdrop.addEventListener('click', dismiss);
    sidebar.querySelector('nav')?.addEventListener('click', event => {
        if (!event.target.closest('a, button')) return;
        shell.classList.remove('menu-open');
        sync();
    });
    drawer?.querySelector('button[onclick="toggleAI()"]')?.setAttribute('aria-label', 'Đóng trợ lý AI');
    if (drawer) new MutationObserver(sync).observe(drawer, { attributes: true, attributeFilter: ['class'] });
    mobile.addEventListener('change', () => {
        shell.classList.remove('menu-open');
        sync();
    });
    document.addEventListener('keydown', event => {
        if (!activePanel) return;
        if (event.key === 'Escape') { event.preventDefault(); dismiss(); }
        if (event.key !== 'Tab') return;
        const controls = [...activePanel.querySelectorAll('a[href], button, input, select, textarea, [tabindex="0"]')]
            .filter(element => !element.disabled && element.getClientRects().length && !element.closest('[hidden]'));
        const first = controls[0];
        const last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    });
    sync();
});
