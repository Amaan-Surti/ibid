import { MoonStar, Sun, SunMoon } from 'lucide-react';

const OPTIONS = [
  { key: 'light', label: 'Light', Icon: Sun },
  { key: 'system', label: 'Match system', Icon: SunMoon },
  { key: 'dark', label: 'Dark', Icon: MoonStar },
];

/** A three-stop slider in the spine: light, follow the system, dark. */
export default function ThemeSwitch({ value, onChange }) {
  const i = Math.max(0, OPTIONS.findIndex((o) => o.key === value));
  const onKey = (e) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); onChange(OPTIONS[(i + 1) % 3].key); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); onChange(OPTIONS[(i + 2) % 3].key); }
  };
  return (
    <div className="theme-switch" role="radiogroup" aria-label="Colour theme" style={{ '--i': i }} onKeyDown={onKey}>
      <span className="theme-thumb" aria-hidden="true" />
      {OPTIONS.map(({ key, label, Icon }) => (
        <button key={key} role="radio" aria-checked={value === key} aria-label={label} title={label}
                tabIndex={value === key ? 0 : -1} onClick={() => onChange(key)}>
          <Icon size={15} strokeWidth={2} aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
