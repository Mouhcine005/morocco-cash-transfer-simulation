import { render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import './i18n';
import App from './App';

describe('application shell', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
  });

  it('shows the French notice, navigation, and a clear data error without an API', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><App /></MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText(/Résultats conditionnels aux données et aux hypothèses/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Vue d'ensemble/ })).toBeInTheDocument();
    expect(screen.getByText('API locale indisponible')).toBeInTheDocument();
  });
});
