import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useQuery } from '@tanstack/react-query';
import { Link, Route, Routes, useLocation, useNavigate } from 'react-router-dom';
const ResultsPage = lazy(() => import('./features/results/ResultsPage'));
const ProjectPage = lazy(() => import('./features/project/ProjectPage'));
const PipelinePage = lazy(() => import('./features/pipeline/PipelinePage'));

type PageId = 'overview' | 'pipeline' | 'targeting' | 'groups' | 'sensitivities' | 'provenance' | 'tools' | 'memory' | 'reports' | 'documentation' | 'settings';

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
  const [apiOnline, setApiOnline] = useState(false);
  const sessions = useQuery({queryKey:['sessions'],queryFn:async()=>{const response=await fetch('/api/sessions');if(!response.ok)throw new Error('API unavailable');return response.json() as Promise<{sessions:{id:string;run_label:string|null;mode:string;status:string;recorded_status?:string}[]}>},refetchInterval:2500});
  const overview = useQuery({queryKey:['overview',basis],queryFn:async()=>{const response=await fetch(`/api/results/overview?basis=${encodeURIComponent(basis)}`);if(!response.ok)throw new Error('Results unavailable');return response.json() as Promise<{run_label:string|null;population_sha256:string|null}>}});
  const runningSession = sessions.data?.sessions.find((row)=>row.status==='running');
  const latestSession = sessions.data?.sessions[0];
  const activeRun = latestSession?.run_label ?? overview.data?.run_label;

  const refreshHealth = useCallback(async () => {
    try {
      const response = await fetch('/api/health');
      if (!response.ok) throw new Error('API unavailable');
      await response.json();
      setApiOnline(true);
    } catch {
      setApiOnline(false);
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
  useEffect(()=>{const updateTheme=(event:Event)=>{const value=(event as CustomEvent<string>).detail;if(value==='light'||value==='dark')setTheme(value)};window.addEventListener('p49-theme-change',updateTheme);return()=>window.removeEventListener('p49-theme-change',updateTheme)},[setTheme]);
  useEffect(() => {
    const url = new URL(window.location.href);
    if (url.searchParams.get('basis') !== basis) {
      url.searchParams.set('basis', basis);
      window.history.replaceState({}, '', url);
    }
  }, [basis]);

  const activePage = pageIds.find((id) => routeByPage[id] === location.pathname) ?? 'overview';
  const pages = useMemo(() => pageIds.map((id) => ({ id, label: t(id) })), [t]);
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
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button className="search-trigger" onClick={() => setPaletteOpen(true)} aria-keyshortcuts="Control+K Meta+K">
            <span aria-hidden="true">⌕</span><span>{t('searchHint')}</span><kbd>Ctrl K</kbd>
          </button>
          <div className="sidebar-footnote"><span className="status-dot" />{runningSession?.mode==='live'?t('modeLive'):t('modeDemo')} <span>·</span> {t('phaseReady')}</div>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-left">
            <span className="mode-chip"><span className="mode-icon">◉</span>{runningSession?.mode==='live'?t('modeLive'):t('modeDemo')}</span>
            <label className="basis-control"><span>{t('basis')}</span>
              <select aria-label={t('basis')} value={basis} onChange={(event) => setBasis(event.target.value)}>
                <option value="personne">{t('person')}</option><option value="ménage">{t('household')}</option>
              </select>
            </label>
            <span className="run-chip" title={overview.data?.population_sha256??undefined}><span className="run-dot" />{t('run')}: {activeRun??t('noRun')}{overview.data?.population_sha256&&<small> · {overview.data.population_sha256.slice(0,12)}</small>}</span>
          </div>
          <div className="topbar-right">
            <span className={`api-status ${apiOnline ? 'online' : 'offline'}`}><span className="status-dot" />{apiOnline ? t('apiOnline') : t('apiOffline')}</span>
            <span className="session-status"><span className="idle-mark">Ⅱ</span>{t('session')}: {runningSession?.status??latestSession?.recorded_status??latestSession?.status??t('idle')}</span>
            <button className="icon-button" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} aria-label={`${t('theme')}: ${theme === 'dark' ? t('themeDark') : t('themeLight')}`} title={t('theme')}>
              {theme === 'dark' ? '☼' : '◐'}
            </button>
            <button className="language-button" onClick={changeLanguage} aria-label={t('language')}>{i18n.language === 'fr' ? 'EN' : 'FR'}</button>
          </div>
        </header>

        <main className="content-area">
          <div className="epistemic-banner"><span className="banner-glyph" aria-hidden="true">i</span><span>{t('notice')}</span><button onClick={() => void refreshHealth()} aria-label={t('refresh')} title={t('refresh')} className="banner-refresh">↻</button></div>
          <Suspense fallback={<div className="future-page" role="status">{t('loading')}</div>}><Routes>
            <Route path="/" element={<ResultsPage page="overview" basis={basis} />} />
            <Route path="/pipeline" element={<PipelinePage />} />
            {(['targeting', 'groups', 'sensitivities'] as const).map((id) => <Route key={id} path={routeByPage[id]} element={<ResultsPage page={id} basis={basis} />} />)}
            {(['provenance', 'tools', 'memory', 'reports', 'documentation'] as const).map((id) => <Route key={id} path={routeByPage[id]} element={<ProjectPage page={id} />} />)}
            <Route path="/settings" element={<ProjectPage page="settings" />} />
            <Route path="*" element={<ResultsPage page="overview" basis={basis} />} />
          </Routes></Suspense>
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

export default App;
