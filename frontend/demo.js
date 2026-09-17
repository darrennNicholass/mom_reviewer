// Written from scratch. This module contains no uploads, network calls, or real references.
export const demoReport = {
  source_file: 'synthetic-example.pdf',
  rule_based_issues: [
    { section: 'Meeting Countdown', severity: 'error', message: 'The document says Monday, 1 January 2030. That date falls on a Tuesday. Correct the written weekday.' },
    { section: 'Meeting Process', severity: 'warning', message: 'The “Workshop planning” agenda does not contain bullet points. Record the discussion points under the agenda.' },
  ],
  llm_findings: [
    { category: 'Factual consistency', severity: 'warning', message: 'Meeting Process says the workshop “will be online”, while Meeting Result says “at Example Hall”. Clarify the intended format and make both sections consistent.' },
  ],
  llm_overall_verdict: 'The example contains a weekday mismatch and an inconsistent workshop format. Resolve these findings and add the missing discussion points before submission.',
  llm_ready_for_legal: false,
};
