import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

describe('application shell', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
  });

  it('shows the French notice, navigation, and Phase 0 state without an API', async () => {
    render(<MemoryRouter><App /></MemoryRouter>);
    expect(await screen.findByText(/Résultats conditionnels aux données et aux hypothèses/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Vue d'ensemble/ })).toBeInTheDocument();
    expect(screen.getByText(/Phase 0 · Fondations/)).toBeInTheDocument();
    expect(screen.getByText('API locale indisponible')).toBeInTheDocument();
  });
});
