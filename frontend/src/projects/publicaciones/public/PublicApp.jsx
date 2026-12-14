import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';

import PublicationsPage from '../pages/PublicationsPage';

/**
 * Public-only app for the standalone publications deployment (Hostinger shared hosting).
 *
 * Ships ONLY the read-only publications — no auth, no dashboard, no admin code.
 * Every route resolves to the publications page so deep links / refreshes work behind
 * the SPA fallback in .htaccess.
 */
export default function PublicApp() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/publications" element={<PublicationsPage />} />
        <Route path="*" element={<Navigate to="/publications" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
