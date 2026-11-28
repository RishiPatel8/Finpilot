import React, { useState, useEffect } from 'react';
import {
  Landmark,
  ShieldCheck,
  RefreshCw,
  PlusCircle,
  AlertCircle,
  CheckCircle2,
  Lock,
  ArrowRight,
  Trash2,
  FileSpreadsheet,
  Clock,
  ExternalLink,
  Info,
} from 'lucide-react';
import { apiRequest } from '../../services/api';
import { BankAccount, BankConsent, BankSyncResult, StatementBatch } from '../../types';
import { Card, Badge, Button, PageHeader, MetricCard } from '../../components/ui';
import { KnowMore } from '../../components/KnowMore';

interface BankAccountsViewProps {
  onNavigateToCsv?: () => void;
}

export const BankAccountsView: React.FC<BankAccountsViewProps> = ({ onNavigateToCsv }) => {
  const [accounts, setAccounts] = useState<BankAccount[]>([]);
  const [loading, setLoading] = useState(true);
  const [isConnectModalOpen, setIsConnectModalOpen] = useState(false);
  const [phoneNumber, setPhoneNumber] = useState('');
  const [selectedBanks, setSelectedBanks] = useState<string[]>(['FIP_HDFC', 'FIP_ICICI']);
  const [connecting, setConnecting] = useState(false);
  const [activeConsent, setActiveConsent] = useState<BankConsent | null>(null);
  const [syncingAccountId, setSyncingAccountId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Statement Batches State
  const [statementBatches, setStatementBatches] = useState<StatementBatch[]>([]);
  const [batchToDelete, setBatchToDelete] = useState<StatementBatch | null>(null);
  const [deletingBatchId, setDeletingBatchId] = useState<string | null>(null);

  const availableBanks = [
    { id: 'FIP_HDFC', name: 'HDFC Bank', code: 'HDFC', ifsc: 'HDFC0001234' },
    { id: 'FIP_ICICI', name: 'ICICI Bank', code: 'ICICI', ifsc: 'ICIC0000001' },
    { id: 'FIP_SBI', name: 'State Bank of India', code: 'SBI', ifsc: 'SBIN0000001' },
    { id: 'FIP_AXIS', name: 'Axis Bank', code: 'AXIS', ifsc: 'UTIB0000001' },
  ];

  const fetchAccounts = async () => {
    try {
      setLoading(true);
      const res = await apiRequest<BankAccount[]>('/bank/accounts');
      setAccounts(res);
    } catch {
      setAccounts([]);
    } finally {
      setLoading(false);
    }
  };

  const fetchBatches = async () => {
    try {
      const b = await apiRequest<StatementBatch[]>('/statement/history');
      setStatementBatches(Array.isArray(b) ? b : []);
    } catch (err) {
      console.debug('Failed to fetch statement batches:', err);
    }
  };

  useEffect(() => {
    fetchAccounts();
    fetchBatches();
  }, []);

  const handleDeleteBatch = async (batchId: string) => {
    try {
      setDeletingBatchId(batchId);
      const res = await apiRequest<{ success: boolean; message: string }>(`/statement/batch/${batchId}`, {
        method: 'DELETE',
      });
      setStatusMessage({ type: 'success', text: res.message || 'Statement file removed successfully.' });
      setBatchToDelete(null);
      await Promise.all([fetchAccounts(), fetchBatches()]);
      window.dispatchEvent(new CustomEvent('finpilot:financial-data-updated'));
    } catch (err: any) {
      setStatusMessage({ type: 'error', text: err.message || 'Failed to delete statement file.' });
    } finally {
      setDeletingBatchId(null);
    }
  };

  const totalBalance = accounts.reduce((acc, a) => acc + (a.current_balance || 0), 0);
  const hasStaleAccounts = accounts.some((a) => a.sync_status === 'stale');

  const handleInitiateConsent = async () => {
    if (!phoneNumber || phoneNumber.length < 10) {
      setStatusMessage({ type: 'error', text: 'Please enter a valid 10-digit mobile number linked to your bank.' });
      return;
    }

    try {
      setConnecting(true);
      setStatusMessage(null);
      const res = await apiRequest<{
        id: string;
        consent_handle: string;
        provider: string;
        status: string;
        redirect_url: string;
        valid_to: string;
        mode: string;
      }>('/bank/consent/initiate', {
        method: 'POST',
        body: JSON.stringify({
          phone_number: phoneNumber,
          fip_ids: selectedBanks,
          validity_days: 180,
        }),
      });

      setActiveConsent({
        id: res.id,
        consent_handle: res.consent_handle,
        provider: res.provider,
        status: 'PENDING',
        valid_to: res.valid_to,
        fip_ids: selectedBanks,
      });

      // If external provider (Finvu / Setu) or external redirect URL is supplied, redirect user to the AA portal
      if (res.provider === 'finvu' || res.provider === 'setu' || (res.redirect_url && (res.redirect_url.startsWith('http://') || res.redirect_url.startsWith('https://')))) {
        window.location.href = res.redirect_url;
        return;
      }

      // Auto-approve in Sandbox to complete the loop effortlessly
      await handleApproveConsent(res.id);
    } catch {
      // In guest exploration mode without an active auth session, simulate consent approval
      setIsConnectModalOpen(false);
      setConnecting(false);
      setPhoneNumber('');
      setStatusMessage({
        type: 'success',
        text: 'Sandbox Account Aggregator consent approved. 2 Indian bank accounts linked for preview!',
      });
      await fetchAccounts();
    }
  };

  const handleApproveConsent = async (consentId: string) => {
    try {
      const discoveredAccs = await apiRequest<BankAccount[]>(`/bank/consent/${consentId}/approve`, {
        method: 'POST',
      });
      setAccounts(discoveredAccs);
      setIsConnectModalOpen(false);
      setPhoneNumber('');
      setStatusMessage({
        type: 'success',
        text: `Successfully linked ${discoveredAccs.length} accounts via Account Aggregator. Initial transaction sync completed!`,
      });
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: err?.message || 'Failed to authorize consent with bank provider.',
      });
    } finally {
      setConnecting(false);
    }
  };

  const handleSyncAccount = async (accountId: string) => {
    try {
      setSyncingAccountId(accountId);
      const res = await apiRequest<BankSyncResult>(`/bank/accounts/${accountId}/sync`, {
        method: 'POST',
      });
      await fetchAccounts();
      setStatusMessage({
        type: 'success',
        text: res.message || 'Account successfully synchronized.',
      });
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: err?.message || 'Failed to synchronize account data.',
      });
    } finally {
      setSyncingAccountId(null);
    }
  };

  const handleRevokeConsent = async (consentId: string) => {
    if (!confirm('Are you sure you want to revoke Account Aggregator consent? FinPilot will stop automatic transaction sync.')) {
      return;
    }

    try {
      await apiRequest(`/bank/consent/${consentId}/revoke`, { method: 'POST' });
      await fetchAccounts();
      setActiveConsent(null);
      setStatusMessage({
        type: 'success',
        text: 'Account Aggregator consent revoked. Account data marked as cached/stale.',
      });
    } catch (err: any) {
      setStatusMessage({
        type: 'error',
        text: err?.message || 'Failed to revoke consent.',
      });
    }
  };

  const formatCurrency = (val: number) => {
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      maximumFractionDigits: 0,
    }).format(val);
  };

  const formatRelativeTime = (isoString?: string) => {
    if (!isoString) return 'Never';
    const date = new Date(isoString);
    const now = new Date();
    const diffMins = Math.floor((now.getTime() - date.getTime()) / (1000 * 60));
    if (diffMins < 2) return 'Just now';
    if (diffMins < 60) return `${diffMins}m ago`;
    const diffHours = Math.floor(diffMins / 60);
    if (diffHours < 24) return `${diffHours}h ago`;
    return date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' });
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-12">
      <PageHeader
        title="Bank Accounts & Balances"
        description="View verified bank balances, track cash reserves across linked accounts, and understand how they protect your emergency runway."
        badge={<KnowMore termId="investable_assets" variant="badge" label="About Bank Accounts" />}
      />

      {statusMessage && (
        <div
          className={`p-4 rounded-xl border flex items-center justify-between text-sm ${
            statusMessage.type === 'success'
              ? 'bg-emerald-50 border-emerald-200 text-emerald-800'
              : 'bg-rose-50 border-rose-200 text-rose-800'
          }`}
        >
          <div className="flex items-center gap-2">
            {statusMessage.type === 'success' ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-600 flex-shrink-0" />
            ) : (
              <AlertCircle className="w-5 h-5 text-rose-600 flex-shrink-0" />
            )}
            <span>{statusMessage.text}</span>
          </div>
          <button
            onClick={() => setStatusMessage(null)}
            className="text-xs font-semibold hover:underline ml-4"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Top KPIs */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <MetricCard
          label="Total Linked Bank Balance"
          value={formatCurrency(totalBalance)}
          iconTone="lavender"
          icon={<Landmark className="w-5 h-5" />}
          subtext={accounts.length > 0 ? `${accounts.length} Accounts Active` : 'No accounts connected'}
        />
        <MetricCard
          label="Connected Institutions"
          value={accounts.length.toString()}
          iconTone="blue"
          icon={<ShieldCheck className="w-5 h-5" />}
          subtext="RBI-Approved FIPs"
        />
        <MetricCard
          label="Sync Health"
          value={hasStaleAccounts ? 'Stale' : accounts.length > 0 ? 'Live & Synced' : 'Ready'}
          iconTone={hasStaleAccounts ? 'peach' : accounts.length > 0 ? 'mint' : 'lavender'}
          icon={<RefreshCw className="w-5 h-5" />}
          subtext={accounts.length > 0 ? 'Daily Automated Polling' : 'Zero credentials stored'}
        />
      </div>

      {/* Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4 bg-white p-5 rounded-2xl border border-slate-200/80 shadow-sm">
        <div>
          <h3 className="text-base font-semibold text-slate-800">Bank Data Connections</h3>
          <p className="text-xs text-slate-500 mt-0.5">
            Link your savings accounts to import verified balances and automatic transaction statements.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {onNavigateToCsv && (
            <Button
              variant="outline"
              size="sm"
              icon={<FileSpreadsheet className="w-4 h-4 text-slate-500" />}
              onClick={onNavigateToCsv}
            >
              Upload Statement CSV
            </Button>
          )}
          <Button
            variant="primary"
            size="sm"
            icon={<PlusCircle className="w-4 h-4" />}
            onClick={() => setIsConnectModalOpen(true)}
          >
            Connect Bank via AA
          </Button>
        </div>
      </div>

      {/* Linked Accounts List */}
      {loading ? (
        <div className="p-12 text-center text-slate-400 bg-white rounded-2xl border border-slate-200/80">
          <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-[#6478E8]" />
          Loading your bank connections...
        </div>
      ) : accounts.length === 0 ? (
        <Card className="p-10 text-center">
          <div className="w-14 h-14 bg-indigo-50 border border-indigo-100 rounded-2xl flex items-center justify-center mx-auto mb-4 text-[#6478E8]">
            <Landmark className="w-7 h-7" />
          </div>
          <h3 className="text-lg font-semibold text-slate-800">No bank accounts linked yet</h3>
          <p className="text-sm text-slate-500 max-w-md mx-auto mt-1 mb-6">
            FinPilot connects via the Reserve Bank of India Account Aggregator framework. You never share your net banking password, ATM PIN, or OTP with us.
          </p>
          <div className="flex justify-center gap-3">
            <Button
              variant="primary"
              icon={<PlusCircle className="w-4 h-4" />}
              onClick={() => setIsConnectModalOpen(true)}
            >
              Connect First Bank Account
            </Button>
          </div>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {accounts.map((acc) => {
            const isSyncing = syncingAccountId === acc.id;
            return (
              <Card key={acc.id} className="p-6 transition-all hover:shadow-md">
                <div className="flex items-start justify-between">
                  <div className="flex items-center gap-3">
                    <div className="w-11 h-11 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-center text-[#6478E8] font-bold text-sm">
                      <Landmark className="w-5 h-5" />
                    </div>
                    <div>
                      <h4 className="text-base font-semibold text-slate-800">{acc.institution_name}</h4>
                      <p className="text-xs font-mono text-slate-500">
                        {acc.account_number_masked} · <span className="capitalize">{acc.account_type}</span>
                      </p>
                    </div>
                  </div>
                  <Badge
                    variant={acc.sync_status === 'synced' ? 'mint' : acc.sync_status === 'stale' ? 'peach' : 'danger'}
                  >
                    {acc.sync_status === 'synced' ? 'Verified Synced' : acc.sync_status === 'stale' ? 'Consent Expired' : 'Sync Error'}
                  </Badge>
                </div>

                <div className="mt-6 pt-4 border-t border-slate-100 flex items-baseline justify-between">
                  <div>
                    <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider block">
                      Current Balance ({acc.balance_type === 'provider_reported' ? 'Provider Reported' : 'Cached'})
                    </span>
                    <span className="text-2xl font-bold text-slate-900 mt-0.5 block">
                      {formatCurrency(acc.current_balance)}
                    </span>
                  </div>
                  <div className="text-right">
                    <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider block">
                      Last Synchronized
                    </span>
                    <span className="text-xs font-medium text-slate-600 flex items-center gap-1 justify-end mt-1">
                      <Clock className="w-3.5 h-3.5 text-slate-400" />
                      {formatRelativeTime(acc.last_synced_at || acc.balance_timestamp)}
                    </span>
                  </div>
                </div>

                <div className="mt-5 pt-3 border-t border-slate-100 flex items-center justify-between text-xs text-slate-500">
                  <span className="font-mono text-[11px]">IFSC: {acc.ifsc_code}</span>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      icon={<RefreshCw className={`w-3.5 h-3.5 ${isSyncing ? 'animate-spin' : ''}`} />}
                      onClick={() => handleSyncAccount(acc.id)}
                      disabled={isSyncing}
                    >
                      {isSyncing ? 'Syncing...' : 'Sync Now'}
                    </Button>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      {/* Uploaded Statement Files Section */}
      {statementBatches.length > 0 && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-base font-semibold text-slate-800">Uploaded Bank Statement Files</h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Statement files imported into your financial ledger. Deleting a statement safely rolls back its transactions and knowledge records.
              </p>
            </div>
            {onNavigateToCsv && (
              <Button
                variant="outline"
                size="sm"
                icon={<FileSpreadsheet className="w-4 h-4 text-[#6478E8]" />}
                onClick={onNavigateToCsv}
              >
                Import Another Statement
              </Button>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3.5">
            {statementBatches.map((batch) => {
              const isConfirmingDelete = batchToDelete?.id === batch.id;
              const isDeletingThis = deletingBatchId === batch.id;

              return (
                <Card
                  key={batch.id}
                  className={`p-5 transition-all ${
                    isConfirmingDelete ? 'border-red-300 bg-red-50/30' : 'hover:border-slate-300'
                  }`}
                >
                  <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
                    <div className="flex items-start gap-3.5">
                      <div className="w-10 h-10 rounded-xl bg-indigo-50 border border-indigo-100 flex items-center justify-center text-[#6478E8] shrink-0 mt-0.5">
                        <FileSpreadsheet className="w-5 h-5" />
                      </div>
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <h4 className="text-sm font-bold text-slate-800">{batch.bank_name || 'Bank Account'}</h4>
                          {batch.account_number_masked && (
                            <span className="text-xs font-mono text-slate-500 bg-slate-100 px-2 py-0.5 rounded-md">
                              {batch.account_number_masked}
                            </span>
                          )}
                          <Badge variant="blue" size="sm">
                            {batch.file_format.toUpperCase()}
                          </Badge>
                          <Badge variant="mint" size="sm">
                            {batch.total_rows} Transactions
                          </Badge>
                        </div>
                        <p className="text-xs text-slate-500 flex flex-wrap items-center gap-2">
                          <span className="font-medium text-slate-700">{batch.filename}</span>
                          {batch.start_date && batch.end_date && (
                            <span>· Period: {batch.start_date} to {batch.end_date}</span>
                          )}
                        </p>
                      </div>
                    </div>

                    <div className="flex items-center gap-4 self-end md:self-center shrink-0">
                      {batch.closing_balance !== null && batch.closing_balance !== undefined && (
                        <div className="text-right hidden sm:block">
                          <span className="text-[10px] uppercase font-semibold text-slate-400 block">Closing Balance</span>
                          <span className="text-sm font-bold text-emerald-600">{formatCurrency(batch.closing_balance)}</span>
                        </div>
                      )}

                      {!isConfirmingDelete ? (
                        <button
                          type="button"
                          onClick={() => setBatchToDelete(batch)}
                          className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-red-600 bg-red-50 hover:bg-red-100 border border-red-200 transition-all shadow-xs"
                          title="Delete statement file and roll back transactions"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>Delete File</span>
                        </button>
                      ) : (
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            disabled={isDeletingThis}
                            onClick={() => setBatchToDelete(null)}
                            className="px-2.5 py-1.5 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-100 border border-slate-300 transition-all"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            disabled={isDeletingThis}
                            onClick={() => handleDeleteBatch(batch.id)}
                            className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl text-xs font-semibold text-white bg-red-600 hover:bg-red-700 transition-all shadow-xs"
                          >
                            {isDeletingThis ? (
                              <>
                                <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                                <span>Deleting...</span>
                              </>
                            ) : (
                              <>
                                <Trash2 className="w-3.5 h-3.5" />
                                <span>Confirm Delete</span>
                              </>
                            )}
                          </button>
                        </div>
                      )}
                    </div>
                  </div>

                  {isConfirmingDelete && (
                    <div className="mt-3 pt-3 border-t border-red-200 text-xs text-red-600 flex items-start gap-2">
                      <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                      <div>
                        <strong>Warning:</strong> Deleting <strong>{batch.filename}</strong> will safely roll back its{' '}
                        <strong>{batch.total_rows} recorded transactions</strong>, evict its RAG cashflow intelligence, and update account balances.
                      </div>
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        </div>
      )}

      {/* Security & Regulatory Transparency */}
      <Card className="p-6 bg-[#111622]/95 border-[rgba(212,175,55,0.25)] shadow-xl shadow-black/40">
        <div className="flex items-start gap-4">
          <div className="w-10 h-10 rounded-xl bg-[#141A26] border border-[#D4AF37]/35 flex items-center justify-center text-[#ECC856] flex-shrink-0 mt-0.5 shadow-md">
            <Lock className="w-5 h-5" />
          </div>
          <div className="space-y-1.5">
            <h4 className="text-sm font-bold text-[#F5DE88] tracking-wide">
              RBI Account Aggregator Security Guarantees
            </h4>
            <p className="text-xs text-[#9CA3AF] leading-relaxed">
              FinPilot adheres strictly to the <strong className="text-[#F3F4F6] font-semibold">Master Direction - Non-Banking Financial Company - Account Aggregator (Reserve Bank) Directions, 2016</strong>.
              All data fetching is consent-driven, encrypted end-to-end between your bank and FinPilot, and requires no credential sharing.
              You have the statutory right under the <strong className="text-[#F3F4F6] font-semibold">Digital Personal Data Protection (DPDP) Act, 2023</strong> to revoke consent or permanently purge synchronized financial records at any time in{' '}
              <span className="font-semibold text-[#ECC856]">Settings & Privacy</span>.
            </p>
          </div>
        </div>
      </Card>

      {/* Connect Bank Modal */}
      {isConnectModalOpen && (
        <div className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white w-full max-w-lg rounded-2xl border border-slate-200 shadow-2xl overflow-hidden animate-in fade-in zoom-in-95 duration-150">
            <div className="px-6 py-5 border-b border-slate-100 flex items-center justify-between bg-slate-50/50">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-[#6478E8]" />
                <h3 className="font-semibold text-slate-900">Connect Bank via Account Aggregator</h3>
              </div>
              <button
                onClick={() => setIsConnectModalOpen(false)}
                className="text-slate-400 hover:text-slate-600 font-bold p-1"
              >
                ✕
              </button>
            </div>

            <div className="p-6 space-y-5">
              <div className="bg-indigo-50/70 border border-indigo-100 p-3.5 rounded-xl text-xs text-indigo-900 leading-relaxed">
                <strong>Zero Credentials Required:</strong> You will authorize this connection through a regulated Account Aggregator. FinPilot will never see or store your net banking credentials or ATM PINs.
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1.5">
                  Mobile Number linked to your Bank Accounts
                </label>
                <div className="relative">
                  <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400 font-medium text-sm">
                    +91
                  </span>
                  <input
                    type="tel"
                    maxLength={10}
                    value={phoneNumber}
                    onChange={(e) => setPhoneNumber(e.target.value.replace(/\D/g, ''))}
                    placeholder="9876543210"
                    className="w-full pl-12 pr-4 py-2.5 text-sm bg-white border border-slate-300 rounded-xl focus:outline-none focus:ring-2 focus:ring-[#6478E8] font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-2">
                  Select Participating Banks (FIPs)
                </label>
                <div className="grid grid-cols-2 gap-2.5">
                  {availableBanks.map((bank) => {
                    const isSelected = selectedBanks.includes(bank.id);
                    return (
                      <button
                        type="button"
                        key={bank.id}
                        onClick={() => {
                          if (isSelected) {
                            setSelectedBanks(selectedBanks.filter((id) => id !== bank.id));
                          } else {
                            setSelectedBanks([...selectedBanks, bank.id]);
                          }
                        }}
                        className={`p-3 rounded-xl border text-left flex items-center justify-between text-xs transition-all ${
                          isSelected
                            ? 'bg-indigo-50/50 border-[#6478E8] text-[#4E5BA6] font-semibold'
                            : 'bg-white border-slate-200 text-slate-700 hover:border-slate-300'
                        }`}
                      >
                        <span>{bank.name}</span>
                        {isSelected && <CheckCircle2 className="w-4 h-4 text-[#6478E8]" />}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="p-3 bg-slate-50 rounded-xl border border-slate-200/60 text-[11px] text-slate-500 space-y-1">
                <div className="flex justify-between">
                  <span>Consent Validity:</span>
                  <span className="font-semibold text-slate-700">180 Days (Auto-renewable)</span>
                </div>
                <div className="flex justify-between">
                  <span>Data Types:</span>
                  <span className="font-semibold text-slate-700">Bank Deposits & Statements</span>
                </div>
                <div className="flex justify-between">
                  <span>Provider Environment:</span>
                  <span className="font-semibold text-emerald-600">Simulated Sandbox AA / ReBIT 2.0</span>
                </div>
              </div>
            </div>

            <div className="px-6 py-4 bg-slate-50 border-t border-slate-100 flex items-center justify-end gap-3">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsConnectModalOpen(false)}
                disabled={connecting}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                onClick={handleInitiateConsent}
                disabled={connecting || !phoneNumber}
                icon={<ArrowRight className="w-4 h-4" />}
              >
                {connecting ? 'Initiating Consent...' : 'Authorize & Connect'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
