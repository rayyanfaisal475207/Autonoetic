/**
 * Settings page. Privacy (M14) first; activity review (M23), memory and identity review (M24),
 * status (M25), deletion (M26) and disconnect (M27) are added as tabs.
 */
import { useState } from 'react';
import PrivacySettings from './PrivacySettings';
import ActivityTab from './activity/ActivityTab';
import DeleteTab from './delete/DeleteTab';
import DisconnectTab from './disconnect/DisconnectTab';
import IdentityTab from './identity/IdentityTab';
import MemoryTab from './memory/MemoryTab';
import StatusTab from './status/StatusTab';

const TABS = [
  { id: 'privacy', label: 'Privacy' },
  { id: 'activity', label: 'Activity' },
  { id: 'memory', label: 'Memory' },
  { id: 'people', label: 'People' },
  { id: 'delete', label: 'Delete' },
  { id: 'disconnect', label: 'Disconnect' },
  { id: 'status', label: 'Status' },
] as const;
type TabId = (typeof TABS)[number]['id'];

export default function App() {
  const [tab, setTab] = useState<TabId>('privacy');
  return (
    <main className="mx-auto max-w-3xl p-8 font-sans text-sm text-slate-900">
      <h1 className="text-2xl font-semibold">Autonoetic settings</h1>
      <nav className="mt-4 flex gap-2 border-b border-slate-200" aria-label="Settings sections">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-current={tab === t.id ? 'page' : undefined}
            className={`-mb-px border-b-2 px-3 py-2 ${tab === t.id ? 'border-slate-900 font-semibold' : 'border-transparent text-slate-600'}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>
      <div className="mt-6">
        {tab === 'privacy' && <PrivacySettings />}
        {tab === 'activity' && <ActivityTab />}
        {tab === 'memory' && <MemoryTab />}
        {tab === 'people' && <IdentityTab />}
        {tab === 'delete' && <DeleteTab />}
        {tab === 'disconnect' && <DisconnectTab />}
        {tab === 'status' && <StatusTab />}
      </div>
    </main>
  );
}
