export const SOURCE_LABELS = {
  openalex: 'OpenAlex',
  semantic_scholar: 'Semantic Scholar',
  arxiv: 'arXiv',
  pubmed: 'PubMed',
  europepmc: 'Europe PMC',
};

export function formatAuthors(authors) {
  if (!authors || authors.length === 0) return '';
  if (authors.length <= 2) return authors.join(' & ');
  return `${authors[0]} et al.`;
}

export const DIRECTION = {
  positive: { label: 'Supports', hint: 'Main result supports the question' },
  negative: { label: 'Against', hint: 'Main result points the other way' },
  null: { label: 'No effect', hint: 'No significant effect or difference' },
  mixed: { label: 'Mixed', hint: 'Results in both directions' },
  not_reported: { label: 'No result', hint: 'The abstract states no answering result' },
};

export const STUDY_TYPE = {
  RCT: 'RCT',
  cohort: 'Cohort',
  case_control: 'Case–control',
  cross_sectional: 'Cross-sectional',
  in_vitro: 'In vitro',
  animal_model: 'Animal model',
  meta_analysis: 'Meta-analysis',
  systematic_review: 'Systematic review',
  review: 'Review',
  case_study: 'Case study',
  experiment: 'Experiment',
  survey: 'Survey',
  qualitative: 'Qualitative',
  simulation: 'Simulation',
  benchmark: 'Benchmark',
  theoretical: 'Theoretical',
  other: 'Other',
};

export function domainLabel(d) {
  return d ? d.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()) : '';
}

export function money(usd) {
  if (usd == null) return '';
  return usd < 0.01 ? `$${usd.toFixed(4)}` : `$${usd.toFixed(3)}`;
}

/** Quotes for an extraction, with the second marked as "limit" on mixed results. */
export function extractionQuotes(ext) {
  const qs = ext.source_quotes?.length ? ext.source_quotes : [ext.source_quote].filter(Boolean);
  return qs.map((text, i) => ({
    text,
    kind: ext.outcome_direction === 'mixed' && i === 1 ? 'limit' : 'support',
  }));
}

export function shortDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
}
