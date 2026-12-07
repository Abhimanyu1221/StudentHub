import React from 'react';
import { Link } from 'react-router-dom';

export function NotFound() {
  return (
    <section className="container page-section campus-feature campus-auth">
      <p className="eyebrow">404</p>
      <h1>Page not found</h1>
      <p>The page you requested does not exist, or it may have moved. Use the links below to continue.</p>
      <div className="feature-actions">
        <Link className="btn btn-primary" to="/">Home</Link>
        <Link className="btn btn-secondary" to="/search">Search</Link>
        <Link className="btn btn-secondary" to="/campus">Campus services</Link>
      </div>
    </section>
  );
}
