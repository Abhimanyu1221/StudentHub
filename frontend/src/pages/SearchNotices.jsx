import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import api from '../api/client';
import { NoticeCard } from '../components/NoticeCard';
import { Search, RefreshCw } from 'lucide-react';

const CATEGORIES = [
  { label: 'All Categories', value: '' },
  { label: 'Academic', value: 'ACADEMIC' },
  { label: 'Exams', value: 'EXAM' },
  { label: 'Assignments', value: 'ASSIGNMENT' },
  { label: 'Events', value: 'EVENT' },
  { label: 'Opportunities', value: 'OPPORTUNITY' },
  { label: 'Study Material', value: 'STUDY_MATERIAL' },
  { label: 'Accommodation', value: 'ACCOMMODATION' },
  { label: 'Lost & Found', value: 'LOST_AND_FOUND' },
];

const CATEGORY_LABELS = {
  lost: 'Lost & Found',
  housing: 'Accommodation',
  events: 'Events',
  jobs: 'Jobs',
  materials: 'Study materials',
  academic: 'Academic updates',
  market: 'Buy & Sell',
  community: 'Student communities',
};

const fileURL = (name) => `/api/campus/files/${encodeURIComponent(name)}`;
const isPhoto = (name) => /\.(png|jpe?g)$/i.test(name);

export const SearchNotices = () => {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get('q') || '');
  const [spaces, setSpaces] = useState([]);
  const [selectedSpace, setSelectedSpace] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('');
  const [includeExpired, setIncludeExpired] = useState(false);
  const [notices, setNotices] = useState([]);
  const [listings, setListings] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    api.get('/spaces').then((response) => setSpaces(response.data)).catch(() => setError('Could not load spaces.'));
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError('');
    api.get('/search', { params: { q: query, limit: 50, include_expired: includeExpired } })
      .then((response) => {
        if (!alive) return;
        setNotices(response.data.notices || []);
        setListings(response.data.listings || []);
      })
      .catch(() => alive && setError('Search failed. Please try again.'))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [query, includeExpired]);

  const filteredNotices = notices.filter((notice) => (
    (!selectedCategory || notice.category === selectedCategory)
    && (!selectedSpace || String(notice.space_id) === String(selectedSpace))
  ));
  const filteredListings = listings.filter((listing) => (
    !selectedSpace || String(listing.space_id) === String(selectedSpace)
  ));
  const total = filteredNotices.length + filteredListings.length;

  return (
    <div className="container page-section">
      <div style={{ textAlign: 'left', marginBottom: '1.5rem' }}>
        <h1 style={{ fontSize: '1.65rem', marginBottom: '0.4rem', color: '#24374a' }}>Search StudentHub</h1>
        <p style={{ color: '#596775', fontSize: '0.95rem' }}>
          One search across official notices and every campus service. Private contact details are never included in results.
        </p>
      </div>

      <div className="card" style={{ marginBottom: '2rem' }}>
        <form onSubmit={(event) => event.preventDefault()} style={{ marginBottom: '1rem' }}>
          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            <div style={{ flex: 1, minWidth: '220px', position: 'relative' }}>
              <Search size={18} style={{ position: 'absolute', left: '12px', top: '12px', color: '#94a3b8' }} />
              <input
                type="text"
                className="input-field"
                aria-label="Search notices and campus services"
                placeholder="Search notices, accommodation, jobs, events, study material..."
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                style={{ paddingLeft: '2.5rem' }}
              />
            </div>
            <button type="submit" className="btn btn-primary">Search</button>
          </div>
        </form>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '1rem', alignItems: 'end' }}>
          <div>
            <label className="form-label">Filter by Space</label>
            <select className="input-field" value={selectedSpace} onChange={(event) => setSelectedSpace(event.target.value)}>
              <option value="">All Spaces</option>
              {spaces.map((space) => <option key={space.id} value={space.id}>{space.name}</option>)}
            </select>
          </div>
          <div>
            <label className="form-label">Notice category</label>
            <select className="input-field" value={selectedCategory} onChange={(event) => setSelectedCategory(event.target.value)}>
              {CATEGORIES.map((category) => <option key={category.value} value={category.value}>{category.label}</option>)}
            </select>
          </div>
          <label className="checkbox-group" style={{ fontSize: '0.85rem', color: '#475569' }}>
            <input type="checkbox" checked={includeExpired} onChange={(event) => setIncludeExpired(event.target.checked)} />
            Include expired notices
          </label>
        </div>
      </div>

      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <h2 style={{ fontSize: '1.25rem', color: '#24374a' }}>Results ({total})</h2>
        {loading && <RefreshCw size={16} className="animate-spin" color="#24374a" />}
      </div>
      {error && <p role="alert" className="campus-error">{error}</p>}

      {loading ? (
        <div className="empty-state">Searching notices and campus services...</div>
      ) : total === 0 ? (
        <div className="empty-state">
          <h3>No matching records</h3>
          <p>Try a different keyword or clear the space and category filters.</p>
        </div>
      ) : (
        <>
          <h3 style={{ fontSize: '1.1rem', color: '#24374a', margin: '1.5rem 0 0.75rem' }}>Official notices ({filteredNotices.length})</h3>
          {filteredNotices.length === 0 ? (
            <p className="campus-hint">No notices match this filter.</p>
          ) : (
            <div className="grid-cards">
              {filteredNotices.map((notice) => <NoticeCard key={notice.id} notice={notice} />)}
            </div>
          )}

          <h3 style={{ fontSize: '1.1rem', color: '#24374a', margin: '2rem 0 0.75rem' }}>Campus services ({filteredListings.length})</h3>
          {filteredListings.length === 0 ? (
            <p className="campus-hint">No campus listings match this filter.</p>
          ) : (
            <div className="campus-grid">
              {filteredListings.map((row) => {
                const photo = (row.files || []).find(isPhoto);
                return (
                  <Link key={row.id} className="campus-listing" to={`/campus/item/${row.id}`}>
                    {photo && <img loading="lazy" src={fileURL(photo)} alt={row.title} />}
                    <div>
                      <div className="listing-meta">{CATEGORY_LABELS[row.kind] || row.kind} · {row.status}{row.demo ? ' · DEMO' : ''}</div>
                      <h3>{row.title}</h3>
                      <p>{(row.description || '').slice(0, 130)}</p>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </>
      )}
    </div>
  );
};
