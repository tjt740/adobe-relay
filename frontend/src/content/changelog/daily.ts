export interface DailyUpdate {
  date: string
  id: string
  type: 'added' | 'improved' | 'fixed'
  sections?: readonly string[]
  metrics?: readonly string[]
}

// Proposals have no release date and must not be counted as shipped updates.
// Move a delivered feature into dailyUpdates only on its actual Beijing release date.
export const changelogPreviews = [
  { id: 'accountRecoveryDemo', demo: 'account-recovery' },
] as const

// Prepared release notes have no deployment date and are not rendered as shipped.
// Move the entry into dailyUpdates on its actual Asia/Shanghai deployment date.
export const pendingDailyUpdates: readonly Omit<DailyUpdate, 'date'>[] = [
]

export const dailyOverviews: Readonly<Record<string, string>> = {
  '2026-12-31': 'openaiImageKeyTest',
  '2026-11-12': 'clashCombined',
  '2026-11-11': 'adobeGroupMultiPricing',
  '2026-11-09': 'adobeGroupNaming',
  '2026-11-07': 'adobeImage26Pricing',
  '2026-11-06': 'adobeGptImage26Gif',
  '2026-11-05': 'upstreamV0219',
  '2026-11-04': 'bulkTestConcurrency',
  '2026-10-29': 'adobeImageErrorDetails',
  '2026-10-26': 'bulkAccountTestModels',
  '2026-10-24': 'clashBackgroundTests',
  '2026-10-23': 'adobeRouteReview',
  '2026-10-22': 'proxyVerificationPriority',
  '2026-10-21': 'releaseSpeed',
}

// Use the actual release date in Asia/Shanghai; multiple releases share one day.
export const dailyUpdates: readonly DailyUpdate[] = [
  { date: '2026-12-31', id: 'officialImageParams', type: 'fixed', sections: ['format', 'resolution', 'size'] },
  { date: '2026-12-31', id: 'transparentImageEdit', type: 'improved', sections: ['scope', 'billing', 'limits'] },
  { date: '2026-12-31', id: 'openaiImageKeyTest', type: 'fixed', sections: ['request', 'scope', 'validation'] },
  { date: '2026-11-12', id: 'accountCurrentStatusFilters', type: 'fixed' },
  { date: '2026-11-12', id: 'proxyHealthCapacity', type: 'improved', sections: ['reason', 'capacity', 'details', 'accounts', 'accuracy', 'boundary'] },
  { date: '2026-11-12', id: 'proxyReliability', type: 'improved', sections: ['reason', 'https', 'memory', 'diagnostics', 'preservation', 'validation', 'boundary'] },
  { date: '2026-11-12', id: 'clashShadowsocks', type: 'added', sections: ['reason', 'formats', 'plugins', 'preservation', 'validation', 'boundary'] },
  { date: '2026-11-12', id: 'mihomoMemory', type: 'fixed', sections: ['reason', 'continuity', 'preservation', 'boundary'] },
  { date: '2026-11-12', id: 'clashNotesAppend', type: 'added', sections: ['notes', 'priority', 'append', 'refresh', 'validation'] },
  { date: '2026-11-11', id: 'adobeWebP', type: 'added', sections: ['output', 'options', 'validation'] },
  { date: '2026-11-11', id: 'adobeGroupMultiPricing', type: 'improved', sections: ['selection', 'pricing', 'mode', 'billing', 'boundary'] },
  { date: '2026-11-11', id: 'adobeGroupNameLayout', type: 'improved', sections: ['layout', 'preservation', 'boundary'] },
  { date: '2026-11-09', id: 'adobeGroupNaming', type: 'added', sections: ['reason', 'filter', 'naming', 'pricing', 'compatibility', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'adobeImage26Pricing', type: 'added', sections: ['reason', 'pricing', 'fallback', 'usage', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'adobeImage26Quality', type: 'fixed', sections: ['reason', 'mapping', 'names', 'usage', 'compatibility', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'docsReadingTheme', type: 'improved', sections: ['reason', 'reading', 'code', 'icon', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'docsCapabilities', type: 'improved', sections: ['reason', 'parameters', 'examples', 'unsupported', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'docsSharedLogin', type: 'improved', sections: ['reason', 'access', 'refresh', 'logout', 'validation', 'boundary'] },
  { date: '2026-11-07', id: 'docsColors', type: 'improved', sections: ['reason', 'presentation', 'examples', 'access', 'validation', 'boundary'] },
  { date: '2026-11-06', id: 'adobeGptImage26Gif', type: 'improved', sections: ['reason', 'complexity', 'parameters', 'delivery', 'compatibility', 'validation', 'boundary'] },
  { date: '2026-11-06', id: 'adobeGptImage26', type: 'added', sections: ['reason', 'models', 'workflow', 'quality', 'validation', 'boundary'] },
  { date: '2026-11-05', id: 'upstreamV0219', type: 'improved', sections: ['reason', 'access', 'images', 'streaming', 'models', 'preservation', 'validation', 'boundary'] },
  { date: '2026-11-05', id: 'adobeAutoMedium', type: 'improved', sections: ['reason', 'default', 'explicit', 'detection', 'validation', 'boundary'] },
  { date: '2026-11-04', id: 'bulkTestConcurrency', type: 'improved', sections: ['reason', 'selection', 'queue', 'risk', 'validation', 'boundary'] },
  { date: '2026-11-04', id: 'clashNodeCount', type: 'improved', sections: ['reason', 'behavior', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-29', id: 'adobeImageErrorDetails', type: 'fixed', sections: ['reason', 'classification', 'details', 'privacy', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-26', id: 'cookieRecoveryRevert', type: 'fixed', sections: ['scope', 'preservation'] },
  { date: '2026-10-26', id: 'adobeAutomaticTestFlare', type: 'fixed', sections: ['reason', 'default', 'consistency', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-26', id: 'bulkAccountTestModels', type: 'improved', sections: ['reason', 'selection', 'progress', 'validation', 'boundary'] },
  { date: '2026-10-24', id: 'adobe408TimeoutScheduling', type: 'fixed', sections: ['reason', 'behavior', 'existing', 'legacy', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-24', id: 'clashBackgroundTests', type: 'improved', sections: ['reason', 'progress', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-23', id: 'manualAccountIP', type: 'added', sections: ['reason', 'control', 'routing', 'protection', 'validation', 'boundary'] },
  { date: '2026-10-23', id: 'adobeRouteReview', type: 'fixed', sections: ["reason", "balance", "review", "circuit", "safety", "protection", "validation", "boundary"] },
  { date: '2026-10-22', id: 'proxyVerificationPriority', type: 'fixed', sections: ['reason', 'priority', 'quarantine', 'leases', 'protection', 'wording', 'validation', 'boundary'] },
  { date: '2026-10-22', id: 'upstreamV0217', type: 'improved', sections: ['reason', 'models', 'gateway', 'payments', 'compatibility', 'validation', 'boundary'] },
  { date: '2026-10-22', id: 'clashSubscriptions', type: 'improved', sections: ['reason', 'fetching', 'editing', 'status', 'scrolling', 'validation', 'boundary'] },
  {
    date: '2026-10-21', id: 'releaseSpeed', type: 'improved',
    metrics: ['baseline', 'cold', 'warm', 'transfer'],
    sections: ['reason', 'parallel', 'cache', 'transfer', 'scenarios', 'validation', 'boundary'],
  },
  { date: '2026-10-20', id: 'adobeManualRevalidation', type: 'fixed' },
  { date: '2026-10-20', id: 'adobeQuotaDiagnostic', type: 'fixed' },
  { date: '2026-10-20', id: 'adobeSessionRenewal', type: 'fixed' },
  { date: '2026-10-20', id: 'recoveryDemoPublished', type: 'added' },
  { date: '2026-10-20', id: 'accountCheckState', type: 'fixed' },
  { date: '2026-10-20', id: 'okadGroups', type: 'added' },
  { date: '2026-10-18', id: 'subscriptionUI', type: 'improved' },
  { date: '2026-10-18', id: 'dailyHistory', type: 'added' },
  { date: '2026-10-18', id: 'adobeModels', type: 'fixed' },
  { date: '2026-10-18', id: 'qualityLabel', type: 'fixed' },
  { date: '2026-10-17', id: 'proxyRouting', type: 'improved' },
  { date: '2026-10-17', id: 'capacity', type: 'improved' },
  { date: '2026-10-16', id: 'groupIDs', type: 'improved' },
  { date: '2026-10-16', id: 'imageAdmission', type: 'fixed' },
  { date: '2026-10-15', id: 'imageSafety', type: 'fixed' },
  { date: '2026-10-15', id: 'imageDelivery', type: 'improved' },
  { date: '2026-10-15', id: 'imageMemory', type: 'improved' },
  { date: '2026-10-14', id: 'quietAlerts', type: 'improved' },
  { date: '2026-10-14', id: 'imageURL', type: 'added' },
  { date: '2026-10-14', id: 'accountDetails', type: 'improved' },
  { date: '2026-10-13', id: 'accountEvidence', type: 'added' },
  { date: '2026-10-13', id: 'reliableLink', type: 'improved' },
  { date: '2026-10-12', id: 'recoveryProtection', type: 'improved' },
  { date: '2026-10-12', id: 'adobeAlerts', type: 'added' },
]

export function groupDailyUpdates(updates: readonly DailyUpdate[]) {
  const days = new Map<string, DailyUpdate[]>()
  for (const update of updates) {
    const items = days.get(update.date) ?? []
    items.push(update)
    days.set(update.date, items)
  }
  return [...days].sort(([a], [b]) => b.localeCompare(a)).map(([date, items]) => ({ date, items }))
}
