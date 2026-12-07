import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import api from '../api/client';
import { useAuth } from '../context/AuthContext';

/* ------------------------------------------------------------------ */
/* Shared definitions                                                  */
/* ------------------------------------------------------------------ */

export const DEFS = {
  lost: {
    label: 'Lost & Found',
    blurb: 'Report a lost belonging or hand in something you found. Claims are identity-verified by campus security.',
    required: ['item_category', 'location', 'date'],
    optional: ['map_url', 'contact'],
    statuses: ['Lost', 'Found', 'Claimed', 'Returned'],
    studentStatuses: ['Lost', 'Found'],
    files: 'image',
  },
  housing: {
    label: 'Accommodation',
    blurb: 'Verified hostels, PG rooms and shared flats near campus.',
    required: ['rent', 'deposit', 'address', 'housing_type', 'occupancy', 'facilities', 'distance'],
    optional: ['map_url', 'contact'],
    statuses: ['Available', 'Occupied'],
    studentStatuses: ['Available', 'Occupied'],
    files: 'image',
  },
  events: {
    label: 'Events & workshops',
    blurb: 'Fests, workshops, auditions and campus activities with calendar export.',
    required: ['start', 'end', 'venue', 'deadline', 'fee', 'organizer'],
    optional: ['map_url', 'registration_url'],
    statuses: ['Scheduled', 'Cancelled', 'Completed'],
    studentStatuses: [],
    files: 'optional',
  },
  jobs: {
    label: 'Jobs & internships',
    blurb: 'Placement-cell verified roles and internships. Report anything suspicious.',
    required: ['company', 'qualifications', 'skills', 'salary', 'deadline', 'location', 'work_mode', 'job_type'],
    optional: ['company_details', 'employer_verified', 'apply_url', 'contact'],
    statuses: ['Open', 'Closed'],
    studentStatuses: [],
    files: 'optional',
  },
  materials: {
    label: 'Study materials',
    blurb: 'Notes, question papers and references with in-browser PDF preview.',
    required: ['department', 'course', 'semester', 'subject', 'material_type'],
    optional: ['contact'],
    statuses: ['Available', 'Archived'],
    studentStatuses: ['Available'],
    files: 'document',
  },
  academic: {
    label: 'Academic updates',
    blurb: 'Exam timetables, assignment deadlines, practical schedules and notices.',
    required: ['department', 'semester', 'academic_type', 'deadline'],
    optional: ['important', 'exam_date', 'start_time', 'end_time', 'subject', 'venue'],
    statuses: ['Active', 'Archived'],
    studentStatuses: [],
    files: 'optional',
  },
  market: {
    label: 'Buy & Sell',
    blurb: 'Buy or sell textbooks, calculators and hostel essentials on campus.',
    required: ['price', 'condition', 'item_category', 'negotiable'],
    optional: ['contact'],
    statuses: ['Available', 'Sold'],
    studentStatuses: ['Available', 'Sold'],
    files: 'image',
  },
  community: {
    label: 'Student communities',
    blurb: 'Verified clubs and societies with coordinators, announcements and activity calendars.',
    required: ['coordinator', 'activities'],
    optional: ['join_url', 'contact', 'verified', 'next_activity'],
    statuses: ['Active', 'Inactive'],
    studentStatuses: [],
    files: 'image',
  },
};

const CHOICES = {
  housing_type: ['PG', 'Hostel', 'Flat', 'Shared room'],
  occupancy: ['Boys', 'Girls', 'Co-ed'],
  work_mode: ['Remote', 'Hybrid', 'On-site'],
  job_type: ['Full-time', 'Part-time', 'Internship'],
  condition: ['New', 'Used'],
  negotiable: ['Yes', 'No'],
  material_type: ['Notes', 'Question paper', 'Reference'],
  academic_type: ['Exam', 'Assignment', 'Practical', 'General'],
  important: ['Yes', 'No'],
  verified: ['Yes', 'No'],
  employer_verified: ['Yes', 'No'],
  item_category: ['Electronics', 'Books', 'Stationery', 'Furniture', 'Bottle', 'Other'],
};

const NUMBER_FIELDS = new Set(['rent', 'deposit', 'distance', 'fee', 'price', 'salary']);
const DATE_FIELDS = new Set(['date', 'deadline', 'exam_date', 'available_from', 'next_activity']);
const DATETIME_FIELDS = new Set(['start', 'end']);
const LONG_FIELDS = new Set(['facilities', 'activities', 'qualifications', 'skills', 'company_details']);
const MANAGER_ONLY = new Set(['employer_verified', 'verified']);

const LABELS = {
  rent: 'Monthly rent (₹)',
  deposit: 'Security deposit (₹)',
  distance: 'Distance from college (km)',
  fee: 'Entry fee (₹)',
  price: 'Price (₹)',
  salary: 'Monthly salary / stipend (₹)',
  contact: 'Private contact (shared only with approved requesters)',
  map_url: 'Google Maps link (HTTPS)',
  date: 'Lost/found date',
  start: 'Starts (local time)',
  end: 'Ends (local time)',
};

export const label = (key) =>
  LABELS[key] || key.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase());

const errText = (error) => {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length) return detail[0].msg || 'Please check your input.';
  return 'Please check your input and try again.';
};

const fileURL = (name) => `/api/campus/files/${encodeURIComponent(name)}`;
const privateURL = (name) => `/api/campus/private-files/${encodeURIComponent(name)}`;
const isPhoto = (name) => /\.(png|jpe?g)$/i.test(name);
const categoryLabel = (kind) => DEFS[kind]?.label || kind;

const asLocal = (value) => {
  if (!value) return '';
  if (/\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(value)) return value.slice(0, 16);
  return value;
};

function statusLabel(row) {
  if (row.kind === 'events' && row.status === 'Scheduled') {
    const parse = (value) => new Date(/Z$|[+-]\d\d:\d\d$/.test(value) ? value : `${value}+05:30`);
    const end = parse(row.details.end);
    const start = parse(row.details.start);
    if (end < new Date()) return 'Completed';
    if (start <= new Date()) return 'Ongoing';
    return 'Upcoming';
  }
  return row.status;
}

function ErrorLine({ error }) {
  return error ? <p role="alert" className="campus-error">{error}</p> : null;
}

function Notice({ children }) {
  return <p role="status" className="campus-success">{children}</p>;
}

function Empty({ title, children }) {
  return (
    <div className="empty-state">
      <h3>{title}</h3>
      {children && <p>{children}</p>}
    </div>
  );
}

function Spinner({ text = 'Loading…' }) {
  return <div className="empty-state" role="status">{text}</div>;
}

/* ------------------------------------------------------------------ */
/* Browse                                                              */
/* ------------------------------------------------------------------ */

function ListingCard({ row }) {
  const photo = (row.files || []).find(isPhoto);
  return (
    <Link className={`campus-listing listing-${row.kind}`} to={`/campus/item/${row.id}`}>
      {photo && (
        <img
          loading="lazy"
          src={fileURL(photo)}
          alt={row.demo ? 'Illustrative demo thumbnail' : row.title}
        />
      )}
      <div>
        <div className="listing-meta">
          {categoryLabel(row.kind)} · {statusLabel(row)} {row.demo ? ' · DEMO' : ''}
        </div>
        <h3>{row.title}</h3>
        {row.kind === 'housing' && <strong>₹{row.details.rent}/month · {row.details.address}</strong>}
        {row.kind === 'market' && <strong>₹{row.details.price} · {row.details.condition}</strong>}
        {row.kind === 'lost' && <p>{row.details.location} · {row.details.date}</p>}
        {row.kind === 'events' && <p>{asLocal(row.details.start).replace('T', ' ')} · {row.details.venue}</p>}
        {row.kind === 'jobs' && <p>{row.details.company} · {row.details.work_mode}</p>}
        {row.kind === 'materials' && <p>{row.details.subject} · Semester {row.details.semester}</p>}
        {row.kind === 'academic' && <p>{row.details.academic_type} · {row.details.deadline}</p>}
        {row.kind === 'community' && <p>Coordinator: {row.details.coordinator}</p>}
        <p>{(row.description || '').slice(0, 130)}</p>
        {row.kind === 'materials' && <small>{row.files.length} document(s)</small>}
      </div>
    </Link>
  );
}

export function CampusBrowse() {
  const { kind } = useParams();
  const { user } = useAuth();
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('');
  const [price, setPrice] = useState('');
  const [sort, setSort] = useState('newest');
  const [filterField, setFilterField] = useState('');
  const [filterValue, setFilterValue] = useState('');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [listMode, setListMode] = useState(false);

  useEffect(() => {
    setQuery('');
    setStatus('');
    setPrice('');
    setFilterField('');
    setFilterValue('');
    setPage(1);
  }, [kind]);

  useEffect(() => {
    let alive = true;
    setData(null);
    setError('');
    api
      .get('/campus/listings', {
        params: {
          kind: kind || undefined,
          q: query || undefined,
          status: status || undefined,
          max_price: ['housing', 'market'].includes(kind) && price ? price : undefined,
          sort,
          page,
          field: filterField || undefined,
          value: filterField ? filterValue : undefined,
          date_from: from || undefined,
          date_to: to || undefined,
        },
      })
      .then((response) => alive && setData(response.data))
      .catch((requestError) => alive && setError(errText(requestError)));
    return () => {
      alive = false;
    };
  }, [kind, query, status, price, sort, page, filterField, filterValue, from, to]);

  const def = DEFS[kind];
  const canSubmit = !user || user.role !== 'STUDENT' || (def && def.studentStatuses.length > 0);
  const pages = data ? Math.max(1, Math.ceil(data.total / 20)) : 1;
  const fieldOptions = def ? [...def.required, ...def.optional].filter((key) => key !== 'contact') : [];

  return (
    <section className="container page-section campus-feature">
      <div className="campus-title-row">
        <div>
          <h1>{def ? def.label : 'Campus services'}</h1>
          <p>{def ? def.blurb : 'Practical information shared by the campus community: lost items, accommodation, events, jobs, study material, academics, buy & sell and student communities.'}</p>
        </div>
        {user && (
          <Link className="btn btn-secondary" to="/campus/account">
            {user.role === 'STUDENT' ? 'My campus account' : 'Moderation dashboard'}
          </Link>
        )}
      </div>

      <nav className="feature-tabs" aria-label="Campus service categories">
        <Link to="/campus" className={!kind ? 'selected' : ''}>All services</Link>
        {Object.entries(DEFS).map(([key, value]) => (
          <Link key={key} className={kind === key ? 'selected' : ''} to={`/campus/${key}`}>
            {value.label}
          </Link>
        ))}
      </nav>

      {kind && def && canSubmit && (
        <Link className="btn btn-primary" to={user ? `/campus/new/${kind}` : '/student/login'}>
          Submit {def.label.toLowerCase()}
        </Link>
      )}
      {kind && def && !canSubmit && (
        <p className="campus-hint">This official category is published by the responsible space manager.</p>
      )}

      <div className="feature-filters">
        <label>
          Search
          <input
            value={query}
            onChange={(event) => { setQuery(event.target.value); setPage(1); }}
            placeholder="Search title, description and public details"
          />
        </label>
        {def && (
          <label>
            Status
            <select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
              <option value="">All</option>
              {(kind === 'events' ? ['Upcoming', 'Ongoing', 'Completed', 'Cancelled'] : def.statuses).map((value) => (
                <option key={value}>{value}</option>
              ))}
            </select>
          </label>
        )}
        {['housing', 'market'].includes(kind) && (
          <label>
            Maximum price (₹)
            <input type="number" min="0" value={price} onChange={(event) => { setPrice(event.target.value); setPage(1); }} />
          </label>
        )}
        {def && (
          <>
            <label>
              Filter by field
              <select value={filterField} onChange={(event) => { setFilterField(event.target.value); setFilterValue(''); setPage(1); }}>
                <option value="">Any field</option>
                {fieldOptions.map((key) => <option key={key} value={key}>{label(key)}</option>)}
              </select>
            </label>
            {filterField && (
              <label>
                {label(filterField)} equals
                {CHOICES[filterField] ? (
                  <select value={filterValue} onChange={(event) => { setFilterValue(event.target.value); setPage(1); }}>
                    <option value="">All</option>
                    {CHOICES[filterField].map((value) => <option key={value}>{value}</option>)}
                  </select>
                ) : (
                  <input value={filterValue} onChange={(event) => { setFilterValue(event.target.value); setPage(1); }} />
                )}
              </label>
            )}
          </>
        )}
        <label>
          Published from
          <input type="date" value={from} onChange={(event) => { setFrom(event.target.value); setPage(1); }} />
        </label>
        <label>
          Published to
          <input type="date" value={to} onChange={(event) => { setTo(event.target.value); setPage(1); }} />
        </label>
        <label>
          Sort
          <select value={sort} onChange={(event) => { setSort(event.target.value); setPage(1); }}>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
          </select>
        </label>
      </div>

      <ErrorLine error={error} />
      {!data && !error && <Spinner />}
      {data && data.items.length === 0 && (
        <Empty title="No listings match these filters">Try a different status, keyword or price range.</Empty>
      )}
      {data && data.items.length > 0 && (
        <>
          <div className="campus-result-bar">
            <span>{data.total} result{data.total === 1 ? '' : 's'}</span>
            <button type="button" onClick={() => setListMode((value) => !value)}>
              {listMode ? 'Grid view' : 'List view'}
            </button>
          </div>
          <div className={`campus-grid ${listMode ? 'campus-list-mode' : ''}`}>
            {data.items.map((row) => <ListingCard key={row.id} row={row} />)}
          </div>
          <div className="campus-pagination">
            <button className="btn" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</button>
            <span>Page {page} of {pages}</span>
            <button className="btn" disabled={page >= pages} onClick={() => setPage((value) => value + 1)}>Next</button>
          </div>
        </>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Detail                                                              */
/* ------------------------------------------------------------------ */

export function CampusDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const [row, setRow] = useState(null);
  const [error, setError] = useState('');
  const [result, setResult] = useState('');
  const [requestKind, setRequestKind] = useState('contact');
  const [message, setMessage] = useState('');
  const [claim, setClaim] = useState({ claimant_name: '', claimant_roll_no: '', claimant_email: '', proof: '' });
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setRow(null);
    setError('');
    api.get(`/campus/listings/${id}`).then((response) => setRow(response.data)).catch((requestError) => setError(errText(requestError)));
  }, [id]);

  useEffect(() => {
    if (!row) return;
    setRequestKind(row.kind === 'lost' && row.status === 'Found' ? 'claim' : ['housing', 'market', 'jobs', 'community'].includes(row.kind) ? 'contact' : 'report');
  }, [row?.id]);

  if (!row) {
    return <section className="container page-section"><ErrorLine error={error} />{!error && <Spinner />}</section>;
  }

  const details = row.details || {};
  const direction = details.map_url || (details.address || details.venue || details.location
    ? `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(details.address || details.venue || details.location)}`
    : null);
  const pdfs = (row.files || []).filter((name) => !isPhoto(name));
  const requestOptions = [
    ['report', 'Report listing'],
    ...(row.kind === 'lost' && row.status === 'Found' ? [['claim', 'Claim this item']] : []),
    ...(['housing', 'market', 'jobs', 'community'].includes(row.kind) && details.contact ? [['contact', 'Request private contact']] : []),
  ];

  const submitRequest = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setResult('');
    try {
      await api.post(`/campus/listings/${id}/requests`, {
        kind: requestKind,
        message,
        ...(requestKind === 'claim' ? claim : {}),
      });
      setResult(requestKind === 'claim'
        ? 'Claim submitted. Campus security will verify your identity before releasing the item.'
        : requestKind === 'contact'
          ? 'Contact request sent. The owner’s details are shared only after a manager approves it.'
          : 'Report submitted to the space manager.');
      setMessage('');
      setClaim({ claimant_name: '', claimant_roll_no: '', claimant_email: '', proof: '' });
    } catch (requestError) {
      setError(errText(requestError));
    } finally {
      setBusy(false);
    }
  };

  const saveListing = async () => {
    try {
      await api.put(`/campus/saved/${id}`);
      setResult('Listing saved to your account.');
    } catch (requestError) {
      setError(errText(requestError));
    }
  };

  const calendar = () => {
    const clean = (value) => String(value || '').replace(/[-:]/g, '');
    const ics = [
      'BEGIN:VCALENDAR', 'VERSION:2.0', 'BEGIN:VEVENT', `UID:studenthub-${row.id}`,
      `DTSTART:${clean(details.start)}00`, `DTEND:${clean(details.end)}00`,
      `SUMMARY:${row.title.replace(/[\r\n,;]/g, ' ')}`, `LOCATION:${(details.venue || '').replace(/[\r\n,;]/g, ' ')}`,
      'END:VEVENT', 'END:VCALENDAR',
    ].join('\r\n');
    const link = document.createElement('a');
    link.href = `data:text/calendar;charset=utf-8,${encodeURIComponent(ics)}`;
    link.download = `studenthub-event-${row.id}.ics`;
    link.click();
  };

  return (
    <section className="container page-section campus-feature">
      <Link to={`/campus/${row.kind}`}>← {categoryLabel(row.kind)}</Link>
      <h1>{row.title}</h1>
      <p className="campus-hint">
        {statusLabel(row)} · {row.demo ? 'DEMO — fictional example' : 'Manager-approved listing'} · Updated {new Date(row.updated_at).toLocaleDateString()}
      </p>
      <ErrorLine error={error} />
      {result && <Notice>{result}</Notice>}

      <div className="listing-gallery">
        {(row.files || []).filter(isPhoto).map((name) => (
          <a key={name} href={fileURL(name)} target="_blank" rel="noreferrer">
            <img src={fileURL(name)} alt={row.demo ? 'Illustrative demo thumbnail' : row.title} />
          </a>
        ))}
      </div>

      <p>{row.description}</p>
      <dl className="listing-details">
        {Object.entries(details).filter(([key]) => !key.endsWith('_url')).map(([key, value]) => (
          <div key={key}>
            <dt>{label(key)}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>

      <div className="feature-actions">
        {direction && <a className="btn btn-secondary" href={direction} target="_blank" rel="noreferrer">View on map</a>}
        {Object.entries(details).filter(([key, value]) => key.endsWith('_url') && key !== 'map_url' && value).map(([key, value]) => (
          <a key={key} className="btn btn-primary" href={value} target="_blank" rel="noreferrer">
            {key === 'apply_url' ? 'Apply now' : key === 'join_url' ? 'Join community' : 'Register'}
          </a>
        ))}
        {row.kind === 'events' && details.start && details.end && (
          <button className="btn btn-secondary" onClick={calendar}>Add to calendar</button>
        )}
        {user && <button className="btn btn-secondary" onClick={saveListing}>Save listing</button>}
      </div>

      {pdfs.map((name) => {
        const meta = row.file_metadata?.[name];
        return (
          <div key={name} className="campus-document">
            <div className="campus-document-head">
              <strong>{name.toLowerCase().endsWith('.pdf') ? 'Study document' : 'Attachment'}</strong>
              {meta && <small>{Math.ceil(meta.size / 1024)} KB · {meta.content_type}</small>}
            </div>
            <iframe src={fileURL(name)} title={`Preview ${name}`} loading="lazy" />
            <div className="feature-actions">
              <a className="btn btn-secondary" href={fileURL(name)} target="_blank" rel="noreferrer">Open preview</a>
              <a className="btn btn-primary" href={fileURL(name)} download>Download</a>
            </div>
          </div>
        );
      })}

      {user ? (
        <form className="card campus-request-form" onSubmit={submitRequest}>
          <h2>Contact the manager</h2>
          <label>
            Request type
            <select value={requestKind} onChange={(event) => setRequestKind(event.target.value)}>
              {requestOptions.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </select>
          </label>
          {user.role !== 'STUDENT' && <p className="campus-hint">You are signed in as staff; requests are optional for you.</p>}
          <label>
            Message
            <textarea required minLength={5} maxLength={1000} value={message} onChange={(event) => setMessage(event.target.value)} />
          </label>
          {requestKind === 'claim' && (
            <div className="feature-fields">
              <label>Full name<input required maxLength={120} value={claim.claimant_name} onChange={(event) => setClaim({ ...claim, claimant_name: event.target.value })} /></label>
              <label>College ID / roll number<input required maxLength={60} value={claim.claimant_roll_no} onChange={(event) => setClaim({ ...claim, claimant_roll_no: event.target.value })} /></label>
              <label>Email<input type="email" required maxLength={254} value={claim.claimant_email} onChange={(event) => setClaim({ ...claim, claimant_email: event.target.value })} /></label>
              <label>Ownership proof<textarea required maxLength={1000} value={claim.proof} onChange={(event) => setClaim({ ...claim, proof: event.target.value })} placeholder="Describe a distinguishing mark or feature only the owner would know." /></label>
            </div>
          )}
          <button className="btn btn-primary" disabled={busy}>{busy ? 'Sending…' : 'Send request'}</button>
        </form>
      ) : (
        <p><Link to="/student/login">Sign in</Link> to save this listing or contact the manager.</p>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Submit / edit                                                       */
/* ------------------------------------------------------------------ */

export function CampusForm() {
  const { kind, id } = useParams();
  const { user, loading } = useAuth();
  const navigate = useNavigate();
  const def = DEFS[kind];
  const [spaces, setSpaces] = useState([]);
  const [form, setForm] = useState({
    title: '', description: '', space_id: '', details: {}, files: [], status: '', expires_at: '',
  });
  const [error, setError] = useState('');
  const [result, setResult] = useState('');
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [loaded, setLoaded] = useState(!id);

  useEffect(() => {
    if (!def) return;
    setForm((current) => ({ ...current, status: def.statuses[0] }));
    api.get(`/campus/spaces/${kind}`).then((response) => setSpaces(response.data)).catch((requestError) => setError(errText(requestError)));
  }, [kind, def]);

  useEffect(() => {
    if (!id || !user || !def) return;
    const source = user.role === 'STUDENT' ? '/campus/mine' : '/campus/review';
    api.get(source)
      .then((response) => {
        const item = response.data.find((entry) => entry.id === Number(id) && entry.kind === kind);
        if (!item) {
          setError('Listing not found or you do not have access.');
          return;
        }
        setForm({
          title: item.title,
          description: item.description,
          space_id: item.space_id,
          details: { ...(item.details || {}) },
          files: [...(item.files || [])],
          status: item.status,
          expires_at: asLocal(item.expires_at),
        });
      })
      .catch((requestError) => setError(errText(requestError)))
      .finally(() => setLoaded(true));
  }, [id, user?.id, kind, def]);

  if (loading) return <Spinner text="Checking your session…" />;
  if (!user) return <section className="container page-section"><p><Link to="/student/login">Sign in</Link> to submit a listing.</p></section>;
  if (user.must_change_password) return <section className="container page-section"><p><Link to="/change-password">Change your temporary password first.</Link></p></section>;
  if (!def) return <section className="container page-section"><Empty title="Unknown campus category">Choose one of the eight campus services.</Empty></section>;
  if (user.role === 'STUDENT' && def.studentStatuses.length === 0) {
    return <section className="container page-section"><Empty title="Staff-only category">This category is published by the responsible space manager.</Empty></section>;
  }
  if (!loaded) return <Spinner />;

  const set = (key, value) => setForm((current) => ({ ...current, [key]: value }));
  const setDetail = (key, value) => setForm((current) => ({ ...current, details: { ...current.details, [key]: value } }));

  const fields = [...def.required, ...def.optional].filter((key) => !MANAGER_ONLY.has(key) || user.role !== 'STUDENT');

  const upload = async (event) => {
    const selected = Array.from(event.target.files || []);
    if (!selected.length) return;
    setUploading(true);
    setError('');
    try {
      const names = [];
      for (const file of selected) {
        const data = new FormData();
        data.append('file', file);
        const response = await api.post('/campus/files', data, { headers: { 'Content-Type': 'multipart/form-data' } });
        names.push(response.data.name);
      }
      setForm((current) => ({ ...current, files: [...current.files, ...names].slice(0, 6) }));
      setResult(`${names.length} file(s) uploaded.`);
    } catch (requestError) {
      setError(errText(requestError));
    } finally {
      setUploading(false);
      event.target.value = '';
    }
  };

  const removeFile = (name) => setForm((current) => ({ ...current, files: current.files.filter((entry) => entry !== name) }));

  const submit = async (draft) => {
    setBusy(true);
    setError('');
    setResult('');
    const payload = {
      kind,
      space_id: Number(form.space_id),
      title: form.title,
      description: form.description,
      details: form.details,
      files: form.files,
      status: form.status,
      expires_at: form.expires_at ? new Date(form.expires_at).toISOString() : null,
      draft,
    };
    try {
      await api[id ? 'put' : 'post'](`/campus/listings${id ? `/${id}` : ''}`, payload);
      navigate('/campus/account');
    } catch (requestError) {
      setError(errText(requestError));
      setBusy(false);
    }
  };

  return (
    <section className="container page-section campus-feature">
      <h1>{id ? 'Edit' : 'Submit'} {def.label}</h1>
      <p>{user.role === 'STUDENT' ? 'Student submissions are reviewed by the space manager before they appear publicly. Save a draft at any time.' : 'Manager submissions publish immediately. Save a draft to keep working later.'}</p>
      <ErrorLine error={error} />
      {result && <Notice>{result}</Notice>}
      <form onSubmit={(event) => { event.preventDefault(); submit(false); }}>
        <label>
          Space
          <select required value={form.space_id} onChange={(event) => set('space_id', event.target.value)}>
            <option value="">Choose space</option>
            {spaces.filter((space) => user.role !== 'SPACE_MANAGER' || space.id === user.space_id).map((space) => (
              <option key={space.id} value={space.id}>{space.name}</option>
            ))}
          </select>
        </label>
        <label>Title<input required minLength={3} maxLength={160} value={form.title} onChange={(event) => set('title', event.target.value)} /></label>
        <label>Description<textarea required minLength={10} maxLength={5000} value={form.description} onChange={(event) => set('description', event.target.value)} /></label>
        <label>
          Status
          <select value={form.status} onChange={(event) => set('status', event.target.value)}>
            {(user.role === 'STUDENT' ? def.studentStatuses : def.statuses).map((value) => <option key={value}>{value}</option>)}
          </select>
        </label>

        <div className="feature-fields">
          {fields.map((key) => (
            <label key={key}>
              {label(key)}
              {CHOICES[key] ? (
                <select required={def.required.includes(key)} value={form.details[key] || ''} onChange={(event) => setDetail(key, event.target.value)}>
                  <option value="">Choose</option>
                  {CHOICES[key].map((value) => <option key={value}>{value}</option>)}
                </select>
              ) : LONG_FIELDS.has(key) ? (
                <textarea required={def.required.includes(key)} maxLength={1000} value={form.details[key] || ''} onChange={(event) => setDetail(key, event.target.value)} />
              ) : (
                <input
                  required={def.required.includes(key)}
                  type={DATETIME_FIELDS.has(key) ? 'datetime-local' : DATE_FIELDS.has(key) ? 'date' : NUMBER_FIELDS.has(key) ? 'number' : key.endsWith('_url') ? 'url' : 'text'}
                  min={NUMBER_FIELDS.has(key) ? '0' : undefined}
                  step={key === 'distance' ? '0.1' : undefined}
                  maxLength={key.endsWith('_url') ? 500 : 1000}
                  value={form.details[key] || ''}
                  onChange={(event) => setDetail(key, event.target.value)}
                />
              )}
            </label>
          ))}
        </div>

        <label>
          Expiry (optional, must be in the future)
          <input type="datetime-local" value={form.expires_at} onChange={(event) => set('expires_at', event.target.value)} />
        </label>

        <div className="campus-upload">
          <strong>Attachments</strong>
          <p className="campus-hint">
            {def.files === 'image' ? 'At least one photo (PNG/JPG) is required to publish.' : def.files === 'document' ? 'A PDF document is required to publish.' : 'Optional PDF, PNG or JPG attachments.'}
            {' '}Maximum 6 files, 10 MB each.
          </p>
          <input type="file" accept=".pdf,.png,.jpg,.jpeg" multiple onChange={upload} disabled={uploading || form.files.length >= 6} />
          {uploading && <span role="status">Uploading…</span>}
          <ul className="campus-file-list">
            {form.files.map((name) => (
              <li key={name}>
                <a href={privateURL(name)} target="_blank" rel="noreferrer">{isPhoto(name) ? 'Photo' : 'Document'} · {name}</a>
                <button type="button" onClick={() => removeFile(name)}>Remove</button>
              </li>
            ))}
          </ul>
        </div>

        <div className="feature-actions">
          <button type="button" className="btn btn-secondary" disabled={busy || uploading} onClick={() => submit(true)}>Save draft</button>
          <button type="submit" className="btn btn-primary" disabled={busy || uploading}>{busy ? 'Saving…' : id ? 'Save & publish' : 'Publish'}</button>
          <Link className="btn btn-secondary" to="/campus/account">Cancel</Link>
        </div>
      </form>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Authentication and account recovery                                 */
/* ------------------------------------------------------------------ */

export function StudentLogin() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState('login');
  const [form, setForm] = useState({ username: '', password: '', full_name: '', email: '' });
  const [error, setError] = useState('');
  const [result, setResult] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setResult('');
    try {
      if (mode === 'register') {
        const response = await api.post('/campus/register', form);
        setResult(response.data.message + (response.data.email_status_message ? ` ${response.data.email_status_message}` : ''));
        setMode('login');
        setForm((current) => ({ ...current, password: '' }));
      } else {
        const account = await login(form.username, form.password);
        navigate(account.must_change_password ? '/change-password' : '/campus/account');
      }
    } catch (requestError) {
      setError(errText(requestError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="container page-section campus-feature campus-auth">
      <h1>{mode === 'login' ? 'Student sign in' : 'Create a student account'}</h1>
      <p>Use your college email. New accounts may need email verification or administrator activation.</p>
      <form onSubmit={submit}>
        {mode === 'register' && (
          <>
            <label>Full name<input required minLength={2} maxLength={100} value={form.full_name} onChange={(event) => setForm({ ...form, full_name: event.target.value })} /></label>
            <label>College email<input type="email" required maxLength={254} value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} /></label>
          </>
        )}
        <label>Username<input required minLength={3} maxLength={50} value={form.username} onChange={(event) => setForm({ ...form, username: event.target.value })} /></label>
        <label>Password{mode === 'register' && <small>At least 12 characters.</small>}<input type="password" required minLength={mode === 'register' ? 12 : 1} maxLength={72} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} /></label>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Sign in' : 'Register'}</button>
      </form>
      <div className="feature-actions">
        <button className="btn btn-secondary" onClick={() => { setMode(mode === 'login' ? 'register' : 'login'); setError(''); }}>{mode === 'login' ? 'Create a student account' : 'Back to sign in'}</button>
        <Link className="btn btn-secondary" to="/forgot-password">Forgot password?</Link>
      </div>
      <ErrorLine error={error} />
      {result && <Notice>{result}</Notice>}
    </section>
  );
}

export function ForgotPassword() {
  const [username, setUsername] = useState('');
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    setResult('');
    try {
      const response = await api.post('/auth/forgot-password', { username });
      setResult(response.data.message + (response.data.email_status_message ? ` ${response.data.email_status_message}` : ''));
    } catch (requestError) {
      setError(errText(requestError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="container page-section campus-feature campus-auth">
      <h1>Recover your password</h1>
      <p>Enter your username. If SMTP is configured, a single-use reset link is emailed. If it is not configured, staff can perform an assisted reset.</p>
      <form onSubmit={submit}>
        <label>Username<input required value={username} onChange={(event) => setUsername(event.target.value)} /></label>
        <button className="btn btn-primary" disabled={busy}>{busy ? 'Preparing…' : 'Prepare reset link'}</button>
      </form>
      <ErrorLine error={error} />
      {result && <Notice>{result}</Notice>}
      <p><Link to="/student/login">Back to sign in</Link></p>
    </section>
  );
}

export function ResetPassword() {
  const [params] = [new URLSearchParams(window.location.search)];
  const [token] = useState(params.get('token') || '');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [result, setResult] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    if (password !== confirm) {
      setError('Passwords do not match.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const response = await api.post('/auth/reset-password', { token, new_password: password });
      setResult(response.data.message);
    } catch (requestError) {
      setError(errText(requestError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="container page-section campus-feature campus-auth">
      <h1>Set a new password</h1>
      {!token && <p className="campus-error">This page needs a valid reset token from your email.</p>}
      <form onSubmit={submit}>
        <label>New password<input type="password" required minLength={12} maxLength={72} value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        <label>Confirm password<input type="password" required minLength={12} maxLength={72} value={confirm} onChange={(event) => setConfirm(event.target.value)} /></label>
        <button className="btn btn-primary" disabled={busy || !token}>{busy ? 'Saving…' : 'Reset password'}</button>
      </form>
      <ErrorLine error={error} />
      {result && <><Notice>{result}</Notice><p><Link to="/student/login">Sign in</Link></p></>}
    </section>
  );
}

export function VerifyEmail() {
  const [token] = useState(new URLSearchParams(window.location.search).get('token') || '');
  const [result, setResult] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!token) {
      setError('This page needs a verification token from your email.');
      return;
    }
    api.get('/auth/verify-email', { params: { token } })
      .then((response) => setResult(response.data.message))
      .catch((requestError) => setError(errText(requestError)));
  }, [token]);

  return (
    <section className="container page-section campus-feature campus-auth">
      <h1>Email verification</h1>
      {result && <><Notice>{result}</Notice><p><Link to="/student/login">Sign in</Link></p></>}
      <ErrorLine error={error} />
      {!result && !error && <Spinner text="Verifying…" />}
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Account, moderation and administration                              */
/* ------------------------------------------------------------------ */

const MODERATION_FILTERS = ['', 'pending', 'draft', 'approved', 'rejected', 'archived'];

export function CampusAccount() {
  const { user, loading } = useAuth();
  const [tab, setTab] = useState('submissions');
  const [items, setItems] = useState([]);
  const [saved, setSaved] = useState([]);
  const [requests, setRequests] = useState([]);
  const [students, setStudents] = useState([]);
  const [audit, setAudit] = useState([]);
  const [stats, setStats] = useState(null);
  const [profile, setProfile] = useState({ full_name: '', email: '' });
  const [filters, setFilters] = useState({ moderation: '', kind: '', q: '', expired: false });
  const [error, setError] = useState('');
  const [result, setResult] = useState('');
  const [busy, setBusy] = useState(false);
  const [verifiedClaims, setVerifiedClaims] = useState({});
  const staff = !!user && user.role !== 'STUDENT';
  const admin = user?.role === 'SUPER_ADMIN';

  const load = async () => {
    if (!user) return;
    setError('');
    try {
      const requestsList = [
        api.get(staff ? '/campus/review' : '/campus/mine', { params: staff ? filters : undefined }),
        api.get('/campus/saved'),
        api.get('/campus/requests'),
        api.get('/campus/profile'),
        ...(staff ? [api.get('/campus/audit'), api.get('/campus/stats')] : []),
        ...(admin ? [api.get('/campus/students')] : []),
      ];
      const [itemsResponse, savedResponse, requestsResponse, profileResponse, ...rest] = await Promise.all(requestsList);
      setItems(itemsResponse.data);
      setSaved(savedResponse.data);
      setRequests(requestsResponse.data);
      setProfile({ full_name: profileResponse.data.full_name || '', email: profileResponse.data.email || '' });
      if (staff) {
        setAudit(rest[0].data);
        setStats(rest[1].data);
      }
      if (admin) setStudents(rest[2].data);
    } catch (requestError) {
      setError(errText(requestError));
    }
  };

  useEffect(() => {
    load();
  }, [user?.id, filters.moderation, filters.kind, filters.q, filters.expired]);

  const run = async (action, message) => {
    setBusy(true);
    setError('');
    setResult('');
    try {
      const response = await action();
      setResult(message || 'Saved.');
      await load();
      return response;
    } catch (requestError) {
      setError(errText(requestError));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const moderate = (row, decision) => {
    let reason = '';
    if (decision === 'rejected') {
      reason = window.prompt('Rejection reason (required, shown to the submitter):') || '';
      if (!reason.trim()) return;
    }
    if (decision === 'archived' && !window.confirm('Archive this listing? It will disappear from public view.')) return;
    run(() => api.patch(`/campus/review/${row.id}`, { decision, reason }), `Listing ${decision}.`);
  };

  const publishDraft = (row) => run(() => api.patch(`/campus/listings/${row.id}/publish`), 'Listing submitted for review.');

  const moveToDraft = (row) => run(() => api.patch(`/campus/listings/${row.id}/draft`), 'Listing saved as a draft.');

  const changeStatus = (row, status) => run(() => api.patch(`/campus/listings/${row.id}/status`, { status }), 'Status updated.');

  const renew = (row) => {
    const value = window.prompt('New expiry date (YYYY-MM-DD). The listing must be renewed before it can be published again.', new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10));
    if (!value) return;
    const deadline = ['jobs', 'academic'].includes(row.kind)
      ? window.prompt('New deadline (YYYY-MM-DD), optional.', value) || undefined
      : undefined;
    run(() => api.patch(`/campus/listings/${row.id}/renew`, { expires_at: new Date(`${value}T23:59`).toISOString(), deadline }), 'Listing renewed.');
  };

  const resolveRequest = (request, decision) => {
    if (request.kind === 'claim' && decision === 'approved' && !verifiedClaims[request.id]) {
      setError('Tick “identity verified” before approving a claim.');
      return;
    }
    if (decision === 'rejected' && !window.confirm('Reject this request?')) return;
    run(
      () => api.patch(`/campus/requests/${request.id}`, {
        decision,
        identity_verified: !!verifiedClaims[request.id],
        resolution_note: '',
      }),
      `Request ${decision}.`,
    );
  };

  const activateStudent = (student, active) => run(
    () => api.patch(`/campus/students/${student.id}`, { active, verify_email: active }),
    active ? 'Student activated.' : 'Student suspended.',
  );

  const resetStudent = async (student) => {
    if (!window.confirm(`Generate a temporary password for ${student.username}?`)) return;
    const response = await run(() => api.post(`/campus/students/${student.id}/reset-password`), 'Temporary password generated.');
    if (response) window.alert(`Temporary password for ${student.username}: ${response.data.temporary_password}\nThe student must change it after signing in.`);
  };

  const download = async (entity) => {
    try {
      const response = await api.get(admin ? `/admin/export/${entity}` : `/campus/export`, { params: admin ? undefined : { entity }, responseType: 'blob' });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement('a');
      link.href = url;
      link.download = `studenthub-${entity}.csv`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (requestError) {
      setError(errText(requestError));
    }
  };

  if (loading) return <Spinner text="Loading your account…" />;
  if (!user) return <section className="container page-section"><p><Link to="/student/login">Sign in</Link> to view your campus account.</p></section>;
  if (user.must_change_password) return <section className="container page-section"><p><Link to="/change-password">Change your temporary password first.</Link></p></section>;

  const roleLabel = admin ? 'Super Admin' : staff ? 'Space manager' : 'Student';
  const pending = items.filter((row) => row.moderation === 'pending').length;

  return (
    <section className="container page-section campus-feature">
      <div className="campus-title-row">
        <div>
          <h1>{staff ? 'Campus moderation' : 'My campus account'}</h1>
          <p>{roleLabel} · {items.length} listing(s) · {pending} awaiting review · {requests.filter((request) => request.status === 'pending').length} open request(s)</p>
        </div>
        <button className="btn btn-secondary" onClick={load} disabled={busy}>Refresh</button>
      </div>

      <ErrorLine error={error} />
      {result && <Notice>{result}</Notice>}

      <div className="feature-tabs" role="tablist">
        {['submissions', 'requests', 'profile', ...(staff ? ['audit'] : []), ...(admin ? ['students', 'admin'] : [])].map((name) => (
          <button key={name} role="tab" aria-selected={tab === name} className={tab === name ? 'selected' : ''} onClick={() => setTab(name)}>
            {name === 'submissions' ? 'Listings' : name === 'requests' ? 'Claims & requests' : name === 'profile' ? 'Profile' : name === 'audit' ? 'Audit history' : name === 'students' ? 'Student accounts' : 'Administration'}
          </button>
        ))}
      </div>

      {tab === 'submissions' && (
        <>
          {staff && (
            <div className="feature-filters">
              <label>Moderation
                <select value={filters.moderation} onChange={(event) => setFilters({ ...filters, moderation: event.target.value })}>
                  {MODERATION_FILTERS.map((value) => <option key={value || 'all'} value={value}>{value || 'All'}</option>)}
                </select>
              </label>
              <label>Category
                <select value={filters.kind} onChange={(event) => setFilters({ ...filters, kind: event.target.value })}>
                  <option value="">All</option>
                  {Object.entries(DEFS).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
                </select>
              </label>
              <label>Search<input value={filters.q} onChange={(event) => setFilters({ ...filters, q: event.target.value })} /></label>
              <label className="campus-check"><input type="checkbox" checked={filters.expired} onChange={(event) => setFilters({ ...filters, expired: event.target.checked })} /> Expired only</label>
            </div>
          )}
          {stats && (
            <p className="campus-stats">
              Approved {stats.listings.approved} · Pending {stats.listings.pending} · Drafts {stats.listings.draft} · Rejected {stats.listings.rejected} · Archived {stats.listings.archived} · Expired {stats.listings.expired}
            </p>
          )}
          {items.length === 0 && <Empty title="No listings here yet">Submissions and drafts will appear in this list.</Empty>}
          {items.map((row) => {
            const expired = row.expires_at && new Date(row.expires_at) < new Date();
            return (
              <article className="review-row campus-review" key={row.id}>
                <div className="campus-review-head">
                  <div>
                    <span className="badge badge-category">{categoryLabel(row.kind)}</span>{' '}
                    <span className={`badge moderation-${row.moderation}`}>{row.moderation}</span>{' '}
                    <span className="badge badge-space">{row.status}</span>{' '}
                    {expired && <span className="badge badge-expired">EXPIRED</span>}
                  </div>
                  <small>Updated {new Date(row.updated_at).toLocaleDateString()}</small>
                </div>
                <strong>{row.title}</strong>
                <p>{row.description}</p>
                {row.reason && <p className="campus-error">{row.reason}</p>}
                <div className="feature-actions">
                  <Link className="btn btn-secondary" to={`/campus/edit/${row.kind}/${row.id}`}>Edit</Link>
                  {!staff && ['draft', 'rejected'].includes(row.moderation) && (
                    <button className="btn btn-primary" disabled={busy} onClick={() => publishDraft(row)}>Publish</button>
                  )}
                  {!staff && row.moderation === 'approved' && <button className="btn btn-secondary" disabled={busy} onClick={() => moveToDraft(row)}>Unpublish</button>}
                  <button className="btn btn-secondary" disabled={busy} onClick={() => renew(row)}>Renew expiry</button>
                  {(expired || row.moderation === 'approved') && (
                    <label className="campus-inline-select">Status
                      <select value={row.status} onChange={(event) => changeStatus(row, event.target.value)}>
                        {(staff ? DEFS[row.kind].statuses : DEFS[row.kind].studentStatuses).map((value) => <option key={value}>{value}</option>)}
                      </select>
                    </label>
                  )}
                  {staff && ['approved', 'rejected', 'archived', 'draft'].map((decision) => (
                    <button key={decision} className="btn btn-secondary" disabled={busy} onClick={() => moderate(row, decision)}>{decision}</button>
                  ))}
                </div>
                <div className="campus-file-list">
                  {(row.files || []).map((name) => (
                    <a key={name} href={privateURL(name)} target="_blank" rel="noreferrer">{isPhoto(name) ? 'Photo' : 'Document'} · {name}</a>
                  ))}
                </div>
              </article>
            );
          })}
        </>
      )}

      {tab === 'requests' && (
        <>
          <h2>{staff ? 'Claims, reports and private contact requests' : 'My submitted requests'}</h2>
          {requests.length === 0 && <Empty title="No requests yet">Claims, reports and contact requests will appear here.</Empty>}
          {requests.map((request) => (
            <article className="review-row campus-review" key={request.id}>
              <div className="campus-review-head">
                <strong>{request.title} · {request.kind} · {request.status}</strong>
                {request.identity_verified && <span className="badge moderation-approved">Identity verified</span>}
              </div>
              <p>{request.message}</p>
              {request.claimant_name && (
                <p className="campus-claimant">
                  Claimant: {request.claimant_name} · ID {request.claimant_roll_no} · {request.claimant_email}
                  {request.proof && <><br />Proof: {request.proof}</>}
                </p>
              )}
              {request.contact && <p><strong>Approved private contact:</strong> {request.contact}</p>}
              {request.resolution_note && <p>Manager note: {request.resolution_note}</p>}
              {staff && request.status === 'pending' && (
                <div className="feature-actions">
                  {request.kind === 'claim' && (
                    <label className="campus-check">
                      <input
                        type="checkbox"
                        checked={!!verifiedClaims[request.id]}
                        onChange={(event) => setVerifiedClaims({ ...verifiedClaims, [request.id]: event.target.checked })}
                      />
                      Identity verified (ID card and ownership proof checked)
                    </label>
                  )}
                  <button className="btn btn-primary" disabled={busy} onClick={() => resolveRequest(request, 'approved')}>Approve</button>
                  <button className="btn btn-secondary" disabled={busy} onClick={() => resolveRequest(request, 'rejected')}>Reject</button>
                </div>
              )}
            </article>
          ))}
        </>
      )}

      {tab === 'profile' && (
        <form className="campus-profile" onSubmit={(event) => { event.preventDefault(); run(() => api.patch('/campus/profile', profile), 'Profile updated.'); }}>
          <h2>Contact profile</h2>
          <p className="campus-hint">Your email is used for verification and password recovery. Changing it requires re-verification.</p>
          <label>Full name<input required minLength={2} maxLength={100} value={profile.full_name} onChange={(event) => setProfile({ ...profile, full_name: event.target.value })} /></label>
          <label>Email<input type="email" maxLength={254} value={profile.email} onChange={(event) => setProfile({ ...profile, email: event.target.value })} /></label>
          <button className="btn btn-primary" disabled={busy}>Update profile</button>
          <h2>Saved listings</h2>
          {saved.length === 0 ? <Empty title="Nothing saved yet" /> : saved.map((row) => (
            <div key={row.id} className="campus-saved-row">
              <Link to={`/campus/item/${row.id}`}>{row.title}</Link>
              <button className="btn btn-secondary" onClick={() => run(() => api.delete(`/campus/saved/${row.id}`), 'Removed from saved.')}>Remove</button>
            </div>
          ))}
        </form>
      )}

      {tab === 'audit' && (
        <>
          <h2>Audit history</h2>
          <p className="campus-hint">Security-relevant actions recorded for your account{admin ? ' and the whole platform' : ''}.</p>
          {audit.length === 0 ? <Empty title="No audit events" /> : (
            <div className="campus-table-wrap">
              <table>
                <thead><tr><th>When</th><th>Action</th><th>Target</th><th>Detail</th></tr></thead>
                <tbody>
                  {audit.map((event, index) => (
                    <tr key={`${event.action}-${index}`}>
                      <td>{new Date(event.date).toLocaleString()}</td>
                      <td>{event.action}</td>
                      <td>{event.target}</td>
                      <td>{event.detail || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="feature-actions">
            <button className="btn btn-secondary" onClick={() => download('listings')}>Export listings CSV</button>
            <button className="btn btn-secondary" onClick={() => download('requests')}>Export requests CSV</button>
          </div>
        </>
      )}

      {tab === 'students' && admin && (
        <>
          <h2>Student accounts</h2>
          <p className="campus-hint">Activate verified students, suspend abusive accounts, force a password reset, or export the register.</p>
          {students.length === 0 ? <Empty title="No student accounts" /> : (
            <div className="campus-table-wrap">
              <table>
                <thead><tr><th>Username</th><th>Name</th><th>Email</th><th>Status</th><th>Actions</th></tr></thead>
                <tbody>
                  {students.map((student) => (
                    <tr key={student.id}>
                      <td>{student.username}</td>
                      <td>{student.full_name || '—'}</td>
                      <td>{student.email || '—'}</td>
                      <td>
                        {student.active ? 'Active' : 'Suspended'} · {student.email_verified ? 'verified' : 'unverified'}
                        {student.must_change_password ? ' · temp password' : ''}
                      </td>
                      <td className="campus-row-actions">
                        <button className="btn btn-secondary" disabled={busy} onClick={() => activateStudent(student, !student.active)}>
                          {student.active ? 'Suspend' : 'Activate'}
                        </button>
                        <button className="btn btn-secondary" disabled={busy} onClick={() => resetStudent(student)}>Reset password</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="feature-actions">
            <button className="btn btn-secondary" onClick={() => download('students')}>Export students CSV</button>
          </div>
        </>
      )}

      {tab === 'admin' && admin && (
        <>
          <h2>Administration tools</h2>
          <p className="campus-hint">Exports contain personal data and are written to the audit log. Demo refresh replaces only clearly marked fictional records and never touches real users or listings.</p>
          <div className="feature-actions">
            {['notices', 'spaces', 'managers', 'students', 'listings', 'requests', 'audit'].map((entity) => (
              <button key={entity} className="btn btn-secondary" onClick={() => download(entity)}>Export {entity}</button>
            ))}
            <button
              className="btn btn-primary"
              disabled={busy}
              onClick={() => { if (window.confirm('Refresh fictional demo listings? Real user data will not be deleted.')) run(() => api.post('/campus/demo/refresh'), 'Demo content refreshed.'); }}
            >
              Refresh demo content
            </button>
          </div>
          <h2>Space requests</h2>
          <p><Link to="/admin/space-requests">Review pending space and community requests</Link></p>
        </>
      )}
    </section>
  );
}
