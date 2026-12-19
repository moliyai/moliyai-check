/**
 * Tailwind CSS v3: только раскладка и размеры. Компоненты — static/css/ui.css, токены — static/css/theme.css.
 * Палитры Tailwind здесь нет: классы вроде bg-white или text-zinc-500 не собираются, есть только токены темы.
 * Отступы ограничены шкалой 4 / 8 / 12 / 16 / 20 / 24 / 32 / 40.
 */
const tokens = [
  'bg', 'surface', 'surface-2', 'row', 'border', 'border-strong', 'faint', 'text', 'text-2', 'muted', 'muted-2',
  'primary', 'on-primary', 'ok', 'ok-bg', 'ok-bd', 'err', 'err-bg', 'err-bd', 'info', 'info-bg', 'info-bd',
  'pur', 'pur-bg', 'pur-bd', 'warn', 'warn-bg', 'warn-bd',
];

module.exports = {
  content: ['./templates/**/*.html', './static/js/rule-editor.js', './apps/**/*.py'],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      ...Object.fromEntries(tokens.map((name) => [name, `var(--${name})`])),
    },
    borderColor: ({ theme }) => ({ ...theme('colors'), DEFAULT: 'var(--border)' }),
    spacing: {
      0: '0', px: '1px', 1: '4px', 2: '8px', 3: '12px', 4: '16px', 5: '20px', 6: '24px', 8: '32px', 10: '40px',
    },
    fontSize: {
      12: ['12px', '1.5'], 13: ['13px', '1.5'], 14: ['14px', '1.5'], 15: ['15px', '1.5'], 16: ['16px', '1.5'],
      20: ['20px', '1.3'], 32: ['32px', '1.2'],
    },
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
};
