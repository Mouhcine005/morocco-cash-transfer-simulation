import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router-dom';

type PageId = 'overview' | 'pipeline' | 'targeting' | 'groups' | 'sensitivities' | 'provenance' | 'tools' | 'memory' | 'reports' | 'documentation' | 'settings';
type Health = { status: string; python_version: string; key_present: boolean; models: Record<string, string | null>; data_availability: Record<string, boolean> };

const pageIds: PageId[] = ['overview', 'pipeline', 'targeting', 'groups', 'sensitivities', 'provenance', 'tools', 'memory', 'reports', 'documentation', 'settings'];
const routeByPage: Record<PageId, string> = {
  overview: '/', pipeline: '/pipeline', targeting: '/targeting', groups: '/groups', sensitivities: '/sensitivities',
  provenance: '/provenance', tools: '/tools', memory: '/memory', reports: '/reports', documentation: '/documentation', settings: '/settings',
};
const symbols: Record<PageId, string> = {
  overview: '◫', pipeline: '⌁', targeting: '◎', groups: '▦', sensitivities: '⌁', provenance: '⌘',
  tools: '◇', memory: '≋', reports: '▤', documentation: '¶', settings: '⚙',
};

function useSavedValue(key: string, initial: string): [string, (value: string) => void] {
  const [value, setValue] = useState(() => localStorage.getItem(key) ?? initial);
  const save = (next: string) => {
    localStorage.setItem(key, next);
    setValue(next);
  };
  return [value, save];
}

function App() {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const [basis, setBasis] = useSavedValue('p49-basis', 'personne');
  const [theme, setTheme] = useSavedValue('p49-theme', 'light');
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [health, setHealth] = useState<Health | null>(null);
  const [apiOnline, setApiOnline] = useState(false);

  const refreshHealth = useCallback(async () => {
    try {
      const response = await fetch('/api/health');
      if (!response.ok) throw new Error('API unavailable');
      setHealth(await response.json() as Health);
      setApiOnline(true);
    } catch {
      setApiOnline(false);
      setHealth(null);
    }
  }, []);

  useEffect(() => { void refreshHealth(); }, [refreshHealth]);
  useEffect(() => {
    const handleShortcut = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setPaletteOpen(true);
      }
      if (event.key === 'Escape') setPaletteOpen(false);
    };
    window.addEventListener('keydown', handleShortcut);
    return () => window.removeEventListener('keydown', handleShortcut);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.lang = i18n.language;
  }, [theme, i18n.language]);

  const activePage = pageIds.find((id) => routeByPage[id] === location.pathname) ?? 'overview';
  const pages = useMemo(() => pageIds.map((id) => ({ id, label: t(id) })), [t, i18n.language]);
  const results = pages.filter((page) => page.label.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  const changeLanguage = () => {
    const next = i18n.language === 'fr' ? 'en' : 'fr';
    localStorage.setItem('p49-language', next);
    void i18n.changeLanguage(next);
  };
  const goTo = (id: PageId) => {
    navigate(routeByPage[id]);
    setPaletteOpen(false);
    setQuery('');
  };

  return (
    <div className="app-frame" data-testid="app-frame">
      <aside className="sidebar" aria-label={t('navigation')}>
        <Link className="brand" to="/" aria-label={`${t('brand')} · ${t('subtitle')}`}>
          <span className="brand-mark" aria-hidden="true"><span /><span /><span /></span>
          <span className="brand-copy"><strong>{t('brand')}</strong><small>{t('subtitle')}</small></span>
        </Link>
        <div className="nav-section-label">{t('navigation')}</div>
        <nav className="primary-nav">
          {pages.map((page) => (
            <Link key={page.id} to={routeByPage[page.id]} className={`nav-link ${activePage === page.id ? 'active' : ''}`} aria-current={activePage === page.id ? 'page' : undefined}>
              <span className="nav-symbol" aria-hidden="true">{symbols[page.id]}</span><span>{page.label}</span>
              {page.id !== 'overview' && <span className="nav-soon" aria-label={t('phase0Label')}>·</span>}
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button className="search-trigger" onClick={() => setPaletteOpen(true)} aria-keyshortcuts="Control+K Meta+K">
            <span aria-hidden="true">⌕</span><span>{t('searchHint')}</span><kbd>Ctrl K</kbd>
          </button>
          <div className="sidebar-footnote"><span className="status-dot" />{t('modeDemo')} <span>·</span> {t('phase0Label')}</div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <span className="mode-chip"><span className="mode-icon">◉</span>{t('modeDemo')}</span>
            <label className="basis-control"><span>{t('basis')}</span>
              <select aria-label={t('basis')} value={basis} onChange={(event) => setBasis(event.target.value)}>
                <option value="personne">{t('person')}</option><option value="ménage">{t('household')}</option>
              </select>
            </label>
            <span className="run-chip"><span className="run-dot" />{t('run')}: {t('noRun')}</span>
          </div>
          <div className="topbar-right">
            <span className={`api-status ${apiOnline ? 'online' : 'offline'}`}><span className="status-dot" />{apiOnline ? t('apiOnline') : t('apiOffline')}</span>
            <span className="session-status"><span className="idle-mark">Ⅱ</span>{t('session')}: {t('idle')}</span>
            <button className="icon-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={`${t('theme')}: ${theme === 'dark' ? t('themeDark') : t('themeLight')}`} title={t('theme')}>
              {theme === 'dark' ? '☼' : '◐'}
            </button>
            <button className="language-button" onClick={changeLanguage} aria-label={t('language')}>{i18n.language === 'fr' ? 'EN' : 'FR'}</button>
          </div>
        </header>

        <main className="content-area">
          <div className="epistemic-banner"><span className="banner-glyph" aria-hidden="true">i</span><span>{t('notice')}</span><button onClick={() => void refreshHealth()} aria-label={t('refresh')} title={t('refresh')} className="banner-refresh">↻</button></div>
          <Routes>
            <Route path="/" element={<Overview t={t} health={health} />} />
            {pageIds.filter((id) => id !== 'overview').map((id) => <Route key={id} path={routeByPage[id]} element={<FuturePage t={t} page={id} health={health} />} />)}
            <Route path="*" element={<Overview t={t} health={health} />} />
          </Routes>
        </main>
      </div>

      {paletteOpen && <div className="palette-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setPaletteOpen(false); }}>
        <section className="command-palette" role="dialog" aria-modal="true" aria-labelledby="palette-title">
          <h2 id="palette-title" className="sr-only">{t('commandPalette')}</h2>
          <div className="palette-input-wrap"><span aria-hidden="true">⌕</span><input autoFocus value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t('search')} aria-label={t('search')} onKeyDown={(event) => { if (event.key === 'Enter' && results[0]) goTo(results[0].id); }} /><kbd>ESC</kbd></div>
          <div className="palette-results" role="listbox" aria-label={t('navigation')}>
            {results.map((page) => <button role="option" aria-selected={activePage === page.id} key={page.id} onClick={() => goTo(page.id)}><span className="nav-symbol" aria-hidden="true">{symbols[page.id]}</span>{page.label}<span className="palette-arrow">↵</span></button>)}
            {results.length === 0 && <p className="empty-search">{t('searchHint')}</p>}
          </div>
          <div className="palette-footer"><span>{t('searchHint')}</span><button onClick={() => setPaletteOpen(false)}>{t('close')} <kbd>Esc</kbd></button></div>
        </section>
      </div>}
    </div>
  );
}

function Overview({ t, health }: { t: (key: string) => string; health: Health | null }) {
  const available = health ? Object.values(health.data_availability).filter(Boolean).length : 0;
  return <>
    <div className="page-heading"><div><div className="eyebrow">{t('intro')}</div><h1>{t('welcome')}</h1><p>{t('phase0Body')}</p></div><span className="phase-badge">{t('phase0Label')}</span></div>
    <div className="overview-grid">
      <section className="feature-card card-primary"><div className="card-kicker"><span className="kicker-line" />{t('phase0')}</div><h2>{t('architectureTitle')}</h2><p>{t('architectureBody')}</p><div className="architecture-mini" aria-label="Flux de données"><span>Exports</span><b>→</b><span className="mini-node">Données</span><b>→</b><span>Interface</span></div></section>
      <section className="feature-card card-status"><div className="card-kicker"><span className="kicker-dot" />{t('settings')}</div><div className="status-number">{health ? String(available).padStart(2, '0') : '—'}</div><div className="status-caption">{health ? t('available') : t('apiOffline')}</div><div className="card-divider" /><div className="key-indicator"><span className={`key-mark ${health?.key_present ? 'key-on' : ''}`} />{health?.key_present ? t('keyPresent') : t('keyAbsent')}</div>{health && <div className="python-version">Python {health.python_version}</div>}</section>
      <section className="feature-card card-epistemic"><div className="epistemic-mark">↗</div><div><div className="card-kicker">{t('conditionalTitle')}</div><p>{t('conditionalBody')}</p></div></section>
      <section className="phase-strip"><div><span className="phase-number">01</span><div><strong>{t('phase0Label')}</strong><small>{t('phase0Body')}</small></div></div><span className="phase-state"><i />{t('phaseReady')}</span></section>
    </div>
  </>;
}

function FuturePage({ t, page, health }: { t: (key: string) => string; page: PageId; health: Health | null }) {
  return <div className="future-page"><div className="future-icon" aria-hidden="true">{symbols[page]}</div><div className="eyebrow">{t('phase0Label')}</div><h1>{t(page)}</h1><h2>{t('futureTitle')}</h2><p>{t('futureBody')}</p>{page === 'settings' && health && <div className="future-health">Python {health.python_version} · {health.key_present ? t('keyPresent') : t('keyAbsent')}</div>}</div>;
}

export default App;
